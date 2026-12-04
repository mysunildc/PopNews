"""用 Claude Code（`claude -p`，走訂閱額度）把當天新聞改寫成短影音旁白稿。

輸入：work/<日期>/news.json、config/style.md
輸出：work/<日期>/script.json
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from datetime import date

from common import ROOT, log, run_date, work_dir

MODEL = os.environ.get("POPNEWS_MODEL", "opus")
TIMEOUT = 600
MAX_SOURCES = 4  # 每則最多列幾個來源（片尾來源卡才看得完）

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["video_title", "stories", "outro", "description", "tags"],
    "properties": {
        "video_title": {"type": "string", "description": "YouTube 標題，40 字內，不含 hashtag"},
        "stories": {
            "type": "array", "minItems": 3, "maxItems": 5,
            "items": {
                "type": "object", "additionalProperties": False,
                "required": ["headline", "category", "narration", "key_points", "source_urls"],
                "properties": {
                    "headline": {"type": "string", "description": "畫面大標，14 字內"},
                    "category": {"type": "string", "description": "例：政治、財經、社會、生活、科技、體育、國際"},
                    "narration": {"type": "string", "description": "這則的旁白"},
                    "key_points": {"type": "array", "maxItems": 3, "items": {"type": "string"},
                                   "description": "畫面重點字卡，每條 16 字內"},
                    "source_urls": {"type": "array", "minItems": 1, "items": {"type": "string"},
                                    "description": "這則參考的新聞網址，必須逐字取自輸入清單"},
                },
            },
        },
        "outro": {"type": "string", "description": "結尾旁白"},
        "description": {"type": "string", "description": "YouTube 說明欄的摘要段落（不含來源，程式會自動附上）"},
        "tags": {"type": "array", "maxItems": 10, "items": {"type": "string"}},
    },
}

PROMPT = """你是「PopNews」每日台灣新聞短影音的編輯。下面是過去 24 小時台灣媒體的 RSS 新聞（JSON，含媒體、標題、網址、摘要）。

任務：
1. 挑出今天最值得一般台灣民眾知道的 4 則新聞（3～5 則皆可），盡量涵蓋不同類別。同一事件被越多家媒體報導代表越受關注，優先挑；多家報導時合併成一則，source_urls 盡量列不同媒體的報導（每家挑一篇最完整的）。
2. 依照下方「旁白風格」用你自己的話改寫。**只能使用輸入摘要裡寫到的事實**，不可補充摘要以外的細節、數字、人名或推測；不逐句改寫單一篇報導，要用自己的句子重新敘述重點。
3. 開場白由程式固定加上（打招呼＋今天日期與星期），你不用寫；第一則 narration 直接講新聞，不要再打招呼或報日期。全部旁白（所有 narration＋outro）合計 210～260 個字，加上開場大約一分鐘。
4. 旁白是要給語音合成唸的：數字一律寫成國字唸法（例：「百分之一點二」「兩萬三千八百點」「十一月二十九號」），英文縮寫保留原文，不要用括號、表情符號、網址。
5. 使用繁體中文與台灣用語。
6. source_urls 必須逐字複製輸入清單中的網址，不可自己編造。

旁白風格：
{style}

今天日期：{date}

新聞清單：
{news}
"""


ZH_DIGITS = "零一二三四五六七八九"


def zh_number(n: int) -> str:
    """1～99 的國字唸法：十二、二十五、三十一。"""
    tens, ones = divmod(n, 10)
    return ((ZH_DIGITS[tens] if tens > 1 else "") + "十" if tens else "") + (ZH_DIGITS[ones] if ones else "")


def zh_date(day: str) -> str:
    """2026-12-25 → 二零二六年十二月二十五日（年份逐字唸）。"""
    y, m, d = day.split("-")
    return "".join(ZH_DIGITS[int(c)] for c in y) + f"年{zh_number(int(m))}月{zh_number(int(d))}日"


def zh_weekday(day: str) -> str:
    """2026-12-04 → 星期五。"""
    return "星期" + "一二三四五六日"[date.fromisoformat(day).weekday()]


def intro_text(day: str) -> str:
    """固定開場白（使用者指定的唸法），不交給模型寫。"""
    return f"HI! Pop News 來囉，今天是{zh_date(day)}{zh_weekday(day)}。"


def find_claude() -> str:
    exe = shutil.which("claude")
    if not exe:
        raise RuntimeError("找不到 claude CLI，請確認已安裝並登入")
    return exe


def run_claude(prompt: str) -> dict:
    cmd = [find_claude(), "-p", "--model", MODEL, "--output-format", "json",
           "--json-schema", json.dumps(SCHEMA, ensure_ascii=False), "--tools", ""]
    env = {k: v for k, v in os.environ.items() if not k.startswith("ANTHROPIC_")}  # 確保走訂閱登入
    proc = subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8",
                          timeout=TIMEOUT, cwd=ROOT, env=env)
    if proc.returncode != 0:
        raise RuntimeError(f"claude 失敗（exit {proc.returncode}）：{proc.stderr[-1000:] or proc.stdout[-1000:]}")
    envelope = json.loads(proc.stdout)
    if envelope.get("is_error"):
        raise RuntimeError(f"claude 回報錯誤：{envelope.get('result')}")
    data = envelope.get("structured_output")
    if data is None:
        data = json.loads(envelope["result"])
    return data


def attach_sources(script: dict, news: list[dict]) -> dict:
    """把網址換成完整來源資訊；丟掉不在輸入清單內的網址（防止編造）。"""
    by_url = {n["url"]: n for n in news}
    kept = []
    for story in script["stories"]:
        sources = [{"outlet": by_url[u]["outlet"], "title": by_url[u]["title"], "url": u}
                   for u in dict.fromkeys(story.pop("source_urls")) if u in by_url]
        if not sources:
            log(f"丟棄沒有有效來源的新聞：{story['headline']}")
            continue
        story["sources"] = sources[:MAX_SOURCES]
        kept.append(story)
    if len(kept) < 3:
        raise RuntimeError(f"有效新聞只剩 {len(kept)} 則，不足以成片")
    script["stories"] = kept
    return script


def main() -> int:
    out_dir = work_dir(run_date(sys.argv))
    news_file = out_dir / "news.json"
    if not news_file.exists():
        raise RuntimeError(f"找不到 {news_file}，請先用同一個日期跑 fetch_news.py")
    news = json.loads(news_file.read_text(encoding="utf-8"))
    style = (ROOT / "config" / "style.md").read_text(encoding="utf-8")
    compact = [{"outlet": n["outlet"], "title": n["title"], "url": n["url"], "summary": n["summary"]} for n in news]
    prompt = PROMPT.format(style=style, date=out_dir.name, news=json.dumps(compact, ensure_ascii=False))
    log(f"呼叫 claude -p（model={MODEL}），輸入 {len(news)} 則新聞")
    script = attach_sources(run_claude(prompt), news)
    script = {"intro": intro_text(out_dir.name), **script, "date": out_dir.name}
    path = out_dir / "script.json"
    path.write_text(json.dumps(script, ensure_ascii=False, indent=1), encoding="utf-8")
    chars = sum(len(s) for s in [script["intro"], script["outro"], *(x["narration"] for x in script["stories"])])
    log(f"稿子完成：{len(script['stories'])} 則、旁白 {chars} 字 → {path}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        log(f"write_script 失敗：{exc}")
        sys.exit(1)
