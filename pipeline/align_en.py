"""把一整段英文旁白切回各段（美國版，P5）：用語音辨識找出每個字的時間，在段落交界的停頓中間下刀。用 GPT-SoVITS 環境的 python 執行（有 faster-whisper）。

  <GPT-SoVITS>/python pipeline/align_en.py <整段.wav> <各段文字.json> <輸出.json>

為什麼需要：Gemini 語音模型的免費額度一天只有 10 次（2026-12-26 實測），一段呼叫一次不夠用，所以整集一次唸完。
只靠停頓長短分不出段落（實測段落之間 0.5～1.2 秒，句子之間也有 0.3～0.6 秒），所以用辨識出來的字對回稿子。
任何一個交界找不準（聽出來的字太少、交界附近的字對不上、沒有停頓）就整個失敗，由 tts_en.py 退回 Kokoro。

輸出：{"cuts": [每個交界的秒數], "coverage": 聽出幾成的字}。
"""
from __future__ import annotations

import json
import re
import sys
from difflib import SequenceMatcher

MODEL = "small"
MIN_COVERAGE = 0.8   # 聽出來的字低於這個比例，表示唸漏或亂唸
MAX_EXTRA = 1.15     # 聽到的字比稿子多出這個倍數，表示多唸了東西（例如把停頓標記唸出來）
MAX_LOOSE = 3        # 交界兩邊各最多幾個字對不上
MAX_EXTRA_AT_JOIN = 1  # 交界處聽到的字最多比稿子多幾個（「12%」會聽成兩個字）；再多就是把停頓標記唸出來了
CLEAR_RATIO = 0.7    # 第二長的空檔超過最長的這個比例，就當作分不出來
SEARCH_PAD = 0.2     # 辨識器給的字邊界大約有這麼多誤差
MIN_PAUSE = 0.1      # 交界至少要有這麼長的停頓才下刀
QUIET = 0.01


def tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+(?:'[a-z]+)?", text.lower().replace("’", "'"))


def boundaries(texts: list[str], words: list[tuple[str, float, float]]) -> tuple[list[tuple[float, float]], float]:
    """每個段落交界落在哪兩個字之間：回傳（[(前一個字的結束秒, 後一個字的開始秒)]、聽出幾成的字）。"""
    want = [(tok, seg) for seg, text in enumerate(texts) for tok in tokens(text)]
    got = [(tok, start, end) for word, start, end in words for tok in tokens(word)]
    pairs = {}
    for block in SequenceMatcher(None, [w[0] for w in want], [g[0] for g in got], autojunk=False).get_matching_blocks():
        for k in range(block.size):
            pairs[block.a + k] = block.b + k
    coverage = len(pairs) / max(1, len(want))
    if coverage < MIN_COVERAGE:
        raise RuntimeError(f"只聽出 {coverage:.0%} 的字")
    if len(got) > MAX_EXTRA * len(want):
        raise RuntimeError(f"稿子 {len(want)} 個字，卻聽到 {len(got)} 個")
    out = []
    for seg in range(len(texts) - 1):
        first = next(i for i, w in enumerate(want) if w[1] > seg)  # 下一段的第一個字
        before = next((i for i in range(first - 1, max(-1, first - 1 - MAX_LOOSE - 1), -1) if i in pairs), None)
        after = next((i for i in range(first, min(len(want), first + MAX_LOOSE + 1)) if i in pairs), None)
        if before is None or after is None:
            raise RuntimeError(f"第 {seg + 1} 段和下一段交界附近的字對不上")
        # before、after 是交界兩邊最近的、對得上的字；中間可能夾著沒對上的字（數字的寫法不同、聽錯）
        loose_before, loose_after = first - 1 - before, after - first
        heard_between = pairs[after] - pairs[before] - 1
        if heard_between > loose_before + loose_after + MAX_EXTRA_AT_JOIN:
            raise RuntimeError(f"第 {seg + 1} 段和下一段之間多唸了東西")
        gap = lambda j: got[j + 1][1] - got[j][2]
        if heard_between == loose_before + loose_after:
            j = pairs[before] + loose_before  # 字數對得起來：交界就在稿子換段的位置
        else:
            # 字數對不起來，只能挑最長的空檔；但句子之間的停頓可能和段落之間差不多長，分不出來就不切
            ranked = sorted(range(pairs[before], pairs[after]), key=gap, reverse=True)
            j = ranked[0]
            if gap(j) <= 0:  # 辨識器把停頓都算進字裡了，沒有空檔可以判斷
                raise RuntimeError(f"第 {seg + 1} 段和下一段的交界找不到停頓")
            if len(ranked) > 1 and gap(ranked[1]) >= CLEAR_RATIO * gap(j):
                raise RuntimeError(f"第 {seg + 1} 段和下一段的交界有兩個差不多長的停頓，分不出來")
        out.append((got[j][2], got[j + 1][1]))
    return out, coverage


def quiet_center(audio, sr: int, lo: float, hi: float) -> float:
    """碰到 lo～hi 秒（前後各放寬一點）的安靜段裡最長那一段的中間。辨識器常把停頓算進字裡，所以安靜段取完整的長度，不限在這個範圍內。"""
    import numpy as np
    w = int(0.01 * sr)
    rms = np.sqrt((audio[: len(audio) // w * w].reshape(-1, w) ** 2).mean(axis=1))
    k0, k1 = int((lo - SEARCH_PAD) * 100), int((hi + SEARCH_PAD) * 100)
    best, start = (0, 0), None
    for k, quiet in enumerate(list(rms < QUIET) + [False]):
        if quiet and start is None:
            start = k
        elif not quiet and start is not None:
            if start < k1 and k > k0 and k - start > best[1] - best[0]:
                best = (start, k)
            start = None
    if (best[1] - best[0]) * 0.01 < MIN_PAUSE:
        raise RuntimeError(f"{lo:.2f}～{hi:.2f} 秒之間沒有夠長的停頓")
    return (best[0] + best[1]) / 2 * w / sr


def main() -> int:
    import soundfile as sf
    from faster_whisper import WhisperModel
    wav, texts_file, out_file = sys.argv[1:4]
    texts = json.loads(open(texts_file, encoding="utf-8").read())
    audio, sr = sf.read(wav, dtype="float32")
    parts, _ = WhisperModel(MODEL, device="cpu", compute_type="int8").transcribe(wav, language="en", word_timestamps=True)
    words = [(w.word, w.start, w.end) for p in parts for w in p.words]
    gaps, coverage = boundaries(texts, words)
    cuts = [round(quiet_center(audio, sr, lo, hi), 3) for lo, hi in gaps]
    if cuts != sorted(cuts):
        raise RuntimeError("切點的順序不對")
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump({"cuts": cuts, "coverage": round(coverage, 3)}, f)
    return 0


if __name__ == "__main__":
    sys.exit(main())
