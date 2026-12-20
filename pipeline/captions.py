"""CC 字幕：把每集的旁白做成字幕檔（SRT），上傳成 YouTube 影片的字幕軌（YouTube Data API v3，captions.insert）。

  python pipeline/captions.py [代號] [--backfill N]   # 上傳這一集的字幕，再補 N 集還沒有字幕的影片（預設 2）
  python pipeline/captions.py --backfill 20           # 只補還沒有字幕的影片（新的先補）
  python pipeline/captions.py [代號] --dry-run        # 只產生 work/<代號>/captions.srt，不上傳

為什麼要傳：YouTube 自動產生的字幕曾把中文旁白標成英文；有正確的原文字幕，觀眾才能用自動翻譯看成自己的語言。
字幕文字和時間來自 render 用的 video/props/<代號>.json（video/scripts/build-captions.mjs），不靠語音辨識。
輸出：work/<代號>/captions.srt、work/<代號>/captions.json（字幕軌 ID；有這個檔就不再上傳）。
授權：管理用授權 secrets/token-manage.json（python pipeline/upload.py auth-manage）；沒有就略過。
配額：captions.insert 一次 400 單位，和其他呼叫共用每天 10,000 單位（太平洋時間午夜重算），所以舊影片分批補。
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import REGION, ROOT, log, props_file, region, split_key, work_dir, work_root  # noqa: E402

VIDEO = ROOT / "video"
LANGUAGE = "zh-Hant" if REGION == "tw" else region()["lang"]  # 和 upload.py 的 defaultAudioLanguage 一致
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
MAX_FAILURES = 3  # 一次執行最多容許幾支失敗（各種原因），超過就收工


class QuotaExceeded(RuntimeError):
    """今天的 API 配額用完了：停止補傳，下次再繼續。"""


def build(key: str) -> Path:
    """產生 work/<代號>/captions.srt。"""
    out = work_dir(key) / "captions.srt"
    proc = subprocess.run([shutil.which("node") or "node", "scripts/build-captions.mjs", str(props_file(key)), str(out)], cwd=VIDEO,
                          capture_output=True, timeout=120, creationflags=NO_WINDOW)
    if proc.returncode != 0 or not out.exists():
        raise RuntimeError(f"產生字幕檔失敗：{(proc.stderr or proc.stdout).decode('utf-8', errors='replace')[-500:]}")
    return out


def video_id(key: str) -> str:
    return json.loads((work_dir(key) / "upload.json").read_text(encoding="utf-8"))["videoId"]


def done(key: str) -> bool:
    """這一集目前的影片已經有我們傳的字幕（刪掉 upload.json 重傳過的，舊紀錄不算）。"""
    file = work_dir(key) / "captions.json"
    return file.exists() and json.loads(file.read_text(encoding="utf-8")).get("videoId") == video_id(key)


def pending() -> list[str]:
    """已上傳、還留著 render 資料、還沒傳過字幕的集數，新的在前。"""
    keys = []
    for d in sorted(work_root().iterdir(), reverse=True):
        try:
            split_key(d.name)
        except ValueError:
            continue  # tts-run.log、voice-train 之類不是集數
        if (d / "upload.json").exists() and props_file(d.name).exists() and not done(d.name):
            keys.append(d.name)
    return keys


def reasons(exc) -> set[str]:
    try:
        return {e.get("reason", "") for e in json.loads(exc.content)["error"]["errors"]}
    except Exception:
        return set()


def upload_one(yt, key: str) -> None:
    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload

    srt = build(key)
    vid = video_id(key)
    record = {"videoId": vid, "language": LANGUAGE, "uploadedAt": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    try:
        res = yt.captions().insert(
            part="snippet", body={"snippet": {"videoId": vid, "language": LANGUAGE, "name": "", "isDraft": False}},
            media_body=MediaFileUpload(str(srt), mimetype="application/octet-stream")).execute()
        record["captionId"] = res["id"]
        log(f"字幕：{key} 已上傳（{vid}）")
    except HttpError as exc:
        why = reasons(exc)
        if exc.resp.status == 403 and why & {"quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded"}:
            raise QuotaExceeded(str(why)) from exc
        if exc.resp.status == 409:  # 同語言的字幕軌已經在了（上次傳成功但沒記到）
            record["note"] = "字幕軌已存在"
            log(f"字幕：{key} 的字幕軌已經在了，記為完成")
        elif exc.resp.status == 404:  # 影片已從 YouTube 刪除：記下來，之後不再試
            record["note"] = "影片不存在"
            log(f"字幕：{key} 的影片 {vid} 不存在，略過")
        else:
            raise
    (work_dir(key) / "captions.json").write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def main() -> int:
    args = sys.argv[1:]
    dry = "--dry-run" in args
    args = [a for a in args if a != "--dry-run"]
    backfill = 2
    if "--backfill" in args:
        i = args.index("--backfill")
        if i + 1 >= len(args) or not args[i + 1].isdigit():
            raise ValueError("--backfill 後面要接數字")
        backfill = int(args[i + 1])
        del args[i:i + 2]
    key = args[0] if args else ""
    if key:
        split_key(key)
    if dry:
        if not key:
            raise ValueError("--dry-run 要指定代號")
        log(f"字幕（dry-run）：{build(key)}")
        return 0

    from upload import MANAGE_SCOPES, MANAGE_TOKEN_FILE, credentials
    # 這一集排最前面；舊影片照新到舊排在後面，傳成 backfill 支就停
    todo = [k for k in pending() if k != key]
    want = backfill
    if key and not ((work_dir(key) / "upload.json").exists() and done(key)):
        todo.insert(0, key)
        want += 1
    if not want:
        todo = []
    if not todo:
        log("字幕：沒有要上傳的")
        return 0
    if not MANAGE_TOKEN_FILE.exists():
        log(f"字幕：{len(todo)} 集要上傳，但沒有管理用授權（python pipeline/upload.py auth-manage），略過")
        return 1
    from googleapiclient.discovery import build as api
    yt = api("youtube", "v3", credentials=credentials(token_file=MANAGE_TOKEN_FILE, scopes=MANAGE_SCOPES))
    ok = failed = 0
    for k in todo:
        if ok >= want or failed >= MAX_FAILURES:
            break
        try:
            upload_one(yt, k)
            ok += 1
        except QuotaExceeded as exc:
            log(f"字幕：今天的 API 配額用完了（{exc}），剩下的下次再補")
            break
        except Exception as exc:  # 這一支失敗就試下一支，免得一支傳不上去就卡住後面更舊的
            log(f"字幕：{k} 上傳失敗（下次再試）：{exc!r}")
            failed += 1
    return 1 if key and not ((work_dir(key) / "upload.json").exists() and done(key)) else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        log(f"captions 失敗：{exc!r}")
        raise
