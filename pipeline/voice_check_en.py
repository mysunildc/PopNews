"""英文配音回聽檢查（美國版，P5）：用語音辨識把每段配音聽回文字，和稿子比對。用 GPT-SoVITS 環境的 python 執行（有 faster-whisper）。

  POPNEWS_REGION=us <GPT-SoVITS>/python pipeline/voice_check_en.py [代號]

英文這條配音流程（Kokoro→Seed-VC）每次輸出相同，重唸不會變好，所以這裡不重唸，只把關：
任何一段聽得出來的字低於 FAIL 就算失敗（音檔被截斷、轉壞了），介於 FAIL 和 WARN 之間只記 log。
數字的寫法不同（35 與 thirty-five）不比對。輸出 audio/check.json。
"""
from __future__ import annotations

import json
import re
import sys
from difflib import SequenceMatcher

from common import log, run_date, work_dir

MODEL = "small"
WARN, FAIL = 0.85, 0.6
NUMBER_WORDS = set("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen "
                   "eighteen nineteen twenty thirty forty fifty sixty seventy eighty ninety hundred thousand million billion "
                   "percent dollars dollar and a point".split())


def tokens(text: str) -> list[str]:
    """小寫、去標點；數字和數字的唸法都拿掉（兩邊寫法不同）。"""
    found = re.findall(r"[a-z]+(?:'[a-z]+)?", text.lower().replace("’", "'"))
    return [w for w in found if w not in NUMBER_WORDS]


def coverage(want: list[str], got: list[str]) -> float:
    if not want:
        return 1.0
    matched = sum(m.size for m in SequenceMatcher(None, want, got, autojunk=False).get_matching_blocks())
    return matched / len(want)


def main() -> int:
    key = run_date(sys.argv)
    wd = work_dir(key)
    script = json.loads((wd / "script.json").read_text(encoding="utf-8"))
    manifest = json.loads((wd / "audio" / "manifest.json").read_text(encoding="utf-8"))
    texts = [script["intro"], *(s["narration"] for s in script["stories"]), script["outro"]]
    if len(texts) != len(manifest["segments"]):
        raise RuntimeError(f"音檔 {len(manifest['segments'])} 段，和稿子的 {len(texts)} 段對不上")
    from faster_whisper import WhisperModel
    model = WhisperModel(MODEL, device="cpu", compute_type="int8")
    rows, worst = [], 1.0
    for seg, text in zip(manifest["segments"], texts):
        parts, _ = model.transcribe(str(wd / "audio" / seg["file"]), language="en")
        heard = " ".join(p.text.strip() for p in parts)
        score = coverage(tokens(text), tokens(heard))
        worst = min(worst, score)
        rows.append({"file": seg["file"], "coverage": round(score, 3), "heard": heard})
        if score < WARN:
            log(f"回聽 {seg['file']}：只聽出 {score:.0%} 的字。聽到：{heard[:160]}")
    (wd / "audio" / "check.json").write_text(json.dumps({"worst": round(worst, 3), "segments": rows}, ensure_ascii=False, indent=1),
                                             encoding="utf-8")
    log(f"回聽檢查：{len(rows)} 段，最低 {worst:.0%}")
    if worst < FAIL:
        (wd / "audio" / "check.json").rename(wd / "audio" / "check-failed.json")
        raise RuntimeError(f"有一段配音只聽出 {worst:.0%} 的字，低於 {FAIL:.0%}，不繼續")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        log(f"voice_check_en 失敗：{exc!r}")
        raise
