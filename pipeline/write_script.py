"""用 Claude Code（`claude -p`，走訂閱額度）把新聞改寫成短影音旁白稿。

早報、晚報：輸入 work/<代號>/news.json、config/style.md；另外讀上一集的稿子（晚報讀當天早報、早報讀前一晚的晚報），
和上一集同主題的最多 1 則（有後續發展的不算）。
一週回顧：不抓新聞，從本週各集的稿子挑 7 則，再從本週每天的新聞清單找後續報導來更新內容（分兩次問 Claude）。
輸出：work/<代號>/script.json
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import copy
import sys
from datetime import date

import history
from common import ROOT, editions, log, run_date, split_key, work_dir

MODEL = os.environ.get("POPNEWS_MODEL", "opus")
TIMEOUT = 600
MAX_CHART_LABEL = 7
MAX_SOURCES = 4  # 每則最多列幾個來源（片尾來源卡才看得完）
# 使用者指定（2026-12-06）：盡量一分鐘，硬上限 1 分 30 秒。語速實測每秒 3.5～4.1 字，開場約 6 秒、
# 片尾來源卡約 10 秒，所以所有 narration＋outro 超過這個字數就可能超過 90 秒。
# 這裡只是第一道；實際長度由 run_daily.py 在 render 前再量一次
# 使用者 2026-12-20：則數偏少、細節太多 → 早報、晚報從 4 則改成 6 則，每則 28～36 個字（原本約 55 個字），總長不變。
# 依據：Studio 數據觀眾平均只看 11～24 秒，一則 12 秒時只聽得到一兩則
MAX_BODY_CHARS = 270
MAX_REWRITES = 2
# 使用者指定（2026-12-12）：頻道叫「台灣新聞一分鐘」，要精選和台灣相關的新聞。和台灣無關的外國新聞
# 只有重大到會影響整個國際情勢的才能選，每天最多一則（早報、晚報合計；一週回顧那支也最多一則）。
# 和台灣有關的事、台灣相關的人物或公司在國外的發言或行為（例：黃仁勳），都算台灣的新聞。之前的稿子不追溯。
# 美國升息這種影響全球市場的消息算重大（使用者確認）
MAX_FOREIGN = 1

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["hook", "video_title", "stories", "outro", "description", "tags", "hashtags"],
    "properties": {
        "hook": {"type": "string", "description": "影片第一句話，12～20 個字，一句講完"},
        "video_title": {"type": "string", "description": "YouTube 標題的新聞部分，30 字內，用頓號串起二到三則重點，"
                        "第一個重點就是 hook 講的那則，寫成最讓人想點進來的說法；不含 hashtag、不要寫 PopNews、頻道名與日期"
                        "（程式會自動在後面加上「｜台灣新聞一分鐘 月/日 早報」）"},
        "stories": {
            "type": "array", "minItems": 5, "maxItems": 6,
            "items": {
                "type": "object", "additionalProperties": False,
                "required": ["headline", "category", "taiwan", "world_impact", "narration", "key_points", "source_urls"],
                "properties": {
                    "headline": {"type": "string", "description": "畫面大標，14 字內"},
                    "category": {"type": "string", "description": "例：政治、財經、社會、生活、科技、體育、國際"},
                    "taiwan": {"type": "boolean", "description": "和台灣相關的填 true：發生在台灣；和台灣有關的事（例：美國對台軍售、"
                               "美股大跌拖累台股）；和台灣相關的人物、公司、機關在國外的發言或行為（例：黃仁勳在美國國會作證、"
                               "台積電在美國設廠）。和台灣無關的外國新聞填 false（例：以色列換總理、美國升息但沒講到對台灣的影響）"},
                    "world_impact": {"type": "boolean", "description": "taiwan 填 false 的才看：重大到會影響整個國際情勢的填 true"
                                     "（例：大國之間開戰或停戰、美國升息這種影響全球市場的消息）；其他一律 false。taiwan 填 true 的這裡填 false"},
                    "narration": {"type": "string", "description": "這則的旁白"},
                    "key_points": {"type": "array", "maxItems": 2, "items": {"type": "string"},
                                   "description": "畫面重點字卡，最多 2 條，每條 16 字內"},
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

PROMPT = """你是「PopNews」每日台灣新聞短影音的編輯。下面是{window}台灣媒體的 RSS 新聞（JSON，含媒體、標題、網址、摘要）。

