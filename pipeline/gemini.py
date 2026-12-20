"""Google Gemini API（X8）：只用來處理「封鎖 Claude、允許 Google AI」的新聞來源（美國版）。

金鑰讀自 ~/.claude/shared-credentials.md 的「Google Gemini API Key」區塊，只在程式內使用，不印出、不寫進 log。
"""
from __future__ import annotations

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
