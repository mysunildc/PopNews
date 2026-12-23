"""tts.py：感嘆詞「欸」的分段與尾音拉長。"""
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import tts  # noqa: E402

SR = 32000


def tone(sec, f0=140.0, f1=None, amp=0.5):
    t = np.arange(int(sec * SR)) / SR
    freq = np.linspace(f0, f1 or f0, len(t))
    return (amp * np.sin(2 * np.pi * np.cumsum(freq) / SR)).astype(np.float32)


def silence(sec):
    return np.zeros(int(sec * SR), dtype=np.float32)


def test_split_interjections():
    text = "元旦起最低月薪三萬零九百，但，欸，勞保費率升到百分之十三，月薪四萬沒加薪。"
    assert tts.split_interjections(text) == ["元旦起最低月薪三萬零九百，但，", "欸，勞保費率升到百分之十三，月薪四萬沒加薪。"]
    assert tts.split_interjections("他們賺了四千億。不過，欸，台積電今天又漲了。") == ["他們賺了四千億。不過，", "欸，台積電今天又漲了。"]
    assert tts.split_interjections("欸，他離場還把金鏟子也帶走了。") == ["欸，他離場還把金鏟子也帶走了。"]
    assert tts.split_interjections("不過，欸，台積電今天又漲了。") == ["不過，欸，台積電今天又漲了。"]  # 前段太短
    assert tts.split_interjections("兩家的價差真的有夠大欸。結果還是大排長龍。") == ["兩家的價差真的有夠大欸。結果還是大排長龍。"]  # 句尾語氣詞


def test_wsola_copies_at_rate_one_and_stretches():
    x = tone(0.3, 140, 160)
    same = tts._wsola(x, SR, lambda u: u)
    n = min(len(same), len(x)) - 800
    assert np.abs(same[400:n] - x[400:n]).max() < 1e-4
    double = tts._wsola(x, SR, lambda u: u / 2)
    assert abs(len(double) - 2 * len(x)) <= 800
    assert 0.35 < np.sqrt((double ** 2).mean()) / np.sqrt((x ** 2).mean()) < 1.3  # 沒有相位抵銷或疊爆


def test_hold_interjection_lengthens_only_the_lead():
    lead, rest = tone(0.28, 135, 160), tone(1.0, 150)
    audio = np.concatenate([silence(0.05), lead, silence(0.2), rest])
    out = tts.hold_interjection(audio, SR, 2.0)
    grown = (len(out) - len(audio)) / SR
    assert 0.1 < grown < 0.25  # 0.28 秒裡約 0.14～0.18 秒的尾段變兩倍
    assert np.abs(out[-len(rest) + 1000:] - audio[-len(rest) + 1000:]).max() < 1e-6  # 後面的句子原樣
    assert tts.hold_interjection(audio, SR, 1.0) is audio
    glued = np.concatenate([tone(1.2, 140), silence(0.2), rest])  # 第一個音太長＝和後面黏在一起：不動
    assert tts.hold_interjection(glued, SR, 2.0) is glued


def test_hold_interjection_caps_the_pause_after():
    lead, rest = tone(0.28, 135, 160), tone(1.0, 150)
    audio = np.concatenate([silence(0.05), lead, silence(0.7), rest])
    kept = tts.hold_interjection(audio, SR, 2.0)
    capped = tts.hold_interjection(audio, SR, 2.0, 0.25)
    assert 0.38 < (len(kept) - len(capped)) / SR < 0.5  # 0.7 秒的停頓剩約 0.25 秒
    assert np.abs(capped[-20000:] - audio[-20000:]).max() < 1e-6
    # 下一個字開頭很小聲（擦音、氣音）：留的是停頓的後段，字頭不會被切掉
    soft = (0.005 * np.sin(np.arange(int(0.08 * SR)) * 0.9)).astype(np.float32)
    audio = np.concatenate([silence(0.05), lead, silence(0.6), soft, rest])
    capped = tts.hold_interjection(audio, SR, 2.0, 0.25)
    tail = len(soft) + len(rest)
    assert len(capped) < len(audio) and np.abs(capped[-tail:] - audio[-tail:]).max() < 1e-6


def test_trim_one_side():
    audio = np.concatenate([silence(0.3), tone(0.5), silence(0.4)])
    assert abs(len(tts._trim(audio, SR, head=False)) / SR - 0.82) < 0.03  # 只去尾巴
    assert abs(len(tts._trim(audio, SR, tail=False)) / SR - 0.92) < 0.03  # 只去開頭