任務：
1. 頻道名稱是「台灣新聞一分鐘」，要精選和台灣相關的新聞。挑出今天最值得一般台灣民眾知道的 6 則新聞（真的湊不滿就 5 則），盡量涵蓋不同類別。同一事件被越多家媒體報導代表越受關注，優先挑；多家報導時合併成一則，source_urls 盡量列不同媒體的報導（每家挑一篇最完整的）。**和台灣無關的外國新聞原則上不選，只有重大到會影響整個國際情勢的（例：大國之間開戰或停戰、美國升息這種影響全球市場的消息）才能選，而且每天最多一則（早報、晚報合計）**；一般的外國新聞（例：以色列換總理）不選。和台灣有關的事、和台灣相關的人物或公司在國外的發言或行為（例：黃仁勳在美國國會作證）都算台灣的新聞。每則的 taiwan 欄要照實填。
2. 依照下方「旁白風格」用你自己的話改寫。**只能使用輸入摘要裡寫到的事實**，不可補充摘要以外的細節、數字、人名或推測；不逐句改寫單一篇報導，要用自己的句子重新敘述重點。
3. 影片順序是：hook → 各則新聞 → outro。hook 之後直接進第一則，沒有招呼語、也不唸日期（日期只顯示在畫面上）。hook 是觀眾滑到影片時聽到的第一句話，決定他要不要滑走：從今天最吸引人的那則新聞挑一個最讓人想聽下去的事實，用一句 12～20 個字的話丟出來（例：「川普離場，竟然把金鏟子帶走了！」），不要打招呼、不要報日期、不要用「今天要講」這類開場。hook 講的那則新聞要排在第一則，第一則 narration 接著把事情講清楚，不要重複 hook 的句子。hook 同樣只能用摘要裡的事實，不可誇大或製造懸疑騙點擊；如果第一則是有人傷亡等嚴肅新聞，hook 就平實地講重點。**每則 narration 只要 28～36 個字、一到兩句**（第一則可以到 42 個字）：只講最關鍵的事（誰、發生什麼事、結果或影響），背景、經過、次要的數字和人名都不要；觀眾想知道細節會去看說明欄的來源。全部旁白（hook＋所有 narration＋outro）合計 210～260 個字，大約一分鐘；**絕對不可超過 270 個字**（影片有 1 分 30 秒的硬上限），寧可少講一個細節。outro 一句就好。
4. 旁白是要給語音合成唸的：數字一律寫成國字唸法（例：「百分之一點二」「兩萬三千八百點」「十一月二十九號」），英文縮寫保留原文（配音會照美式唸法逐字母唸，例：ADR 唸成 A-D-R），不要用括號、表情符號、網址。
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


def intro_text(day: str, hook: str = "", tail: str = "。", greeting: bool = True) -> str:
    """開場段：hook（模型寫的第一句，使用者 2026-12-06 同意放在招呼語之前，讓觀眾一開始就聽到新聞）
    ＋固定招呼語與日期（使用者指定的唸法，不交給模型寫）。
    greeting=False（早報、晚報，使用者 2026-12-19 同意）：只唸 hook 就直接進第一則，日期只顯示在畫面上。
    Studio 數據：觀眾平均只看 11～24 秒，招呼語和日期佔掉開場約一半。hook 被拿掉時仍唸招呼語，開場才不會是空的。"""
    hook = hook.strip()
    if hook and hook[-1] not in "。！？":
        hook += "！"
    if hook and not greeting:
        return hook
    return f"{hook}HI! Pop News 來囉，今天是{zh_date(day)}{zh_weekday(day)}{tail}"


