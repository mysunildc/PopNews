"""Gemini 唸稿：回應解析與重試（不連網）。"""
import base64
import io
import json
import sys
import urllib.error
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
import gemini  # noqa: E402

WAV = b"RIFF" + b"\0" * 40


def ok(wav: bytes = WAV):
    body = {"steps": [{"content": [{"type": "audio", "data": base64.b64encode(wav).decode()}]}]}
    return io.BytesIO(json.dumps(body).encode())


def http_error(code: int):
    return urllib.error.HTTPError("https://example.invalid", code, "x", {}, io.BytesIO(b'{"error":"x"}'))


@pytest.fixture
def calls(monkeypatch):
    """replies 依序是每次呼叫的結果（例外就丟出去）；回傳送出的請求與等待的秒數。"""
    state = {"replies": [], "requests": [], "sleeps": []}

    def urlopen(req, timeout=None):
        state["requests"].append(req)
        reply = state["replies"].pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(gemini, "api_key", lambda: "test-key")
    monkeypatch.setattr(gemini.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(gemini.time, "sleep", state["sleeps"].append)
    monkeypatch.setattr(gemini, "log", lambda msg: None)
    return state


def test_returns_wav_and_sends_style(calls):
    calls["replies"] = [ok()]
    assert gemini.speak("Hello.", "model-x", "Charon", "news anchor") == WAV
    body = json.loads(calls["requests"][0].data)
    assert body["model"] == "model-x"
    assert body["generation_config"]["speech_config"] == [{"voice": "Charon"}]
    content = body["input"][0]["content"][0]
    assert content["text"] == "Hello." and content["annotations"][0]["style"] == "news anchor"


def test_waits_and_retries_on_rate_limit_and_busy(calls):
    calls["replies"] = [http_error(429), http_error(503), ok()]
    assert gemini.speak("Hello.", "m", "v", "s") == WAV
    assert calls["sleeps"] == [gemini.TTS_WAIT_SEC[429], gemini.TTS_WAIT_SEC[503]]


def test_gives_up_after_all_tries(calls):
    calls["replies"] = [http_error(503)] * gemini.TTS_TRIES
    with pytest.raises(RuntimeError, match="503"):
        gemini.speak("Hello.", "m", "v", "s")
    assert len(calls["sleeps"]) == gemini.TTS_TRIES - 1


def test_other_errors_fail_at_once_without_leaking_key(calls):
    calls["replies"] = [http_error(400)]
    with pytest.raises(RuntimeError) as info:
        gemini.speak("Hello.", "m", "v", "s")
    assert calls["sleeps"] == [] and "test-key" not in str(info.value)


def test_rejects_reply_without_audio_or_not_wav(calls):
    calls["replies"] = [io.BytesIO(b'{"steps": []}')]
    with pytest.raises(RuntimeError, match="沒有聲音"):
        gemini.speak("Hello.", "m", "v", "s")
    calls["replies"] = [ok(b"OggS....")]
    with pytest.raises(RuntimeError, match="不是 wav"):
        gemini.speak("Hello.", "m", "v", "s")
