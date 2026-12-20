"""CC 字幕：把每集的旁白做成字幕檔（SRT），上傳成 YouTube 影片的字幕軌（YouTube Data API v3，captions.insert）。

  python pipeline/captions.py [代號] [--backfill N]   # 上傳這一集的字幕，再補 N 集還沒有字幕的影片（預設 2）
  python pipeline/captions.py --backfill 20           # 只補還沒有字幕的影片（新的先補）
  python pipeline/captions.py [代號] --dry-run        # 只產生 work/<代號>/captions.srt，不上傳

為什麼要傳：YouTube 自動產生的字幕曾把中文旁白標成英文；有正確的原文字幕，觀眾才能用自動翻譯看成自己的語言。
字幕文字和時間來自 render 用的 video/props/<代號>.json（video/scripts/build-captions.mjs），不靠語音辨識。
輸出：work/<代號>/captions.srt、work/<代號>/captions.json（字幕軌 ID；有這個檔就不再上傳）。
翻譯字幕軌：youtube.json 的 caption_translations（台灣版是 ["en"]）列出的語言，各多傳一條自己翻的字幕
（work/<代號>/captions-<語言>.srt／.json）：時間照原文字幕、一格對一格，由 Claude 翻譯。使用者 2026-12-20：
英文不要只靠 YouTube 的自動翻譯。翻譯失敗或沒傳成只記 log，不影響原文字幕，下一集會再補。
授權：管理用授權 secrets/token-manage.json（python pipeline/upload.py auth-manage）；沒有就略過。
配額：captions.insert 一次 400 單位（每條字幕軌各算一次），和其他呼叫共用每天 10,000 單位（太平洋時間午夜重算），所以舊影片分批補。
"""
from __future__ import annotations

import hashlib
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
LANGUAGE_NAMES = {"en": "English"}
TRANSLATE_PROMPT = """Below are the subtitle cues of a short Taiwanese news video, as a JSON array of {count} strings in Traditional Chinese (Taiwan usage).
Translate each cue into natural {language} subtitles.

Rules:
- Return exactly {count} strings, one per cue, in the same order. Never merge, split, drop or reorder cues; a cue that is a sentence fragment stays a fragment that reads on from the previous cue.
- Keep each cue short enough to read at a glance; do not add anything that is not in the original and do not leave anything out.
- People, companies, agencies and places: use the established English name used by Taiwan's government or English-language media (for example TSMC, Executive Yuan, Legislative Yuan, Kaohsiung). For a personal name with no established English form you know, use the romanization commonly seen for Taiwanese names; never invent facts.
- Amounts in NT$ stay in NT$ (write "NT$"); write numbers as digits; keep units.
- "HI! Pop News" style greetings stay friendly and short. Plain news English, no slang.

Cues:
{cues}"""


class QuotaExceeded(RuntimeError):
    """今天的 API 配額用完了：停止補傳，下次再繼續。"""


def translations() -> list[str]:
    """這個地區要另外翻譯上傳的字幕語言（youtube.json 的 caption_translations）。"""
    from upload import youtube_config
    return [lang for lang in youtube_config().get("caption_translations", []) if lang != LANGUAGE]


def record_file(key: str, lang: str = LANGUAGE) -> Path:
    return work_dir(key) / ("captions.json" if lang == LANGUAGE else f"captions-{lang}.json")


def parse_srt(text: str) -> list[tuple[str, str]]:
    """SRT → [(時間那一行, 字幕文字)]。"""
    cues = []
    for block in text.replace("\r\n", "\n").strip().split("\n\n"):
        lines = block.strip().split("\n")
        if len(lines) >= 3 and "-->" in lines[1]:
            cues.append((lines[1], " ".join(lines[2:])))
    return cues


def translate(key: str, lang: str) -> Path:
    """把原文字幕翻成 lang，時間不變：work/<代號>/captions-<語言>.srt。原文字幕沒變（旁邊的 .src 記著它的雜湊）就沿用。"""
    source = build(key).read_text(encoding="utf-8")
    cues = parse_srt(source)
    if not cues:
        raise RuntimeError(f"{key} 的原文字幕是空的")
    out = work_dir(key) / f"captions-{lang}.srt"
    stamp = out.with_suffix(".src")
    digest = hashlib.sha256(source.encode("utf-8")).hexdigest()
    if out.exists() and stamp.exists() and stamp.read_text(encoding="utf-8").strip() == digest:
        return out
    from write_script import run_claude
    schema = {"type": "object", "required": ["lines"], "additionalProperties": False, "properties": {
        "lines": {"type": "array", "minItems": len(cues), "maxItems": len(cues), "items": {"type": "string"}}}}
    lines = run_claude(TRANSLATE_PROMPT.format(count=len(cues), language=LANGUAGE_NAMES.get(lang, lang),
                                               cues=json.dumps([text for _, text in cues], ensure_ascii=False)), schema)["lines"]
    lines = [" ".join(str(line).split()) for line in lines]
    if len(lines) != len(cues) or not all(lines):
        raise RuntimeError(f"{key} 的 {lang} 字幕翻譯格數不對或有空白（{len(lines)}／{len(cues)}）")
    out.write_text("".join(f"{n}\n{timing}\n{line}\n\n" for n, ((timing, _), line) in enumerate(zip(cues, lines), 1)),
                   encoding="utf-8")
    stamp.write_text(digest, encoding="utf-8")
    return out