# 感嘆詞「欸」接在連接詞後面（「但欸，」）會被連著唸；前面補逗號，字幕與配音才會在「但」後面停一下
# （使用者 2026-12-23：「但欸」要斷成「但，欸」）。句尾的語氣詞（「差有夠大欸。」）不動
BARE_EI = re.compile(r"(但是|但|不過|可是|只是|結果|然後|而且|所以|沒想到|誰知道)欸(?=[，！])")


def pause_before_ei(script: dict) -> dict:
    for holder in [script, *script.get("stories", [])]:
        for field in ("hook", "narration"):
            if isinstance(holder.get(field), str):
                holder[field] = BARE_EI.sub(r"\1，欸", holder[field])
    return script


def clean_hashtags(raw: list) -> list[str]:
    """只留文字與數字（YouTube 的 hashtag 不能有空白與標點），去重，最多 3 個。"""
    tags = ["".join(ch for ch in str(t) if ch.isalnum()) for t in raw or []]
    return list(dict.fromkeys(t for t in tags if 2 <= len(t) <= 12))[:3]


CHANNEL_NAME = "台灣新聞一分鐘"
# 模型自己加在標題前後的「PopNews 12/5｜」「｜PopNews」「｜台灣新聞一分鐘 12/5」，或舊格式「PopNews 晚報 2026/12/10｜」；拿掉後由程式統一加
TITLE_TAG = re.compile(r"^\s*PopNews\s*(?:早報|晚報|一週回顧)?[\s\d/／.-]*[｜|]\s*"
                       r"|\s*[｜|]\s*(?:PopNews|台灣新聞一分鐘)[\s\d/／.-]*(?:早報|晚報|一週回顧)?\s*$", re.IGNORECASE)


def video_title(day: str, raw: str, tag: str = "") -> str:
    """標題＝新聞重點在前、頻道名與日期在後（使用者 2026-12-19 同意；手機上標題前段最顯眼，要留給新聞）：
    普發一萬過年前有望入帳、殺警案二審改判無期｜台灣新聞一分鐘 12/18 晚報。舊格式（2026-12-05）是「PopNews 2026/12/5｜…」。"""
    _, m, d = (int(x) for x in day.split("-"))
    return f"{TITLE_TAG.sub('', raw).strip()}｜{CHANNEL_NAME} {m}/{d} {tag}".rstrip()


def find_claude() -> str:
    exe = shutil.which("claude")
    if not exe:
        raise RuntimeError("找不到 claude CLI，請確認已安裝並登入")
    return exe


def run_claude(prompt: str, schema: dict = SCHEMA) -> dict:
    cmd = [find_claude(), "-p", "--model", MODEL, "--output-format", "json",
           "--json-schema", json.dumps(schema, ensure_ascii=False), "--tools", ""]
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


def attach_sources(script: dict, news: list[dict], min_stories: int = 3, max_sources: int = MAX_SOURCES) -> dict:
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
        story["sources"] = sources[:max_sources]
        proposed = story.pop("chart", None)
        chart = valid_chart(proposed, sources, by_url)  # 用全部來源核對，不只列出的前幾個
        if chart:
            story["chart"] = chart
        elif proposed:
            log(f"圖表的數字在來源摘要裡對不上，不用：{story['headline']} {proposed.get('items')}")
        kept.append(story)
    if len(kept) < min_stories:
        raise RuntimeError(f"有效新聞只剩 {len(kept)} 則，不足以成片")
    script["stories"] = kept
    return script


def body_chars(script: dict) -> int:
    """模型寫的旁白字數（不含程式固定加的招呼語與日期）。"""
    return len(script.get("hook", "")) + len(script["outro"]) + sum(len(s["narration"]) for s in script["stories"])


