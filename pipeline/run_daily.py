"""排程入口：抓新聞 → 改寫稿子 → 配音 → render → 上傳，全部用同一個執行代號。

  python pipeline/run_daily.py [日期] [--edition am|pm|week] [--privacy private|unlisted|public] [--no-upload]

節目（config/editions.json）：am 早報（預設）、pm 晚報（只看當天 07:00 之後的新聞、避開早報主題）、
week 一週回顧（不抓新聞，從本週各集挑 7 則）。晚報與回顧的工作檔在 work/<日期>-pm/、work/<日期>-week/。
--no-upload：做到 render 為止，不上傳、不傳字幕、不發布網站（測試用）。
上傳後替影片加上 CC 字幕（pipeline/captions.py，順便補幾集還沒有字幕的舊影片）；失敗不算整集失敗。
再把這集發布到 bugaudi.cc/popnews/tw/（pipeline/publish_site.py）；發布失敗不算整集失敗。

已有產出的步驟會略過，失敗後重跑會從中斷的步驟接續；要重做某一步就刪掉該步的產出檔。
Windows 工作排程器用 pythonw.exe 執行（不開視窗），過程看 logs/popnews.log。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT, editions, log, make_key, run_date, split_key, work_dir  # noqa: E402
from write_script import drop_last_story as drop_story_fields  # noqa: E402

PIPE = ROOT / "pipeline"
VIDEO = ROOT / "video"
GSV_PY = Path(os.environ.get("GSV_DIR", Path.home() / "tools" / "GPT-SoVITS")) / ".venv" / "Scripts" / "python.exe"
PY = Path(sys.executable).with_name("python.exe")  # 排程用 pythonw 啟動，子步驟仍用 python.exe
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # pythonw 底下開子程序不要跳主控台視窗
TAG = "每日"  # LOG 開頭的節目名；main() 依節目改成「晚報」「一週回顧」


def run(name: str, cmd: list, cwd: Path = ROOT, timeout: int = 3600) -> None:
    exe = shutil.which(str(cmd[0])) or str(cmd[0])
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    t0 = time.time()
    proc = subprocess.run([exe, *map(str, cmd[1:])], cwd=cwd, env=env, capture_output=True,
                          timeout=timeout, creationflags=NO_WINDOW)
    if proc.returncode != 0:
        out = (proc.stderr or proc.stdout).decode("utf-8", errors="replace")
        raise RuntimeError(f"{name} 失敗（exit {proc.returncode}）：{out[-1500:]}")
    log(f"[{TAG}] {name} 完成，{time.time() - t0:.0f} 秒")


# 影片長度硬上限在 config/editions.json 的 max_video_sec（使用者指定：早報、晚報 90 秒；一週回顧 180 秒）
MIN_STORIES = 2


def video_seconds(day: str) -> float:
    """問 Remotion 這份 props 會 render 成幾秒（旁白＋每段留白＋片尾來源卡，算法都在 video/src/lib/timing.ts）。"""
    proc = subprocess.run([shutil.which("pnpm") or "pnpm", "exec", "remotion", "compositions", f"--props=props/{day}.json"],
                          cwd=VIDEO, capture_output=True, timeout=600, creationflags=NO_WINDOW)
    out = (proc.stdout + proc.stderr).decode("utf-8", errors="replace")
    found = re.search(r"PopNews\s.*\(([\d.]+) sec\)", out)
    if proc.returncode != 0 or not found:
        raise RuntimeError(f"讀不到影片長度：{out[-800:]}")
    return float(found.group(1))


def drop_last_story(day: str) -> str:
    """拿掉最後一則新聞（稿子、音檔清單、照片對照一起拿），回傳被拿掉的標題。音檔清單的順序是開場、各則、結尾。"""
    wd = work_dir(day)
    script_file, manifest_file, images_file = wd / "script.json", wd / "audio" / "manifest.json", wd / "images.json"
    script = json.loads(script_file.read_text(encoding="utf-8"))
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    count = len(script["stories"])
    if len(manifest["segments"]) != count + 2:
        raise RuntimeError(f"音檔清單有 {len(manifest['segments'])} 段，和稿子的 {count} 則對不上")
    dropped = drop_story_fields(script)
    del manifest["segments"][-2]
    script_file.write_text(json.dumps(script, ensure_ascii=False, indent=1), encoding="utf-8")
    manifest_file.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    if images_file.exists():
        images = json.loads(images_file.read_text(encoding="utf-8"))
        if images.pop(f"story{count}", None):
            images_file.write_text(json.dumps(images, ensure_ascii=False, indent=1), encoding="utf-8")
    return dropped["headline"]


def captions(day: str) -> None:
    """CC 字幕：失敗只記 log（影片已經上傳了）；之後每一集都會順便補還沒有字幕的。"""
    try:
        run("字幕", [PY, PIPE / "captions.py", day], timeout=600)
    except Exception as exc:
        log(f"[{TAG}] 字幕上傳失敗（下一集會補傳）：{exc}")


def upload(day: str, privacy: list[str]) -> None:
    run("上傳", [PY, PIPE / "upload.py", day, *privacy])
    # 重新上傳（刪掉 upload.json 重跑）會得到新的影片，舊影片的字幕紀錄不能留著，否則「字幕」步驟會被略過
    (work_dir(day) / "captions.json").unlink(missing_ok=True)


def publish_site(day: str) -> None:
    """網站發布（P11）：失敗只記 log，不讓整集算失敗（影片已經上傳了）；下一集會把沒發布到的一起補上。"""
    try:
        run("網站", [PY, PIPE / "publish_site.py", day], timeout=300)
    except Exception as exc:
        log(f"[{TAG}] 網站發布失敗（下一集會補送）：{exc}")


def render(day: str, video: Path, max_sec: int, tag: str) -> None:
    run("產生 props", ["node", "scripts/build-props.mjs", day], cwd=VIDEO)
    while (seconds := video_seconds(day)) > max_sec:
        if len(json.loads((work_dir(day) / "script.json").read_text(encoding="utf-8"))["stories"]) <= MIN_STORIES:
            raise RuntimeError(f"影片 {seconds:.1f} 秒，只剩 {MIN_STORIES} 則仍超過 {max_sec} 秒，不 render")
        log(f"[{tag}] 影片 {seconds:.1f} 秒，超過 {max_sec} 秒，拿掉最後一則：{drop_last_story(day)}")
        run("產生 props", ["node", "scripts/build-props.mjs", day], cwd=VIDEO)
    log(f"[{tag}] 影片長度 {seconds:.1f} 秒")
    # 先寫到暫存檔再改名，render 中斷時不會留下會被當成「已完成」的半成品
    tmp = video.with_name(f"{day}.rendering.mp4")
    tmp.unlink(missing_ok=True)
    run("render", ["pnpm", "exec", "remotion", "render", "PopNews", tmp, f"--props=props/{day}.json"], cwd=VIDEO)
    tmp.replace(video)


def main() -> int:
    args = sys.argv[1:]
    privacy = []
    if "--privacy" in args:
        i = args.index("--privacy")
        if i + 1 >= len(args) or args[i + 1] not in ("private", "unlisted", "public"):
            raise ValueError("--privacy 後面要接 private／unlisted／public")
        privacy = args[i:i + 2]
        del args[i:i + 2]
    edition = None
    if "--edition" in args:
        i = args.index("--edition")
        if i + 1 >= len(args) or args[i + 1] not in editions():
            raise ValueError("--edition 後面要接 am／pm／week")
        edition = args[i + 1]
        del args[i:i + 2]
    no_upload = "--no-upload" in args
    args = [a for a in args if a != "--no-upload"]
    day = run_date([sys.argv[0], *args])  # 這裡的 day 是執行代號：早報＝日期，晚報、回顧多 -pm／-week
    if edition:
        plain = split_key(day)[0]
        if edition == "week" and not args:
            # 週日 21:00 錯過、隔天才補跑時，仍然做剛結束的那一週：沒指定日期就退回最近的週日
            today = date.fromisoformat(plain)
            plain = (today - timedelta(days=(today.weekday() + 1) % 7)).isoformat()
        day = make_key(plain, edition)
    edition = split_key(day)[1]
    cfg = editions()[edition]
    global TAG
    TAG = "每日" if edition == "am" else cfg["label"]
    wd = work_dir(day, create=True)
    video = ROOT / "output" / f"{day}.mp4"
    if not GSV_PY.exists():
        raise RuntimeError(f"找不到 GPT-SoVITS 的 python：{GSV_PY}")

    steps = [
        ("抓新聞", wd / "news.json", lambda: run("抓新聞", [PY, PIPE / "fetch_news.py", day])),
        ("改寫稿子", wd / "script.json", lambda: run("改寫稿子", [PY, PIPE / "write_script.py", day])),
        ("找照片", wd / "images.json", lambda: run("找照片", [PY, PIPE / "fetch_images.py", day], timeout=600)),
        ("配音", wd / "audio" / "manifest.json", lambda: run("配音", [GSV_PY, PIPE / "tts.py", day], timeout=7200)),
        ("render", video, lambda: render(day, video, cfg["max_video_sec"], TAG)),
        ("上傳", wd / "upload.json", lambda: upload(day, privacy)),
        ("字幕", wd / "captions.json", lambda: captions(day)),
        ("網站", wd / "site.json", lambda: publish_site(day)),
    ]
    if edition == "week":  # 一週回顧不抓新聞，直接用本週各集的稿子與新聞清單
        steps = steps[1:]
    if no_upload:
        steps = steps[:-3]
    log(f"[{TAG}] {day} 開始")
    t0 = time.time()
    for name, output, step in steps:
        if output.exists():
            log(f"[{TAG}] {name} 已有產出（{output.relative_to(ROOT)}），略過")
            continue
        step()
    log(f"[{TAG}] {day} 全部完成，總耗時 {(time.time() - t0) / 60:.1f} 分鐘")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        log(f"[{TAG}] 失敗：{exc!r}")
        raise
