"""回聽檢查裡不需要語音辨識的部分：找擦音。"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
import voice_check  # noqa: E402

SR = 32000


def tone(hz: float, sec: float, amp: float = 0.5):
    return (amp * np.sin(2 * np.pi * hz * np.arange(int(sec * SR)) / SR)).astype(np.float32)


def hiss(sec: float, amp: float = 0.2):
    """只有 5 kHz 以上的雜訊，像「ㄙ」。"""
    rng = np.random.default_rng(0)
    spec = np.fft.rfft(rng.standard_normal(int(sec * SR)))
    spec[np.fft.rfftfreq(int(sec * SR), 1 / SR) < 5000] = 0
    noise = np.fft.irfft(spec, int(sec * SR))
    return (amp * noise / np.abs(noise).max()).astype(np.float32)


def test_finds_hiss_between_vowels():
    audio = np.concatenate([tone(200, 0.3), hiss(0.08), tone(200, 0.3)])
    runs = voice_check.fricative_runs(audio, SR)
    assert len(runs) == 1
    start, end = runs[0]
    assert 0.27 < start < 0.33 and 0.36 < end < 0.42


def test_vowel_only_has_no_fricative():
    assert voice_check.fricative_runs(tone(200, 0.6), SR) == []


def test_too_short_or_too_quiet_does_not_count():
    blip = np.concatenate([tone(200, 0.3), hiss(0.01), tone(200, 0.3)])
    assert voice_check.fricative_runs(blip, SR) == []
    faint = np.concatenate([tone(200, 0.3), np.zeros(1600, np.float32), hiss(0.08, amp=0.002), tone(200, 0.3)])
    assert voice_check.fricative_runs(faint, SR) == []


def test_low_sample_rate_or_tiny_clip_is_skipped():
    assert voice_check.fricative_runs(tone(200, 0.5)[::4], 8000) is None
    assert voice_check.fricative_runs(np.zeros(10, np.float32), SR) is None