def drop_last_story(script: dict) -> dict:
    """拿掉最後一則。"""
    dropped = script["stories"].pop()
    retitle(script)
    return dropped


def retitle(script: dict) -> None:
    """標題與說明是模型照原本的則數寫的，拿掉幾則後會提到被拿掉的新聞，所以改用剩下各則的大標重組。"""
    heads = [s["headline"] for s in script["stories"]]
    title = "、".join(heads[:3])
    cfg = editions()[script.get("edition", "am")]
    script["video_title"] = video_title(script["date"], title, cfg["title_tag"]) if "date" in script else title
    lead = "本週回顧" if script.get("edition") == "week" else "今天的重點"
    script["description"] = f"{lead}：{'、'.join(heads)}。"


# ---- 早報、晚報：避開上一集講過的主題 ----
# 使用者 2026-12-19 決定：和上一集（晚報→當天早報、早報→前一晚的晚報）同主題的最多 1 則，有後續發展的不算。
# Studio 數據：早報重講前一晚的新聞時，續看比率掉到 37% 以下，觀看只有一兩百
PREV_RULES = """

【避免重覆】{prev}已經講過下面這幾則。這一集要以{prev}沒講過的主題為主：
- 每則都要填 repeat_of：和{prev}第幾則是同一個主題就填那一則的編號，都不是就填 0。
- 和{prev}同主題、又沒有新發展的，整支最多 {max_repeats} 則；這種重覆的新聞要盡量引用{prev}沒用過的媒體。
- 同主題但有後續新發展（新的數字、決定、回應、結果）的，followup 填 true，旁白只講新發展，不要重講{prev}講過的內容；這種不算在 {max_repeats} 則的限制內。沒有新發展就填 false。
- hook 不要用和{prev}重覆、又沒有新發展的那則。

{prev}講過的：
{stories}
"""

PM_TAIL = """
【晚報】這是晚上七點的晚報，上面的新聞清單是今天早上七點之後的報導。結尾改成說晚安、明天早上見。
"""


def repeat_schema() -> dict:
    schema = copy.deepcopy(SCHEMA)
    story = schema["properties"]["stories"]["items"]
    story["properties"]["repeat_of"] = {"type": "integer", "description": "和上一集第幾則同主題；不是就填 0"}
    story["properties"]["followup"] = {"type": "boolean", "description": "同主題且有後續新發展才填 true"}
    story["required"] += ["repeat_of", "followup"]
    return schema


def limit_repeats(script: dict, max_repeats: int) -> None:
    """和上一集同主題、又沒有新發展的，只留前 max_repeats 則（使用者 2026-12-10 指定晚報最多 2 則，2026-12-19 改成早晚報都最多 1 則）。"""
    kept, repeats = [], 0
    for index, story in enumerate(script["stories"]):
        plain = story.get("repeat_of", 0) > 0 and not story.get("followup")
        if plain and repeats >= max_repeats:
            log(f"和上一集重覆的主題超過 {max_repeats} 則，拿掉：{story['headline']}")
            if index == 0:
                script["hook"] = ""
            continue
        repeats += plain
        kept.append(story)
    if len(kept) < len(script["stories"]):
        script["stories"] = kept
        retitle(script)


# ---- 和台灣無關的外國新聞每天最多一則 ----
FOREIGN_PM = """

【外國新聞】今天早報已經講過和台灣無關的外國新聞（第 {ids} 則），今天的額度用完了：晚報每則都要和台灣相關。和早報那則同主題的（repeat_of 填那一則）不算新的一則。
"""

FOREIGN_NOTE = "\n\n注意：你上一版有不該選的外國新聞：和台灣無關的外國新聞（taiwan 填 false）只有重大到會影響整個國際情勢的才能選，今天最多 {allowed} 則。這次請改挑和台灣相關的新聞補上。"


