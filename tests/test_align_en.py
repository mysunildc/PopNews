"""英文整段切回各段：字的對位與找停頓（不跑語音辨識）。"""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
import align_en  # noqa: E402

SR = 24000
TEXTS = ["China vows to hit back.", "A storm brings snow to 3 states. Travel is snarled.", "That's your minute."]


def spoken(texts, gap_after=None, rewrite=None):
    """每個字 0.3 秒；段落之間停 0.8 秒、句子之間 0.3 秒。回傳辨識結果的樣子：[(字, 開始, 結束)]。"""
    words, t = [], 0.0
    for seg, text in enumerate(texts):
        for word in text.split():
            said = (rewrite or {}).get(word, word)
            words.append((" " + said, round(t, 2), round(t + 0.3, 2)))
            t += 0.3 + (0.3 if word.endswith(".") else 0.0)
        t += 0.5 if gap_after is None else gap_after
    return words


def test_boundaries_fall_between_segments():
    gaps, coverage = align_en.boundaries(TEXTS, spoken(TEXTS))
    assert coverage == 1.0 and len(gaps) == 2
    words = spoken(TEXTS)
    assert gaps[0] == (words[4][2], words[5][1])    # back. | A
    assert gaps[1] == (words[14][2], words[15][1])  # snarled. | That's


def test_number_spelled_differently_still_aligns():
    gaps, coverage = align_en.boundaries(TEXTS, spoken(TEXTS, rewrite={"3": "three"}))
    assert coverage < 1.0 and len(gaps) == 2


def test_mismatch_right_at_boundary_takes_longest_gap():
    # 交界前後的字都聽錯，仍要切在段落之間最長的那個空檔
    words = spoken(TEXTS, rewrite={"back.": "bag.", "A": "Uh"})
    gaps, _ = align_en.boundaries(TEXTS, words)
    assert gaps[0] == (words[4][2], words[5][1])


def test_too_few_words_heard_fails():
    with pytest.raises(RuntimeError, match="只聽出"):
        align_en.boundaries(TEXTS, spoken(TEXTS[:1]))


def test_extra_words_fail():
    said = [TEXTS[0] + " long pause long pause", TEXTS[1], TEXTS[2]]
    with pytest.raises(RuntimeError, match="卻聽到"):
        align_en.boundaries(TEXTS, spoken(said))


def test_boundary_words_missing_fails():
    said = [TEXTS[0], "Travel is snarled.", TEXTS[2]]
    texts = [TEXTS[0], "One two three four five. Travel is snarled.", TEXTS[2]]
    with pytest.raises(RuntimeError):
        align_en.boundaries(texts, spoken(said))


def tone(sec):
    return (0.3 * np.sin(2 * np.pi * 200 * np.arange(int(sec * SR)) / SR)).astype(np.float32)


def test_quiet_center_uses_whole_pause_even_outside_window():
    audio = np.concatenate([tone(1.0), np.zeros(SR, np.float32), tone(1.0)])  # 停頓 1.0～2.0 秒
    # 辨識器把停頓算進後一個字：範圍只碰到停頓的開頭
    assert align_en.quiet_center(audio, SR, 0.95, 1.05) == pytest.approx(1.5, abs=0.02)


def test_quiet_center_picks_longest_pause_in_range():
    audio = np.concatenate([tone(1.0), np.zeros(int(0.15 * SR), np.float32), tone(0.2), np.zeros(int(0.5 * SR), np.float32), tone(1.0)])
    assert align_en.quiet_center(audio, SR, 1.0, 1.5) == pytest.approx(1.6, abs=0.02)


def test_no_pause_fails():
    with pytest.raises(RuntimeError, match="停頓"):
        align_en.quiet_center(tone(3.0), SR, 1.0, 1.2)


LONG = ["One two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen."] * 6


def test_pause_marker_read_aloud_fails_even_in_long_script():
    # 整集的字數比例看不出來（多 10 個字、不到 15%），要在交界處抓
    said = [t + " long pause" for t in LONG[:-1]] + [LONG[-1]]
    with pytest.raises(RuntimeError, match="多唸了東西"):
        align_en.boundaries(LONG, spoken(said))


def test_word_count_differs_at_join_takes_clearly_longest_gap():
    texts = ["Stocks are up 12%.", "Next story here."]
    words = spoken(texts, rewrite={"12%.": "twelve percent."})   # 稿子 1 個字，聽到 2 個
    gaps, _ = align_en.boundaries(texts, words)
    assert gaps[0] == (words[3][2], words[4][1])


def test_two_similar_pauses_at_join_fail():
    # 「12%. Wow.」：數字對不上，句子之間和段落之間的停頓又差不多長，寧可不切
    texts = ["The markets closed higher and stocks are up 12%. Wow.", "Next story here for you."]
    words = spoken(texts, gap_after=0.0, rewrite={"12%.": "twelve percent.", "Wow.": "Whoa."})
    with pytest.raises(RuntimeError, match="分不出來"):
        align_en.boundaries(texts, words)


def test_no_gap_at_all_at_join_fails():
    # 字數對不上，辨識器又把停頓都算進字裡（字和字之間沒有空檔）
    texts = ["Stocks are up 12%.", "Next story here."]
    words = [(w, round(0.3 * i, 2), round(0.3 * (i + 1), 2)) for i, w in enumerate("Stocks are up twelve percent Next story here".split())]
    with pytest.raises(RuntimeError, match="找不到停頓"):
        align_en.boundaries(texts, words)
