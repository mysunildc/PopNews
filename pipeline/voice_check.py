"""配音回聽檢查：用語音辨識（faster-whisper）把合成的聲音聽回文字，和稿子比對拼音，找出唸不清楚的字。

為什麼需要：同一句話每次合成結果略有不同（固定 seed 也一樣），偶爾某個字會含糊或聲調跑掉
（2026-12-04 使用者回報「天氣」唸成「天起」、「WB盃」的「盃」不清楚；查證前端給的拼音都正確）。
tts.py 逐句合成後呼叫這裡，不清楚就重唸，挑分數最好的一版。

比對只看不含聲調的拼音：辨識器是靠上下文選字，同音字（郁／玉）不算錯；
聲調錯通常只會反映在辨識信心偏低，所以信心低的字也算半分。

擦音糊掉（2026-12-23 使用者回報 12/22 早報「三萬」的「三」有嘶嘶的破音）：ㄙ、ㄒ、ㄘ、ㄑ 開頭的字，
正常會有一小段以 4 kHz 以上為主的氣音；那一版量不到這一段，使用者聽起來是破音，辨識器卻照樣認得出字。
所以另外量：該有這種氣音的詞附近找不到，就算半分，讓重唸時優先挑有的那一版。

必須在 GPT-SoVITS 虛擬環境、且 sys.path 已含 GPT-SoVITS 時使用（數字正規化用它的模組）。
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher
from math import gcd

MODEL = "large-v3-turbo"
LOW_PROB = 0.5        # 辨識信心低於這個值的中文字算「可能不清楚」
LOW_PROB_COST = 0.5   # 每個信心低的詞算幾分（拼音對不上的字每個算 1 分）
ASR_RATE = 16000
CJK = re.compile(r"[一-鿿]")
LATIN = re.compile(r"[A-Za-z]")
FRICATIVES = {"s", "x", "c", "q"}  # 捲舌的 sh、ch 能量偏低頻，量不準，不檢查
FRICATIVE_HZ = 4000        # 這以上的能量超過一半才算擦音
FRICATIVE_MIN_SEC = 0.025
FRICATIVE_MARGIN = 0.10    # 辨識器給的詞邊界大約有這麼多誤差
FRICATIVE_COST = 0.5
DIGITS = str.maketrans("0123456789", "零一二三四五六七八九")


def letters(text: str) -> str:
    """文字裡的英文字母，轉大寫接在一起（SpaceX 與 Space X 視為相同）。"""
    return "".join(LATIN.findall(text)).upper()


def _fold(syllable: str) -> str:
    """台灣口音常見的合併不算錯：捲舌（zh／z）、前後鼻音（in／ing、en／eng）。"""
    syllable = re.sub(r"^([zcs])h", r"\1", syllable)
    return re.sub(r"(in|en)g$", r"\1", syllable)


def fricative_runs(audio, sr: int) -> list[tuple[float, float]] | None:
    """找出以高頻為主的連續段（擦音），回傳每段的（開始秒, 結束秒）；取樣率太低或聲音太短量不了，回傳 None。"""
    import numpy as np
    n_fft, hop = int(0.016 * sr), int(0.005 * sr)
    if sr < 2.5 * FRICATIVE_HZ or len(audio) < n_fft:
        return None
    idx = np.arange(0, len(audio) - n_fft + 1, hop)[:, None] + np.arange(n_fft)[None, :]
    power = np.abs(np.fft.rfft(np.asarray(audio, dtype=np.float32)[idx] * np.hanning(n_fft), axis=1)) ** 2
    total = power.sum(axis=1)
    high = power[:, np.fft.rfftfreq(n_fft, 1 / sr) > FRICATIVE_HZ].sum(axis=1)
    level = np.sqrt(total)
    on = (high > 0.5 * total) & (level > 0.02 * level.max())  # 太小聲的是底噪，不算
    runs, start = [], None
    for i, flag in enumerate(list(on) + [False]):
        if flag and start is None:
            start = i
        elif not flag and start is not None:
            if (i - start) * hop / sr >= FRICATIVE_MIN_SEC:
                runs.append((start * hop / sr, (i * hop + n_fft) / sr))
            start = None
    return runs


class Checker:
    def __init__(self) -> None:
        from faster_whisper import WhisperModel
        from text.zh_normalization.text_normlization import TextNormalizer
        from text.zh_normalization.num import num2str
        self.model = WhisperModel(MODEL, device="cpu", compute_type="int8")
        self.normalizer = TextNormalizer()
        self.num2str = num2str

    def syllables(self, text: str) -> tuple[list[str], list[str]]:
        """回傳（中文字、對應的無聲調拼音）；阿拉伯數字先轉成國字唸法，英文與標點丟掉。"""
        from pypinyin import lazy_pinyin
        # 辨識器會寫千分位（「30,900」），逗號會把數字拆成「三十」「九百」，唸對的反而被扣分（2026-12-23）
        text = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", text)
        # 正規化會把「15年」當年份唸成「一五年」；三位數以內是期間，先轉成數量唸法
        text = re.sub(r"(?<!\d)\d{1,3}(?=年)", lambda m: self.num2str(m.group()), text)
        # 辨識器把「一千零七十九點」寫成「1079点」，正規化卻逐字唸成「幺零七九」，唸對的反而被扣分、
        # 選到唸錯的那一版（2026-12-05）。單純的整數當數量唸；年份、百分比、小數、分數、時間、日期（前後有 . / : -）
        # 與 0 開頭的號碼留給正規化處理
        text = re.sub(r"(?<![\d./:：-])[1-9]\d*(?![\d./:：%％年-])", lambda m: self.num2str(m.group()), text)
        text = "".join(self.normalizer.normalize(text)).translate(DIGITS)
        text = re.sub(r"两(?=[百千万亿])", "二", text)  # 「兩千」被寫成 2000 再轉回來是「二千」，視為相同
        chars = CJK.findall(text)
        return chars, [_fold(p) for p in lazy_pinyin("".join(chars))]

    def fricative_words(self, words: list[str]) -> list[bool]:
        """每個詞裡有沒有 ㄙ、ㄒ、ㄘ、ㄑ 開頭的字（數字先轉成國字唸法）。
        辨識器常一個字切一個詞，所以整句接起來一起查拼音，破音字才有上下文（「銀行」的「行」不是 xing）。"""
        from pypinyin import Style, lazy_pinyin
        chars = [self.syllables(w)[0] for w in words]
        initials = lazy_pinyin("".join(c for cs in chars for c in cs), style=Style.INITIALS, strict=True)
        out, at = [], 0
        for cs in chars:
            out.append(any(i in FRICATIVES for i in initials[at:at + len(cs)]))
            at += len(cs)
        return out

    def hear(self, audio, sr: int) -> list[tuple[str, float, float, float]]:
        """回傳辨識出的（詞、信心、開始秒、結束秒）。"""
        from scipy.signal import resample_poly
        if sr != ASR_RATE:
            g = gcd(sr, ASR_RATE)
            audio = resample_poly(audio, ASR_RATE // g, sr // g)
        segments, _ = self.model.transcribe(audio.astype("float32"), language="zh", word_timestamps=True)
        return [(w.word.strip(), w.probability, w.start, w.end) for s in segments for w in s.words]

    def check(self, text: str, audio, sr: int) -> dict:
        """text 是實際送去合成的文字。回傳 {"score": 分數（0＝聽起來都對）, "unclear": [不清楚的字], "heard": 聽到的文字, "latin_missed": 沒唸對或多出來的英文字母數}。"""
        words = self.hear(audio, sr)
        heard = "".join(w[0] for w in words)
        want_chars, want = self.syllables(text)
        got_chars, got = self.syllables(heard)
        unclear, score, latin_missed = [], 0.0, 0
        for op, i1, i2, j1, j2 in SequenceMatcher(None, want, got, autojunk=False).get_opcodes():
            if op in ("replace", "delete"):
                unclear.append("".join(want_chars[i1:i2]) + "→" + ("".join(got_chars[j1:j2]) or "（沒聽到）"))
                score += i2 - i1
            elif op == "insert" and not LATIN.search(text):  # 稿子有英文時，英文可能被聽成中文字，不算多唸
                unclear.append("（多唸）" + "".join(got_chars[j1:j2]))
                score += j2 - j1
        # 英文：比對字母（不分大小寫）。逐字母唸的縮寫最容易唸錯，辨識器通常照聽到的字母寫（ADR 唸歪時寫成 AGL）
        want_latin, got_latin = letters(text), letters(heard)
        if want_latin:
            # 多出來的字母也算錯（實測 ADR 被聽成 ADRF：縮寫後面接中文時尾音拖出像 F 的聲音）
            matched = sum(m.size for m in SequenceMatcher(None, want_latin, got_latin, autojunk=False).get_matching_blocks())
            latin_missed = max(len(want_latin), len(got_latin)) - matched
            if latin_missed:
                unclear.append(f"{want_latin}→{got_latin or '（沒聽到英文）'}")
                score += latin_missed
        runs = fricative_runs(audio, sr)
        expect = self.fricative_words([w[0] for w in words]) if runs is not None else [False] * len(words)
        for (word, prob, start, end), fricative in zip(words, expect):
            if prob < LOW_PROB and CJK.search(word):
                unclear.append(f"{word}（信心 {prob:.2f}）")
                score += LOW_PROB_COST
            if fricative and not any(
                    e > start - FRICATIVE_MARGIN and s < end + FRICATIVE_MARGIN for s, e in runs):
                unclear.append(f"{word}（擦音糊掉）")
                score += FRICATIVE_COST
        return {"score": score, "unclear": unclear, "heard": heard, "latin_missed": latin_missed}
