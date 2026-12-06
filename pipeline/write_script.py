"""用 Claude Code（`claude -p`，走訂閱額度）把當天新聞改寫成短影音旁白稿。

輸入：work/<日期>/news.json、config/style.md
輸出：work/<日期>/script.json
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from datetime import date

from common import ROOT, log, run_date, work_dir

MODEL = os.environ.get("POPNEWS_MODEL", "opus")
TIMEOUT = 600
MAX_CHART_LABEL = 7
MAX_SOURCES = 4  # 每則最多列幾個來源（片尾來源卡才看得完）
# 使用者指定（2026-12-06）：盡量一分鐘，硬上限 1 分 30 秒。語速實測每秒 3.5～4.1 字，開場約 6 秒、
# 片尾來源卡約 10 秒，所以所有 narration＋outro 超過這個字數就可能超過 90 秒。
# 這裡只是第一道；實際長度由 run_daily.py 在 render 前再量一次
MAX_BODY_CHARS = 270
MAX_REWRITES = 2

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["hook", "video_title", "stories", "outro", "description", "tags", "hashtags"],
    "properties": {
        "hook": {"type": "string", "description": "影片第一句話（在招呼語之前），12～20 個字，一句講完"},
        "video_title": {"type": "string", "description": "YouTube 標題的新聞部分，30 字內，用頓號串起二到三則重點；"
                        "不含 hashtag、不要寫 PopNews 與日期（程式會自動在前面加上「PopNews 年/月/日｜」）"},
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
                    "chart": {
                        "type": "object", "additionalProperties": False, "required": ["title", "unit", "items"],
                        "description": "選填。摘要裡有 2～4 個同單位、可互相比較的數字時才給，否則不要給這個欄位",
                        "properties": {
                            "title": {"type": "string", "description": "圖表標題，14 字內"},
                            "unit": {"type": "string", "description": "數值單位，例：億美元、萬張、度、%"},
                            "items": {"type": "array", "minItems": 2, "maxItems": 4, "items": {
                                "type": "object", "additionalProperties": False, "required": ["label", "value"],
                                "properties": {"label": {"type": "string", "description": "7 字內"},
                                               "value": {"type": "number", "description": "不可為負數"}}}},
                        },
                    },
                },
            },
        },
        "outro": {"type": "string", "description": "結尾旁白"},
        "description": {"type": "string", "description": "YouTube 說明欄的摘要段落（不含來源，程式會自動附上）"},
        "tags": {"type": "array", "maxItems": 10, "items": {"type": "string"}},
        "hashtags": {"type": "array", "minItems": 2, "maxItems": 3, "items": {"type": "string"},
                     "description": "當天主題的 hashtag，不含 # 號、不含空白，每個 2～6 個字"},
    },
}

PROMPT = """你是「PopNews」每日台灣新聞短影音的編輯。下面是過去 24 小時台灣媒體的 RSS 新聞（JSON，含媒體、標題、網址、摘要）。