def morning_foreign(day: str) -> set[int]:
    """當天早報裡和台灣無關的外國新聞的編號（1 起算，和 PM_RULES 的編號一致）。這條規則之前的稿子沒有 taiwan 欄，不算。"""
    return {i for i, s in enumerate(history.morning_stories(day), 1) if s.get("taiwan") is False}


def foreign_excess(script: dict, allowed: int, same_topic: set[int]) -> list[int]:
    """要拿掉的和台灣無關的外國新聞（索引）：不夠重大的，或超過額度的。晚報和早報那則外國新聞同主題的算同一則，不另外佔額度。"""
    extra, used = [], 0
    for index, story in enumerate(script["stories"]):
        if story.get("taiwan") is not False or story.get("repeat_of", 0) in same_topic:
            continue
        if not story.get("world_impact") or used >= allowed:
            extra.append(index)
        else:
            used += 1
    return extra


def limit_foreign(script: dict, allowed: int, same_topic: set[int]) -> None:
    extra = foreign_excess(script, allowed, same_topic)
    for index in extra:
        story = script["stories"][index]
        why = "超過今天的額度" if story.get("world_impact") else "不夠重大"
        log(f"和台灣無關的外國新聞{why}（今天額度 {allowed} 則），拿掉：{story['headline']}")
    if 0 in extra:
        script["hook"] = ""  # hook 講的是第一則
    if extra:
        script["stories"] = [s for i, s in enumerate(script["stories"]) if i not in extra]
        retitle(script)


# ---- 一週回顧：先挑 7 則，再找後續報導來更新 ----
PICK_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["picks"],
    "properties": {"picks": {"type": "array", "minItems": 5, "maxItems": 7, "items": {
        "type": "object", "additionalProperties": False, "required": ["ids", "keywords"],
        "properties": {
            "ids": {"type": "array", "minItems": 1, "items": {"type": "integer"},
                    "description": "這個主題在清單裡的編號；同一件事在不同天播過就全部列出"},
            "keywords": {"type": "array", "minItems": 2, "maxItems": 4, "items": {"type": "string"},
                         "description": "用來在新聞標題裡找後續報導的關鍵詞：人名、公司、機關、事件名，每個 2～6 個字"},
        }}}},
}

PICK_PROMPT = """你是「PopNews」台灣新聞短影音的編輯，要做「一週回顧」。下面是這一週（{start}～{end}）早報、晚報播過的每一則新聞（JSON，含編號、日期、標題、旁白）。

請挑出這一週最重要、一般台灣民眾最該知道的 {count} 個主題，依重要程度排序，盡量涵蓋不同類別：
- 同一件事在不同天播過，算同一個主題，ids 要把那幾則的編號都列出來。
- 這個頻道叫「台灣新聞一分鐘」，主題要和台灣相關（和台灣相關的人物或公司在國外的發言或行為也算台灣的）。和台灣無關的外國主題只有重大到會影響整個國際情勢的才能選，最多一個。
- 每個主題給 2～4 個關鍵詞，程式會用它們在這一週的新聞標題與摘要裡找後續報導。要挑報導裡一定會出現的詞（人名、公司、機關、事件名），不要用「政府」「台灣」「新聞」這類太泛的詞。

本週播過的新聞：
{stories}
"""

