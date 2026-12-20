"""字幕翻譯（pipeline/captions.py）的檔案處理，不呼叫模型、不上傳。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import captions  # noqa: E402

SRT = "1\n00:00:00,000 --> 00:00:04,600\n第一格\n\n2\n00:00:05,100 --> 00:00:10,528\n第二格\n\n"


def test_parse_srt():
    assert captions.parse_srt(SRT) == [("00:00:00,000 --> 00:00:04,600", "第一格"), ("00:00:05,100 --> 00:00:10,528", "第二格")]
    assert captions.parse_srt(SRT.replace("\n", "\r\n")) == captions.parse_srt(SRT)


def test_translate_keeps_timings_and_reuses_existing(monkeypatch, tmp_path):
    src = tmp_path / "captions.srt"
    src.write_text(SRT, encoding="utf-8")
    monkeypatch.setattr(captions, "work_dir", lambda key: tmp_path)
    monkeypatch.setattr(captions, "build", lambda key, lang=captions.LANGUAGE: src)
    calls = []

    def fake(prompt, schema):
        calls.append(schema["properties"]["lines"]["minItems"])
        return {"lines": ["First  cue", "Second cue"]}
    import write_script
    monkeypatch.setattr(write_script, "run_claude", fake)
    out = captions.translate("2026-12-20", "en")
    assert captions.parse_srt(out.read_text(encoding="utf-8")) == [
        ("00:00:00,000 --> 00:00:04,600", "First cue"), ("00:00:05,100 --> 00:00:10,528", "Second cue")]
    captions.translate("2026-12-20", "en")
    assert calls == [2]  # 第二次沿用已翻好的檔，不再呼叫模型
    src.write_text(SRT.replace("第二格", "改過的第二格"), encoding="utf-8")  # 時間沒變、文字改了：要重翻
    captions.translate("2026-12-20", "en")
    assert calls == [2, 2]


def test_translate_rejects_wrong_count(monkeypatch, tmp_path):
    import pytest
    import write_script
    src = tmp_path / "captions.srt"
    src.write_text(SRT, encoding="utf-8")
    monkeypatch.setattr(captions, "work_dir", lambda key: tmp_path)
    monkeypatch.setattr(captions, "build", lambda key, lang=captions.LANGUAGE: src)
    monkeypatch.setattr(write_script, "run_claude", lambda prompt, schema: {"lines": ["only one"]})
    with pytest.raises(RuntimeError):
        captions.translate("2026-12-20", "en")
    assert not (tmp_path / "captions-en.srt").exists()