def build(key: str, lang: str = LANGUAGE) -> Path:
    """產生 work/<代號>/captions.srt（原文）；其他語言交給 translate()。"""
    if lang != LANGUAGE:
        return translate(key, lang)
    out = work_dir(key) / "captions.srt"
    proc = subprocess.run([shutil.which("node") or "node", "scripts/build-captions.mjs", str(props_file(key)), str(out)], cwd=VIDEO,
                          capture_output=True, timeout=120, creationflags=NO_WINDOW)
    if proc.returncode != 0 or not out.exists():
        raise RuntimeError(f"產生字幕檔失敗：{(proc.stderr or proc.stdout).decode('utf-8', errors='replace')[-500:]}")
    return out


def video_id(key: str) -> str:
    return json.loads((work_dir(key) / "upload.json").read_text(encoding="utf-8"))["videoId"]


def done(key: str, lang: str = LANGUAGE) -> bool:
    """這一集目前的影片已經有我們傳的這條字幕（刪掉 upload.json 重傳過的，舊紀錄不算）。"""
    file = record_file(key, lang)
    return file.exists() and json.loads(file.read_text(encoding="utf-8")).get("videoId") == video_id(key)


def pending() -> list[tuple[str, str]]:
    """已上傳、還留著 render 資料、還沒傳過的（集數、語言），新的集數在前，同一集原文在前。"""
    langs = [LANGUAGE, *translations()]
    keys = []
    for d in sorted(work_root().iterdir(), reverse=True):
        try:
            split_key(d.name)
        except ValueError:
            continue  # tts-run.log、voice-train 之類不是集數
        if (d / "upload.json").exists() and props_file(d.name).exists():
            keys += [(d.name, lang) for lang in langs if not done(d.name, lang)]
    keys.sort(key=lambda t: t[1] != LANGUAGE)  # 原文字幕先補完，再補翻譯（各自維持新的在前）
    return keys


def reasons(exc) -> set[str]:
    try:
        return {e.get("reason", "") for e in json.loads(exc.content)["error"]["errors"]}
    except Exception:
        return set()


def upload_one(yt, key: str, lang: str = LANGUAGE) -> None:
    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload

    srt = build(key, lang)
    vid = video_id(key)
    tag = "" if lang == LANGUAGE else f"（{lang}）"
    record = {"videoId": vid, "language": lang, "uploadedAt": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    try:
        res = yt.captions().insert(
            part="snippet", body={"snippet": {"videoId": vid, "language": lang, "name": "", "isDraft": False}},
            media_body=MediaFileUpload(str(srt), mimetype="application/octet-stream")).execute()
        record["captionId"] = res["id"]
        log(f"字幕{tag}：{key} 已上傳（{vid}）")
    except HttpError as exc:
        why = reasons(exc)
        if exc.resp.status == 403 and why & {"quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded"}:
            raise QuotaExceeded(str(why)) from exc
        if exc.resp.status == 409:  # 同語言的字幕軌已經在了（上次傳成功但沒記到）
            record["note"] = "字幕軌已存在"
            log(f"字幕{tag}：{key} 的字幕軌已經在了，記為完成")
        elif exc.resp.status == 404:  # 影片已從 YouTube 刪除：記下來，之後不再試
            record["note"] = "影片不存在"
            log(f"字幕：{key} 的影片 {vid} 不存在，略過")
        else:
            raise
    record_file(key, lang).write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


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
        for lang in [LANGUAGE, *translations()]:
            log(f"字幕（dry-run，{lang}）：{build(key, lang)}")
        return 0

    from upload import MANAGE_SCOPES, MANAGE_TOKEN_FILE, credentials
    # 這一集的各條字幕排最前面；舊影片照新到舊排在後面，傳成 backfill 條就停
    todo = [t for t in pending() if t[0] != key]
    want = backfill
    if key:
        uploaded = (work_dir(key) / "upload.json").exists()
        mine = [(key, lang) for lang in [LANGUAGE, *translations()] if not (uploaded and done(key, lang))]
        todo = mine + todo
        want += len(mine)
    if not want:
        todo = []
    if not todo:
        log("字幕：沒有要上傳的")
        return 0
    if not MANAGE_TOKEN_FILE.exists():
        log(f"字幕：{len(todo)} 條要上傳，但沒有管理用授權（python pipeline/upload.py auth-manage），略過")
        return 1
    from googleapiclient.discovery import build as api
    yt = api("youtube", "v3", credentials=credentials(token_file=MANAGE_TOKEN_FILE, scopes=MANAGE_SCOPES))
    ok = failed = 0
    for k, lang in todo:
        if ok >= want or failed >= MAX_FAILURES:
            break
        try:
            upload_one(yt, k, lang)
            ok += 1
        except QuotaExceeded as exc:
            log(f"字幕：今天的 API 配額用完了（{exc}），剩下的下次再補")
            break
        except Exception as exc:  # 這一支失敗就試下一支，免得一支傳不上去就卡住後面更舊的
            log(f"字幕：{k}（{lang}）上傳失敗（下次再試）：{exc!r}")
            failed += 1
    return 1 if key and not ((work_dir(key) / "upload.json").exists() and done(key)) else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        log(f"captions 失敗：{exc!r}")
        raise