WEEK_PROMPT = """你是「PopNews」台灣新聞短影音的編輯，要做週日晚上的「一週回顧」。下面是這一週（{start}～{end}）挑出來的 {count} 個主題（JSON）。每個主題有：
- aired：這一週播過的內容（日期與當時的旁白）。
- sources：當時引用的報導（媒體、標題、網址、摘要）。
- later：播出之後才出現的相關報導（媒體、標題、網址、摘要、時間），可能是後續發展，也可能只是剛好提到同一個詞的無關新聞，請自己判斷。

任務：
1. {count} 個主題各寫成一則，依重要程度排序。每則用一兩句交代這件事，講的是「到今天為止的最新狀況」：later 裡如果有後續新發展（新的數字、決定、回應、結果），旁白要以最新發展為準並點出變化，updated 填 true；沒有後續就照 aired 的內容濃縮，updated 填 false。
2. **只能使用 aired、sources、later 裡寫到的事實**，不可補充其他細節、數字、人名或推測；用自己的話重新敘述，不要照抄當時的旁白。
3. 依照下方「旁白風格」寫。影片順序是：hook → 招呼語與日期（程式固定加上「HI! Pop News 來囉，今天是…，帶你回顧這一週的大新聞。」，你不用寫）→ 各則 → outro。hook 是影片第一句話，從這一週最受矚目的那則挑一個事實，用 12～20 個字講出來，那一則要排第一；不要打招呼、不要報日期。outro 提醒新聞來源放在下面，並說下週見。
4. 全部旁白（hook＋所有 narration＋outro）合計 340～400 個字，整支影片大約兩分鐘；**絕對不可超過 450 個字**（影片有 3 分鐘的硬上限）。每則大約 45～55 個字。
5. 這是回顧，事情發生在前幾天：不要把前幾天的事說成「今天」，用「週一」「週三」「這禮拜」這類說法，日期以 aired 的日期為準。
6. 旁白是要給語音合成唸的：數字一律寫成國字唸法，英文縮寫保留原文（配音會照美式唸法逐字母唸，例：ADR 唸成 A-D-R），不要用括號、表情符號、網址。使用繁體中文與台灣用語。
7. source_urls 必須逐字複製該主題 sources 或 later 裡的網址，每則 1～2 個；有用到 later 的後續報導就一定要列那一篇。
8. chart（選填）：該則用到的報導摘要裡有 2～4 個同單位、可互相比較的數字才給，value 照摘要裡的阿拉伯數字寫；否則不要給。
9. 每則的 taiwan、world_impact 欄要照實填；和台灣無關的外國新聞只有重大到會影響整個國際情勢的才能放，整支最多一則。
10. video_title 用頓號串起二到三則最重要的主題；description 用兩三句話說明這是本週回顧與有哪些重點；hashtags 給 2～3 個本週的主題詞。

旁白風格：
{style}

今天日期：{date}（{weekday}）

本週主題：
{topics}
"""

MAX_LATER = 8  # 每個主題最多給模型幾篇後續報導


def aired_at(story: dict) -> str:
    """這則播出的時間（早報 07:00、晚報 19:00），之後才發布的報導才算後續。"""
    return f"{story['date']}T{'07' if story['edition'] == 'am' else '19'}:00:00+08:00"


def week_topics(picks: list[dict], stories: list[dict], news: list[dict]) -> list[dict]:
    by_id = {s["id"]: s for s in stories}
    by_url = {n["url"]: n for n in news}
    topics = []
    for pick in picks:
        aired = [by_id[i] for i in dict.fromkeys(pick["ids"]) if i in by_id]
        if not aired:
            continue
        used = list(dict.fromkeys(src["url"] for s in aired for src in s.get("sources", [])))
        last = max(aired_at(s) for s in aired)
        words = [w for w in pick["keywords"] if len(w) >= 2]
        later = [n for n in news if n["url"] not in used and n["published"] > last
                 and any(w in n["title"] + n.get("summary", "") for w in words)]
        later.sort(key=lambda n: n["published"], reverse=True)
        topics.append({
            "keywords": words,
            "aired": [{"date": s["date"], "headline": s["headline"], "narration": s["narration"]} for s in aired],
            "sources": [{"outlet": by_url[u]["outlet"], "title": by_url[u]["title"], "url": u,
                         "summary": by_url[u].get("summary", "")} for u in used if u in by_url],
            "later": [{"outlet": n["outlet"], "title": n["title"], "url": n["url"], "summary": n.get("summary", ""),
                       "published": n["published"][:16]} for n in later[:MAX_LATER]],
        })
    return topics


