"""Google Gemini API（X8）：處理「封鎖 Claude、允許 Google AI」的新聞來源，以及唸英文稿（美國版）。

唸稿（speak）：使用者 2026-12-25 說美國版唸起來像 1950 年代的人，試聽後選了 Gemini 語音模型＋「現代新聞主播」的語氣描述。
送出去的只有稿子文字；使用者的聲音不上傳，音色仍在本機用 Seed-VC 轉。

金鑰讀自 ~/.claude/shared-credentials.md 的「Google Gemini API Key」區塊，只在程式內使用，不印出、不寫進 log。
"""
from __future__ import annotations

import base64
import json
import time
import re
import urllib.error
import urllib.request
from pathlib import Path

from common import log

MODELS = ["gemini-pro-latest", "gemini-flash-latest"]  # 前一個失敗（額度、暫時錯誤）就換下一個
TIMEOUT = 300
BUSY_RETRIES = 2    # 模型忙線（HTTP 500／503）時，同一個模型再試幾次
BUSY_WAIT_SEC = 20
API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
TTS_API = "https://generativelanguage.googleapis.com/v1beta/interactions"
TTS_TIMEOUT = 180
TTS_TRIES = 4
# 免費額度：每天 10 次（2026-12-26 實測的錯誤訊息），每分鐘也只能幾次。每分鐘的 429 等一下就好，每天的等也沒用；忙線（500／503）也常見
TTS_WAIT_SEC = {429: 30, 500: 15, 503: 15}


def api_key() -> str:
    text = (Path.home() / ".claude" / "shared-credentials.md").read_text(encoding="utf-8")
    block = text.split("## Google Gemini API Key", 1)[1].split("\n## ", 1)[0]
    return re.search(r"\*\*Key\*\*：`([^`]+)`", block).group(1)


def ask(prompt: str, schema: dict) -> dict:
    """問 Gemini，回傳符合 schema 的 JSON。錯誤訊息只留狀態碼與開頭一小段（不含金鑰）。"""
    body = json.dumps({"contents": [{"role": "user", "parts": [{"text": prompt}]}],
                       "generationConfig": {"responseMimeType": "application/json", "responseJsonSchema": schema}}).encode()
    last = "沒有可用的模型"
    for model in MODELS:
        for attempt in range(1 + BUSY_RETRIES):
            req = urllib.request.Request(API.format(model=model), data=body,
                                         headers={"x-goog-api-key": api_key(), "Content-Type": "application/json"})
            busy = False
            try:
                with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                    res = json.load(resp)
                return json.loads(res["candidates"][0]["content"]["parts"][0]["text"])
            except urllib.error.HTTPError as exc:
                last = f"{model} HTTP {exc.code}：{exc.read()[:200]!r}"
                busy = exc.code in (500, 503)  # 伺服器忙線是暫時的，等一下再試同一個模型；429 是額度用完，等也沒用
            except Exception as exc:  # 逾時、回傳格式不對
                last = f"{model} {exc!r}"[:300]
            if not busy or attempt == BUSY_RETRIES:
                break
            log(f"Gemini 忙線，{BUSY_WAIT_SEC} 秒後再試：{last}")
            time.sleep(BUSY_WAIT_SEC)
        log(f"Gemini 失敗，換下一個模型：{last}")
    raise RuntimeError(f"Gemini 失敗：{last}")


def speak(text: str, model: str, voice: str, style: str) -> bytes:
    """請 Gemini 語音模型照 style 描述的語氣唸一段文字，回傳 wav 檔的內容（24 kHz、單聲道、16 位元）。"""
    body = json.dumps({
        "model": model,
        "input": [{"type": "user_input", "content": [{
            "type": "text", "text": text, "annotations": [{"type": "speech_metadata", "style": style}]}]}],
        "response_format": {"type": "audio"},
        "generation_config": {"speech_config": [{"voice": voice}]},
    }).encode()
    last = ""
    for attempt in range(TTS_TRIES):
        req = urllib.request.Request(TTS_API, data=body, headers={"x-goog-api-key": api_key(), "Content-Type": "application/json"})
        wait = None
        try:
            with urllib.request.urlopen(req, timeout=TTS_TIMEOUT) as resp:
                res = json.load(resp)
            data = [c["data"] for step in res.get("steps", []) for c in step.get("content", []) if c.get("data")]
            if not data:
                raise RuntimeError("回應裡沒有聲音")
            wav = base64.b64decode(data[-1])
            if wav[:4] != b"RIFF":
                raise RuntimeError("回傳的不是 wav")
            return wav
        except urllib.error.HTTPError as exc:
            detail = exc.read()[:200]
            last = f"HTTP {exc.code}：{detail!r}"
            wait = None if b"per day" in detail else TTS_WAIT_SEC.get(exc.code)
        except Exception as exc:  # 逾時、回傳格式不對
            last = f"{exc!r}"[:300]
        if wait is None or attempt + 1 == TTS_TRIES:
            break
        log(f"Gemini 語音暫時不能用，{wait} 秒後再試：{last}")
        time.sleep(wait)
    raise RuntimeError(f"Gemini 語音失敗：{last}")