任務：
1. 挑出今天最值得一般台灣民眾知道的 4 則新聞（3～5 則皆可），盡量涵蓋不同類別。同一事件被越多家媒體報導代表越受關注，優先挑；多家報導時合併成一則，source_urls 盡量列不同媒體的報導（每家挑一篇最完整的）。
2. 依照下方「旁白風格」用你自己的話改寫。**只能使用輸入摘要裡寫到的事實**，不可補充摘要以外的細節、數字、人名或推測；不逐句改寫單一篇報導，要用自己的句子重新敘述重點。
3. 影片順序是：hook → 招呼語與日期（程式固定加上「HI! Pop News 來囉，今天是…」，你不用寫）→ 各則新聞 → outro。hook 是觀眾滑到影片時聽到的第一句話，決定他要不要滑走：從今天最吸引人的那則新聞挑一個最讓人想聽下去的事實，用一句 12～20 個字的話丟出來（例：「川普離場，竟然把金鏟子帶走了！」），不要打招呼、不要報日期、不要用「今天要講」這類開場。hook 講的那則新聞要排在第一則，第一則 narration 接著把事情講清楚，不要重複 hook 的句子。hook 同樣只能用摘要裡的事實，不可誇大或製造懸疑騙點擊；如果第一則是有人傷亡等嚴肅新聞，hook 就平實地講重點。全部旁白（hook＋所有 narration＋outro）合計 210～260 個字，加上開場大約一分鐘；**絕對不可超過 270 個字**（影片有 1 分 30 秒的硬上限），寧可少講一個細節。
4. 旁白是要給語音合成唸的：數字一律寫成國字唸法（例：「百分之一點二」「兩萬三千八百點」「十一月二十九號」），英文縮寫保留原文，不要用括號、表情符號、網址。
5. 使用繁體中文與台灣用語。
6. source_urls 必須逐字複製輸入清單中的網址，不可自己編造。
7. 統計圖表（chart，選填）：某則新聞的摘要裡如果有 2～4 個同單位、可以互相比較的數字（例：兩個金額、各方票數、今明高低溫），就給 chart，畫面會畫成長條圖。value 的數字必須照摘要裡的阿拉伯數字寫（摘要寫「3650億美元」就給 value 3650、unit「億美元」，不要自己換算單位），不可為負數；只有一個數字、數字不能比較、或摘要沒有明確數字時不要給。
8. hashtags：給 2～3 個當天新聞的主題詞，挑觀眾會拿來搜尋的人名、公司、事件或議題（例：台積電、川普、油價），不要用「新聞」「重點」這類泛稱；不含 # 號與空白。固定的 #台灣新聞 #PopNews 由程式加，不用給。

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


def intro_text(day: str, hook: str = "") -> str:
    """開場段：hook（模型寫的第一句，使用者 2026-12-06 同意放在招呼語之前，讓觀眾一開始就聽到新聞）
    ＋固定招呼語與日期（使用者指定的唸法，不交給模型寫）。"""
    hook = hook.strip()
    if hook and hook[-1] not in "。！？":
        hook += "！"
    return f"{hook}HI! Pop News 來囉，今天是{zh_date(day)}{zh_weekday(day)}。"


def clean_hashtags(raw: list) -> list[str]:
    """只留文字與數字（YouTube 的 hashtag 不能有空白與標點），去重，最多 3 個。"""
    tags = ["".join(ch for ch in str(t) if ch.isalnum()) for t in raw or []]
    return list(dict.fromkeys(t for t in tags if 2 <= len(t) <= 12))[:3]


# 模型自己加在標題前後的「PopNews 12/5｜」「｜PopNews」；拿掉後由程式統一加
TITLE_TAG = re.compile(r"^\s*PopNews[\s\d/／.-]*[｜|]\s*|\s*[｜|]\s*PopNews[\s\d/／.-]*$", re.IGNORECASE)


def video_title(day: str, raw: str) -> str:
    """固定的標題開頭（使用者指定，2026-12-05）：PopNews 2026/12/5｜台積電…"""
    y, m, d = (int(x) for x in day.split("-"))
    return f"PopNews {y}/{m}/{d}｜{TITLE_TAG.sub('', raw).strip()}"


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


def number_in_text(value: float, text: str) -> bool:
    """數值的阿拉伯數字寫法有沒有出現在文字裡（3650、3,650、1.2 都算）。"""
    shown = str(int(value)) if float(value).is_integer() else str(value)
    plain = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", text)  # 只拿掉千分位逗號
    tail = r"0*(?!\d)" if "." in shown else r"(?:\.0+)?(?!\d|\.\d)"  # 6.4 對得上 6.40，6 對不上 6.4
    return re.search(rf"(?<![\d.]){re.escape(shown)}{tail}", plain) is not None