def week_schema(count: int) -> dict:
    schema = copy.deepcopy(SCHEMA)
    stories = schema["properties"]["stories"]
    stories["minItems"] = stories["maxItems"] = count
    # 一週回顧每則比較長，字卡照舊最多 3 條（早報、晚報每則只有一兩句，SCHEMA 裡是 2 條）
    stories["items"]["properties"]["key_points"] = {"type": "array", "maxItems": 3, "items": {"type": "string"},
                                                    "description": "畫面重點字卡，每條 16 字內"}
    stories["items"]["properties"]["updated"] = {"type": "boolean", "description": "有用到後續報導更新內容才填 true"}
    stories["items"]["required"].append("updated")
    return schema


def write_week(day: str, cfg: dict, style: str):
    """回傳（產生稿子的函式、可引用的新聞清單）。"""
    stories, news = history.week_stories(day), history.week_news(day)
    count = cfg["stories"]
    if len(stories) < count:
        raise RuntimeError(f"本週只播過 {len(stories)} 則新聞，不足以挑 {count} 則做回顧")
    days = history.week_days(day)
    listing = [{"id": s["id"], "date": s["date"], "headline": s["headline"], "narration": s["narration"]} for s in stories]
    log(f"一週回顧：本週播過 {len(stories)} 則、新聞清單 {len(news)} 則，請 claude 挑 {count} 個主題")
    picks = run_claude(PICK_PROMPT.format(start=days[0], end=day, count=count,
                                          stories=json.dumps(listing, ensure_ascii=False)), PICK_SCHEMA)["picks"]
    topics = week_topics(picks, stories, news)
    for n, topic in enumerate(topics, 1):
        log(f"主題 {n}：{topic['aired'][0]['headline']}（關鍵詞 {'、'.join(topic.pop('keywords'))}；後續報導 {len(topic['later'])} 篇）")
    prompt = WEEK_PROMPT.format(start=days[0], end=day, count=len(topics), style=style, date=day, weekday=zh_weekday(day),
                                topics=json.dumps(topics, ensure_ascii=False))
    schema = week_schema(len(topics))
    return (lambda note="": run_claude(prompt + note, schema)), news


def write_daily(key: str, day: str, edition: str, cfg: dict, style: str):
    news_file = work_dir(key) / "news.json"
    if not news_file.exists():
        raise RuntimeError(f"找不到 {news_file}，請先用同一個代號跑 fetch_news.py")
    news = json.loads(news_file.read_text(encoding="utf-8"))
    compact = [{"outlet": n["outlet"], "title": n["title"], "url": n["url"], "summary": n["summary"]} for n in news]
    window = "今天早上七點之後" if edition == "pm" else "過去 24 小時"
    prompt = PROMPT.format(window=window, style=style, date=day, news=json.dumps(compact, ensure_ascii=False))
    schema = SCHEMA
    if edition == "pm":
        prompt += PM_TAIL
        used = morning_foreign(day)
        if used:
            prompt += FOREIGN_PM.format(ids="、".join(map(str, sorted(used))))
    label, previous = history.previous_edition(day, edition)
    if previous:
        listing = [{"編號": i, "標題": s["headline"], "旁白": s["narration"],
                    "來源媒體": sorted({src["outlet"] for src in s.get("sources", [])})}
                   for i, s in enumerate(previous, 1)]
        prompt += PREV_RULES.format(prev=label, max_repeats=cfg["max_repeats"],
                                    stories=json.dumps(listing, ensure_ascii=False))
        schema = repeat_schema()
        log(f"避開{label}講過的 {len(previous)} 則（重覆最多 {cfg['max_repeats']} 則，有後續發展的不算）")
    else:
        log(f"找不到上一集的稿子，{cfg['label']}不做避重")
    log(f"呼叫 claude -p（model={MODEL}），輸入 {len(news)} 則新聞")
    return (lambda note="": run_claude(prompt + note, schema)), news


