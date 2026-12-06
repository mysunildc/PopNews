"""每日排程入口：抓新聞 → 改寫稿子 → 配音 → render → 上傳，全部用同一個日期。

  python pipeline/run_daily.py [日期] [--privacy private|unlisted|public]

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
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT, log, run_date, work_dir  # noqa: E402
from write_script import drop_last_story as drop_story_fields  # noqa: E402

PIPE = ROOT / "pipeline"
VIDEO = ROOT / "video"
GSV_PY = Path(os.environ.get("GSV_DIR", Path.home() / "tools" / "GPT-SoVITS")) / ".venv" / "Scripts" / "python.exe"
PY = Path(sys.executable).with_name("python.exe")  # 排程用 pythonw 啟動，子步驟仍用 python.exe
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # pythonw 底下開子程序不要跳主控台視窗


def run(name: str, cmd: list, cwd: Path = ROOT, timeout: int = 3600) -> None:
    exe = shutil.which(str(cmd[0])) or str(cmd[0])
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    t0 = time.time()
    proc = subprocess.run([exe, *map(str, cmd[1:])], cwd=cwd, env=env, capture_output=True,
                          timeout=timeout, creationflags=NO_WINDOW)
    if proc.returncode != 0:
        out = (proc.stderr or proc.stdout).decode("utf-8", errors="replace")
        raise RuntimeError(f"{name} 失敗（exit {proc.returncode}）：{out[-1500:]}")
    log(f"[每日] {name} 完成，{time.time() - t0:.0f} 秒")


MAX_VIDEO_SEC = 90   # 使用者指定的硬上限（2026-12-06）：盡量一分鐘，最長 1 分 30 秒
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


def render(day: str, video: Path) -> None:
    run("產生 props", ["node", "scripts/build-props.mjs", day], cwd=VIDEO)
    while (seconds := video_seconds(day)) > MAX_VIDEO_SEC:
        if len(json.loads((work_dir(day) / "script.json").read_text(encoding="utf-8"))["stories"]) <= MIN_STORIES:
            raise RuntimeError(f"影片 {seconds:.1f} 秒，只剩 {MIN_STORIES} 則仍超過 {MAX_VIDEO_SEC} 秒，不 render")
        log(f"[每日] 影片 {seconds:.1f} 秒，超過 {MAX_VIDEO_SEC} 秒，拿掉最後一則：{drop_last_story(day)}")
        run("產生 props", ["node", "scripts/build-props.mjs", day], cwd=VIDEO)
    log(f"[每日] 影片長度 {seconds:.1f} 秒")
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
    day = run_date([sys.argv[0], *args])
    wd = work_dir(day, create=True)
    video = ROOT / "output" / f"{day}.mp4"
    if not GSV_PY.exists():
        raise RuntimeError(f"找不到 GPT-SoVITS 的 python：{GSV_PY}")

    steps = [
        ("抓新聞", wd / "news.json", lambda: run("抓新聞", [PY, PIPE / "fetch_news.py", day])),
        ("改寫稿子", wd / "script.json", lambda: run("改寫稿子", [PY, PIPE / "write_script.py", day])),
        ("找照片", wd / "images.json", lambda: run("找照片", [PY, PIPE / "fetch_images.py", day], timeout=600)),
        ("配音", wd / "audio" / "manifest.json", lambda: run("配音", [GSV_PY, PIPE / "tts.py", day])),
        ("render", video, lambda: render(day, video)),
        ("上傳", wd / "upload.json", lambda: run("上傳", [PY, PIPE / "upload.py", day, *privacy])),
    ]
    log(f"[每日] {day} 開始")
    t0 = time.time()
    for name, output, step in steps:
        if output.exists():
            log(f"[每日] {name} 已有產出（{output.relative_to(ROOT)}），略過")
            continue
        step()
    log(f"[每日] {day} 全部完成，總耗時 {(time.time() - t0) / 60:.1f} 分鐘")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        log(f"[每日] 失敗：{exc!r}")
        raise