def valid_chart(chart: dict | None, sources: list[dict], by_url: dict) -> dict | None:
    """圖表的每個數字都要在這則來源的標題或摘要裡找得到，否則整張不用（防止編造或換算錯）。"""
    if not chart:
        return None
    items = [i for i in chart.get("items", []) if i.get("label") and isinstance(i.get("value"), (int, float))]
    if any(len(i["label"]) > MAX_CHART_LABEL for i in items):  # 畫面上標籤欄只放得下這麼多字
        return None
    text = " ".join(by_url[s["url"]]["title"] + " " + by_url[s["url"]]["summary"] for s in sources)
    if not 2 <= len(items) <= 4 or any(i["value"] < 0 or not number_in_text(i["value"], text) for i in items)             or not any(i["value"] > 0 for i in items):
        return None
    return {"title": chart.get("title", ""), "unit": chart.get("unit", ""), "items": items}


def attach_sources(script: dict, news: list[dict]) -> dict:
    """把網址換成完整來源資訊；丟掉不在輸入清單內的網址（防止編造）。"""
    by_url = {n["url"]: n for n in news}
    kept = []
    for story in script["stories"]:
        sources = [{"outlet": by_url[u]["outlet"], "title": by_url[u]["title"], "url": u}
                   for u in dict.fromkeys(story.pop("source_urls")) if u in by_url]
        if not sources:
            log(f"丟棄沒有有效來源的新聞：{story['headline']}")
            if story is script["stories"][0]:
                script["hook"] = ""  # hook 講的是第一則；那則不用了，開場就不能再提它
            continue
        story["sources"] = sources[:MAX_SOURCES]
        proposed = story.pop("chart", None)
        chart = valid_chart(proposed, sources, by_url)  # 用全部來源核對，不只列出的前幾個
        if chart:
            story["chart"] = chart
        elif proposed:
            log(f"圖表的數字在來源摘要裡對不上，不用：{story['headline']} {proposed.get('items')}")
        kept.append(story)
    if len(kept) < 3:
        raise RuntimeError(f"有效新聞只剩 {len(kept)} 則，不足以成片")
    script["stories"] = kept
    return script


def body_chars(script: dict) -> int:
    """模型寫的旁白字數（不含程式固定加的招呼語與日期）。"""
    return len(script.get("hook", "")) + len(script["outro"]) + sum(len(s["narration"]) for s in script["stories"])


def drop_last_story(script: dict) -> dict:
    """拿掉最後一則。標題與說明是模型照原本的則數寫的，會提到被拿掉的那則，所以改用剩下各則的大標重組。"""
    dropped = script["stories"].pop()
    heads = [s["headline"] for s in script["stories"]]
    title = "、".join(heads[:3])
    script["video_title"] = video_title(script["date"], title) if "date" in script else title
    script["description"] = f"今天的重點：{'、'.join(heads)}。"
    return dropped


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
    for _ in range(MAX_REWRITES):
        if body_chars(script) <= MAX_BODY_CHARS:
            break
        log(f"旁白 {body_chars(script)} 字，超過上限 {MAX_BODY_CHARS}，請模型重寫短一點")
        note = (f"\n\n注意：你上一版的 hook＋narration＋outro 合計 {body_chars(script)} 個字，超過上限。"
                f"這次 hook＋narration＋outro 請寫到 250 個字以內，每則只留最重要的兩三句。")
        script = attach_sources(run_claude(prompt + note), news)
    while body_chars(script) > MAX_BODY_CHARS and len(script["stories"]) > 3:
        before = body_chars(script)
        log(f"重寫後仍有 {before} 字，拿掉最後一則：{drop_last_story(script)['headline']}")
    script["hashtags"] = clean_hashtags(script.get("hashtags"))
    script = {"intro": intro_text(out_dir.name, script.get("hook", "")), **script, "date": out_dir.name}
    script["video_title"] = video_title(out_dir.name, script["video_title"])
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