def main() -> int:
    key = run_date(sys.argv)
    day, edition = split_key(key)
    cfg = editions()[edition]
    out_dir = work_dir(key, create=True)
    style = (ROOT / "config" / "style.md").read_text(encoding="utf-8")
    generate, news = write_week(day, cfg, style) if edition == "week" else write_daily(key, day, edition, cfg, style)
    max_chars, min_stories = cfg["max_body_chars"], cfg["min_stories"]

    same_topic = morning_foreign(day) if edition == "pm" else set()
    allowed = max(0, MAX_FOREIGN - len(same_topic))

    def build(note: str) -> dict:
        script = pause_before_ei(attach_sources(generate(note), news, min_stories, cfg["max_sources"]))
        script["date"], script["edition"] = day, edition  # retitle 重組標題時要用
        if "max_repeats" in cfg:
            limit_repeats(script, cfg["max_repeats"])
        return script

    def produce(note: str = "") -> dict:
        script = build(note)
        if foreign_excess(script, allowed, same_topic):
            log(f"有不夠重大或超過額度（今天 {allowed} 則）的外國新聞，請模型改挑和台灣相關的新聞")
            script = build(note + FOREIGN_NOTE.format(allowed=allowed))
        limit_foreign(script, allowed, same_topic)  # 重寫後還是超過就直接拿掉
        if len(script["stories"]) < min_stories:
            raise RuntimeError(f"拿掉重覆與超額的新聞之後只剩 {len(script['stories'])} 則，不足以成片")
        return script

    script = produce()
    for _ in range(MAX_REWRITES):
        if body_chars(script) <= max_chars:
            break
        log(f"旁白 {body_chars(script)} 字，超過上限 {max_chars}，請模型重寫短一點")
        # 模型不擅長數字數：把上一版每則的字數和這次每則的上限直接告訴它，比只給總數有效
        # 除數用模型這次會寫的則數（上一版可能有幾則被剔除，剩下的比較少）；hook 被清空時也預留它的字數
        lens = [len(s["narration"]) for s in script["stories"]]
        target = cfg.get("stories", SCHEMA["properties"]["stories"]["maxItems"])
        each = (cfg["rewrite_chars"] - max(len(script.get("hook", "")), 20) - len(script["outro"])) // max(target, len(lens))
        note = (f"\n\n注意：你上一版的 hook＋narration＋outro 合計 {body_chars(script)} 個字，超過上限。"
                f"上一版各則 narration 的字數依序是 {'、'.join(map(str, lens))}。"
                f"這次 hook＋narration＋outro 請寫到 {cfg['rewrite_chars']} 個字以內：一樣寫滿 {target} 則，"
                f"每則 narration 最多 {each} 個字，只留最重要的一兩句。")
        script = produce(note)
    while body_chars(script) > max_chars and len(script["stories"]) > min_stories:
        before = body_chars(script)
        log(f"重寫後仍有 {before} 字，拿掉最後一則：{drop_last_story(script)['headline']}")
    script["hashtags"] = clean_hashtags(script.get("hashtags"))
    script = {"intro": intro_text(day, script.get("hook", ""), cfg["intro_tail"], cfg.get("greeting", True)), **script}
    script["video_title"] = video_title(day, script["video_title"], cfg["title_tag"])
    path = out_dir / "script.json"
    path.write_text(json.dumps(script, ensure_ascii=False, indent=1), encoding="utf-8")
    chars = sum(len(s) for s in [script["intro"], script["outro"], *(x["narration"] for x in script["stories"])])
    log(f"稿子完成（{cfg['label']}）：{len(script['stories'])} 則、旁白 {chars} 字 → {path}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        log(f"write_script 失敗：{exc}")
        sys.exit(1)
