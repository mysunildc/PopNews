"""共用：時區、工作目錄、LOG（ISO 8601 開頭，>10MB rotate，保留 7 份）。"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

TZ = timezone(timedelta(hours=8))
ROOT = Path(__file__).resolve().parent.parent
LOG_FILE = ROOT / "logs" / "popnews.log"
MAX_LOG = 10 * 1024 * 1024
KEEP = 6  # popnews.log.1 ~ .6，加上本檔共 7 份
# FFmpeg 共用程式庫版（BtbN win64-gpl-shared 8.1）：torchcodec 要它的 DLL，upload 用它的 ffprobe
FFMPEG_BIN = Path(os.environ.get("FFMPEG_SHARED_BIN", Path.home() / "tools" / "ffmpeg-8.1-shared" / "bin"))


def run_date(argv: list[str]) -> str:
    """取得本次執行日期：命令列第一個參數（YYYY-MM-DD），沒給就用今天（台灣時間）。
    每日排程會把同一個日期傳給每個步驟，避免跨午夜時各步驟用到不同資料夾。"""
    day = argv[1] if len(argv) > 1 else datetime.now(TZ).strftime("%Y-%m-%d")
    datetime.strptime(day, "%Y-%m-%d")  # 格式不對就丟 ValueError
    return day


def work_dir(day: str, create: bool = False) -> Path:
    path = ROOT / "work" / day
    if create:
        path.mkdir(parents=True, exist_ok=True)
    return path


def _rotate() -> None:
    if not LOG_FILE.exists() or LOG_FILE.stat().st_size <= MAX_LOG:
        return
    oldest = LOG_FILE.with_name(f"{LOG_FILE.name}.{KEEP}")
    oldest.unlink(missing_ok=True)
    for i in range(KEEP - 1, 0, -1):
        src = LOG_FILE.with_name(f"{LOG_FILE.name}.{i}")
        if src.exists():
            src.rename(LOG_FILE.with_name(f"{LOG_FILE.name}.{i + 1}"))
    LOG_FILE.rename(LOG_FILE.with_name(f"{LOG_FILE.name}.1"))


def log(msg: str) -> None:
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    _rotate()
    line = f"{datetime.now(TZ).isoformat(timespec='seconds')} {msg}"
    print(line, flush=True)
    with LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(line + "\n")
