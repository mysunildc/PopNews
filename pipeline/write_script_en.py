"""英文寫稿（美國版，P3）：Claude 為主；封鎖 Claude、允許 Google AI 的來源只交給 Gemini（X8）。

  POPNEWS_REGION=us python pipeline/write_script_en.py [代號]

早報、晚報（使用者 2026-12-20 定案的做法）：
  1. news.json 裡 ai=google 的新聞（華盛頓郵報等）不給 Claude。先請 Gemini 把它們整理成「今天的大題目」清單：
     只有題目（8 個字以內）、類別、哪幾家報了，不含內容。
  2. Claude 讀自己能讀的新聞（ai=claude）加上這份題目清單，選出最受關注的 4 則並寫稿。選到只在題目清單裡的題目時，
     Claude 不寫，只留位置。
  3. 留位置的那一則由 Gemini 用那幾家的標題與摘要寫，再請 Gemini 自己對照原文複查一次；來源標上 via=google，
     說明欄會寫「summarized by Google AI」。
  Gemini 任何一步失敗，就退回只用 Claude 能讀的來源重寫整份。
  和上一集同主題的最多 1 則（有後續發展的不算），做法同台灣版。
一週回顧：從本週各集挑 7 則，再從本週的新聞清單找後續報導更新（只給 Claude 它能讀的來源）。
選題與寫作規則在 config/regions/<地區>/rules.md；字數、則數、結尾在 editions.json。
輸出：work/<地區>/<代號>/script.json（欄位和台灣版相同，另有 lang）。
"""
from __future__ import annotations

import copy
import json
import re
import sys
from datetime import date, datetime, timedelta

import gemini
import history
from common import REGION_DIR, TZ, editions, log, make_key, region, run_date, split_key, work_dir
from write_script import run_claude

CATEGORIES = ["Politics", "World", "Business", "Tech", "Science", "Justice", "Health", "Weather", "Sports", "Entertainment", "Life"]
LIMITED = {"Politics": 1, "Business": 1}  # 這幾類整支最多幾則；其他類別每類一則
MAX_REWRITES = 2
MAX_LATER = 8


class GeminiFailed(RuntimeError):
    """Gemini 那一則寫不出來或複查沒過：退回只用 Claude 能讀的來源。"""


def words(text: str) -> int:
    return len(text.split())


def body_words(script: dict) -> int:
    """模型寫的旁白字數：hook＋各則（結尾是固定句，不算）。"""
    return words(script.get("hook", "")) + sum(words(s["narration"]) for s in script["stories"])


def compact(items: list[dict], fields=("outlet", "section", "title", "url", "summary")) -> str:
    return json.dumps([{k: n[k] for k in fields if k in n} for n in items], ensure_ascii=False)


# ---- schema ----
def story_schema(radar: bool = False, prev: bool = False, updated: bool = False) -> dict:
    props = {
        "headline": {"type": "string", "description": "On-screen headline, max 34 characters"},
        "category": {"type": "string", "enum": CATEGORIES},
        "narration": {"type": "string"},
        # 早報、晚報每則只有一兩句，字卡最多 2 條；一週回顧每則較長，照舊 3 條
        "key_points": {"type": "array", "maxItems": 3 if updated else 2, "items": {"type": "string"},
                       "description": "On-screen bullet cards, each max 30 characters"},
        "source_urls": {"type": "array", "items": {"type": "string"}, "description": "Copied verbatim from the input"},
    }
    if radar:
        props["radar_topic"] = {"type": "integer", "description": "-1 for a story you wrote from the news items; otherwise "
                                "the index of the radar topic this slot is reserved for"}
    if prev:
        props["repeat_of"] = {"type": "integer", "description": "Number of the previous-edition story on the same topic; 0 if none"}
        props["followup"] = {"type": "boolean", "description": "true only if same topic AND there is a new development"}
    if updated:
        props["updated"] = {"type": "boolean", "description": "true if you used a later report to update the story"}
    return {"type": "object", "additionalProperties": False, "required": list(props), "properties": props}


def script_schema(count: int, **flags) -> dict:
    return {"type": "object", "additionalProperties": False, "required": ["hook", "video_title", "stories", "description"],
            "properties": {
                "hook": {"type": "string", "description": "First spoken line, 8-14 words, one sentence"},
                "video_title": {"type": "string", "description": "YouTube title news part, max 70 characters, 2-3 key points "
                                "joined by commas; no channel name or date"},
                "stories": {"type": "array", "minItems": count, "maxItems": count, "items": story_schema(**flags)},
                "description": {"type": "string", "description": "YouTube description summary paragraph, 1-2 sentences "
                                "(sources are appended by the program)"}}}


# ---- 早報、晚報 ----
DAILY = """{rules}

Below are RSS items from U.S. news outlets from {window} (JSON with outlet, section, title, url, summary). "section" is only the feed the item came from (top, money, tech, sports, entertainment, health-science).

Tasks:
1. Pick exactly {count} stories following the selection rules above.
2. Order: hook, then the stories. The hook is the first thing a viewer hears while scrolling: one punchy, factual sentence (8-14 words) about the most compelling story, which must be story 1; no greeting, no date, no "today we're covering". Story 1's narration then explains it without repeating the hook. Never exaggerate or bait; if story 1 involves deaths or violence, keep the hook plain.
3. Length: hook plus all narration together {lo}-{hi} words (about one minute when read aloud). Never exceed {max} words. Each story's narration is 1-2 short spoken sentences, {each_lo}-{each_hi} words (story 1 may run up to {first} words): only the single most important fact and its result or impact, no background, no minor numbers or names; viewers who want details will open the sources in the description. Do not write a sign-off; the program adds it.
4. source_urls must be copied verbatim from the news items, one per outlet.
{extra}
Today's date: {date} ({weekday})

News items:
{news}
"""

RADAR_PROMPT = """Below are today's RSS items from several U.S. news outlets (JSON with outlet, section, title, url, summary). List the up to 10 most important news topics for a broad American audience. For each give only a neutral topic label of at most 8 words (who/what, no details, no numbers, no quotes), a category, and which outlets carried it. Skip gossip, reviews, opinion and advice.

"""

RADAR_SCHEMA = {"type": "object", "required": ["topics"], "properties": {"topics": {"type": "array", "maxItems": 10, "items": {
    "type": "object", "required": ["topic", "category", "outlets"], "properties": {
        "topic": {"type": "string", "description": "Neutral topic label, at most 8 words, no details or numbers"},
        "category": {"type": "string"}, "outlets": {"type": "array", "items": {"type": "string"}}}}}}}

RADAR_RULES = """
Editors' radar: the numbered topics below are what other major U.S. outlets (NOT in your news items) are leading with, with the outlets that carried each. Treat them as additional coverage when judging which stories the most Americans care about: a topic covered both in your items and in the radar counts as covered by more outlets.
- If one of your picks is a radar topic that does NOT appear in your news items, do not write it: set radar_topic to its index, leave narration empty, key_points and source_urls empty, and give only headline and category. Another writer fills it in with about {fill} words, so budget your own words accordingly (hook plus your own narration about {own_lo}-{own_hi} words in that case). At most one such pick.
- If a pick appears in your news items, write it normally from those items only and set radar_topic to -1.
- Never use the radar text itself as a source of facts. Story 1 must be one you write yourself.
{radar}
"""

PREV_RULES = """
Avoid repeats: {prev} already covered the stories below. This edition should lead with topics it did not cover.
- Fill repeat_of for every story: the number of the {prev} story on the same topic, or 0 if none.
- Same topic with no new development: at most {max_repeats} such story in the whole video, and cite outlets {prev} did not use where possible.
- Same topic WITH a new development (a new number, decision, response or result): set followup to true and narrate only what is new; these do not count toward the limit. Otherwise followup is false.
- The hook must not be about a repeated story with no new development.

Covered in {prev}:
{stories}
"""

FILL_PROMPT = """Write one story for a one-minute U.S. news briefing read aloud by a text-to-speech voice. Topic: "{topic}".

{writing}

1-2 short spoken sentences, {each_lo}-{each_hi} words in total: only the single most important fact and its result or impact. Use ONLY facts stated in the titles and summaries below. headline: on-screen, max 34 characters. key_points: up to 2 on-screen bullets, each max 30 characters. source_urls: copied verbatim from the items you used, one per outlet.
{note}
Today's date: {date} ({weekday})

News items:
{news}
"""

FILL_SCHEMA = {"type": "object", "required": ["headline", "narration", "key_points", "source_urls"], "properties": {
    "headline": {"type": "string"}, "narration": {"type": "string"},
    "key_points": {"type": "array", "maxItems": 3, "items": {"type": "string"}},
    "source_urls": {"type": "array", "minItems": 1, "items": {"type": "string"}}}}

VERIFY_PROMPT = """You are a fact checker. Below is a short news narration and the only source items it may rely on (titles and summaries). List every factual claim in the narration (names, numbers, dates, places, actions, attributions) that is NOT stated in the source items. If every claim is supported, return supported=true and an empty list.

Narration:
{narration}

Source items:
{news}
"""

VERIFY_SCHEMA = {"type": "object", "required": ["supported", "unsupported"], "properties": {
    "supported": {"type": "boolean"}, "unsupported": {"type": "array", "items": {"type": "string"}}}}


def make_radar(theirs: list[dict], out_dir) -> list[dict]:
    """請 Gemini 把只有它能讀的新聞整理成題目清單。失敗就回傳空清單（這一集只用 Claude 能讀的來源）。"""
    if not theirs:
        return []
    try:
        topics = gemini.ask(RADAR_PROMPT + compact(theirs), RADAR_SCHEMA)["topics"]
    except Exception as exc:
        log(f"Gemini 整理題目清單失敗，這一集只用 Claude 能讀的來源：{exc}")
        return []
    topics = [{"topic": " ".join(str(t["topic"]).split()[:10]), "category": str(t["category"])[:30],
               "outlets": [str(o)[:40] for o in t.get("outlets", [])][:6]} for t in topics if t.get("topic")]
    (out_dir / "radar.json").write_text(json.dumps(topics, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"Gemini 從 {len(theirs)} 則（{len({n['outlet'] for n in theirs})} 家）整理出 {len(topics)} 個題目")
    return topics


def writing_rules(rules: str) -> str:
    """rules.md 的 Writing 段（給 Gemini 寫單則用）。"""
    return rules.split("Writing:", 1)[1].strip() if "Writing:" in rules else rules


def gemini_story(story: dict, topic: dict, theirs: list[dict], rules: str, day: str, span: list[int]) -> None:
    """請 Gemini 寫 Claude 留位置的那一則，並自己複查；沒過就重寫一次，再沒過丟 GeminiFailed。

    Gemini 本身出錯（額度用完、忙線、逾時、回傳格式不對、讀不到金鑰）也一律算 GeminiFailed，
    上層才會退回只用 Claude 能讀的來源重寫，不會整集失敗。
    """
    try:
        _gemini_story(story, topic, theirs, rules, day, span)
    except GeminiFailed:
        raise
    except Exception as exc:
        raise GeminiFailed(f"Gemini 出錯：{exc!r}"[:300]) from exc


def _gemini_story(story: dict, topic: dict, theirs: list[dict], rules: str, day: str, span: list[int]) -> None:
    by_url = {n["url"]: n for n in theirs}
    note = ""
    for attempt in (1, 2):
        got = gemini.ask(FILL_PROMPT.format(topic=topic["topic"], writing=writing_rules(rules), note=note, date=day,
                                            each_lo=span[0], each_hi=span[1],
                                            weekday=date.fromisoformat(day).strftime("%A"), news=compact(theirs)), FILL_SCHEMA)
        urls = [u for u in dict.fromkeys(got["source_urls"]) if u in by_url]
        count = words(got["narration"])
        problems = []
        if not urls:
            problems.append("source_urls must be copied from the news items")
        if not span[0] - 2 <= count <= span[1] + 3:  # 稍微放寬，差一兩個字不值得重寫
            problems.append(f"the narration has {count} words; it must be {span[0]}-{span[1]}")
        if not problems:
            check = gemini.ask(VERIFY_PROMPT.format(narration=got["narration"],
                                                    news=compact([by_url[u] for u in urls], ("outlet", "title", "summary"))),
                               VERIFY_SCHEMA)
            if not check["supported"]:
                problems.append("these claims are not in the items you cited: " + "; ".join(check["unsupported"][:5]))
        if not problems:
            story.update(headline=got["headline"][:40], narration=got["narration"].strip(),
                         key_points=[k[:40] for k in got["key_points"][:2]], source_urls=urls, via="google")
            log(f"Gemini 寫了一則（{count} 個字，來源 {'、'.join(sorted({by_url[u]['outlet'] for u in urls}))}），複查通過")
            return
        log(f"Gemini 寫的那一則第 {attempt} 次沒過：{len(problems)} 個問題")
        note = "\nYour previous version had problems: " + " | ".join(problems) + ". Fix them.\n"
    raise GeminiFailed("Gemini 寫的那一則兩次都沒過複查")


def previous(day: str, edition: str) -> tuple[str, list[dict]]:
    """上一集（英文名稱、各則）：晚報看當天早報；早報看前一晚的晚報，沒有就看前一天早報。"""
    yesterday = (date.fromisoformat(day) - timedelta(days=1)).isoformat()
    candidates = [(day, "am", "this morning's edition")] if edition == "pm" else \
        [(yesterday, "pm", "last night's edition"), (yesterday, "am", "yesterday morning's edition")]
    for d, ed, label in candidates:
        file = work_dir(make_key(d, ed)) / "script.json"
        if file.exists():
            stories = json.loads(file.read_text(encoding="utf-8")).get("stories")
            if stories:
                return label, stories
    return "", []


def write_daily(key: str, day: str, edition: str, cfg: dict, rules: str):
    """回傳（產生稿子的函式、可引用的新聞清單）。產生函式的參數：補充說明、要不要用題目清單。"""
    out_dir = work_dir(key)
    news = json.loads((out_dir / "news.json").read_text(encoding="utf-8"))
    mine = [n for n in news if n.get("ai", "claude") == "claude"]
    theirs = [n for n in news if n.get("ai") == "google"]
    radar = make_radar(theirs, out_dir)
    label, prev = previous(day, edition)
    lo, hi = cfg["words"]
    window = "this morning onward (this is the evening edition)" if edition == "pm" else "the past 24 hours"
    prev_text = ""
    if prev:
        listing = [{"number": i, "headline": s["headline"], "narration": s["narration"],
                    "outlets": sorted({src["outlet"] for src in s.get("sources", [])})} for i, s in enumerate(prev, 1)]
        prev_text = PREV_RULES.format(prev=label, max_repeats=cfg["max_repeats"], stories=json.dumps(listing, ensure_ascii=False))
        log(f"避開上一集講過的 {len(prev)} 則（重覆最多 {cfg['max_repeats']} 則，有後續發展的不算）")
    log(f"Claude 可讀 {len(mine)} 則（{len({n['outlet'] for n in mine})} 家），只交給 Gemini 的 {len(theirs)} 則")
    span = cfg["story_words"]  # 每則旁白的字數範圍

    def generate(note: str = "", use_radar: bool = True) -> dict:
        with_radar = bool(radar) and use_radar
        extra = prev_text
        if with_radar:
            fill = sum(span) // 2  # Gemini 那一則大約佔的字數
            extra = RADAR_RULES.format(own_lo=lo - fill, own_hi=hi - fill, fill=fill,
                                       radar=json.dumps([{"index": i, **t} for i, t in enumerate(radar)], ensure_ascii=False)) + extra
        prompt = DAILY.format(rules=rules, window=window, count=cfg["stories"], lo=lo, hi=hi, max=cfg["max_body_words"],
                              each_lo=span[0], each_hi=span[1], first=cfg["first_story_words"],
                              extra=extra, date=day, weekday=date.fromisoformat(day).strftime("%A"), news=compact(mine))
        data = run_claude(prompt + note, script_schema(cfg["stories"], radar=with_radar, prev=bool(prev)))
        for index, story in enumerate(data["stories"]):
            pick = story.pop("radar_topic", -1)
            if pick < 0:
                continue
            if index == 0 or pick >= len(radar):
                raise GeminiFailed("Claude 把只有題目清單裡有的題目放在第一則，或給了不存在的編號")
            log(f"第 {index + 1} 則選了只有 Gemini 那幾家有的題目（題目清單第 {pick} 個），交給 Gemini 寫")
            gemini_story(story, radar[pick], theirs, rules, day, span)
        return data

    return generate, news


# ---- 檢查與整理 ----
def attach_sources(script: dict, news: list[dict], min_stories: int, max_sources: int) -> dict:
    """把網址換成完整來源資訊。Claude 寫的只能引用它讀得到的新聞，Gemini 寫的只能引用它那幾家；不符的網址丟掉。"""
    by_url = {n["url"]: n for n in news}
    kept = []
    for index, story in enumerate(script["stories"]):
        via = story.pop("via", "")
        wanted = "google" if via == "google" else "claude"
        sources, seen = [], set()
        for url in dict.fromkeys(story.pop("source_urls")):
            item = by_url.get(url)
            if not item or item.get("ai", "claude") != wanted or item["outlet"] in seen:
                continue
            seen.add(item["outlet"])
            sources.append({"outlet": item["outlet"], "title": item["title"], "url": url, **({"via": via} if via else {})})
        if not sources or not story["narration"].strip():
            log(f"丟棄沒有有效來源或沒有旁白的新聞：{story['headline']}")
            if index == 0:
                script["hook"] = ""
            continue
        story["sources"] = sources[:max_sources]
        kept.append(story)
    if len(kept) < min_stories:
        raise RuntimeError(f"有效新聞只剩 {len(kept)} 則，不足以成片")
    script["stories"] = kept
    return script


def category_excess(stories: list[dict]) -> list[int]:
    """類別重覆或超過上限的那幾則（索引）；前面的優先保留。"""
    seen: dict[str, int] = {}
    extra = []
    for index, story in enumerate(stories):
        cat = story["category"]
        if seen.get(cat, 0) >= LIMITED.get(cat, 1):
            extra.append(index)
        seen[cat] = seen.get(cat, 0) + 1
    return extra


def retitle(script: dict) -> None:
    """拿掉幾則之後，標題與說明改用剩下各則的大標重組。"""
    heads = [s["headline"] for s in script["stories"]]
    script["video_title"] = ", ".join(heads[:3])
    lead = "This week's biggest stories" if script.get("edition") == "week" else "Today's top stories"
    script["description"] = f"{lead}: {'; '.join(heads)}."


def drop_stories(script: dict, indexes: list[int], why: str) -> None:
    for index in indexes:
        log(f"{why}，拿掉：{script['stories'][index]['headline']}")
    if 0 in indexes:
        script["hook"] = ""
    script["stories"] = [s for i, s in enumerate(script["stories"]) if i not in indexes]
    retitle(script)


def repeat_excess(stories: list[dict], max_repeats: int) -> list[int]:
    extra, repeats = [], 0
    for index, story in enumerate(stories):
        if story.get("repeat_of", 0) > 0 and not story.get("followup"):
            repeats += 1
            if repeats > max_repeats:
                extra.append(index)
    return extra


def drop_last_story(script: dict) -> dict:
    """影片太長時 run_daily.py 會呼叫：拿掉最後一則，標題與說明用剩下的各則重組。"""
    dropped = script["stories"].pop()
    retitle(script)
    heads = [s["headline"] for s in script["stories"]]
    cfg = editions()[script.get("edition", "am")]
    script["video_title"] = video_title(script["date"], script["video_title"], region()["channel"]["name"], cfg["title_tag"], heads)
    return dropped


TITLE_TAIL = re.compile(r"\s*[|｜]\s*US One Minute.*$", re.IGNORECASE)


def video_title(day: str, raw: str, channel: str, tag: str, heads: list[str]) -> str:
    """新聞重點在前、頻道名與日期在後：Mangione Sentenced, Ford Recall | US One Minute 12/19 PM。超過 100 字元就少放一個重點。"""
    _, m, d = (int(x) for x in day.split("-"))
    tail = f" | {channel} {m}/{d} {tag}".rstrip()
    raw = TITLE_TAIL.sub("", raw).strip()
    for candidate in [raw, ", ".join(heads[:3]), ", ".join(heads[:2]), heads[0][:60]]:
        if candidate and len(candidate) + len(tail) <= 100:
            return candidate + tail
    return tail.lstrip(" |")


def intro_text(hook: str, tail: str = "") -> str:
    hook = hook.strip()
    if hook and hook[-1] not in ".!?":
        hook += "."
    return " ".join(x for x in (hook, tail) if x)


# ---- 一週回顧 ----
PICK_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["picks"],
    "properties": {"picks": {"type": "array", "minItems": 5, "maxItems": 7, "items": {
        "type": "object", "additionalProperties": False, "required": ["ids", "keywords"],
        "properties": {
            "ids": {"type": "array", "minItems": 1, "items": {"type": "integer"},
                    "description": "Numbers of the aired stories on this topic; list all if it aired on several days"},
            "keywords": {"type": "array", "minItems": 2, "maxItems": 4, "items": {"type": "string"},
                         "description": "Names used to find later reports in headlines: people, companies, agencies, teams, events"},
        }}}},
}

PICK_PROMPT = """You are the editor of "US One Minute" preparing the Sunday "Week in Review". Below is every story aired this week ({start} to {end}) in the morning and evening editions (JSON with id, date, category, headline, narration).

Pick the {count} most important topics of the week for a broad American audience, ordered by importance, covering different categories where possible (at most 2 Politics and 2 Business topics):
- The same event aired on several days is one topic; list all of those ids.
- Give 2-4 keywords per topic. The program searches this week's headlines and summaries for them to find later reports, so choose words that would certainly appear (a person, company, agency, team or event name), not generic words like "government" or "news".

Aired this week:
{stories}
"""

WEEK_PROMPT = """{rules}

You are writing the Sunday "Week in Review". Below are {count} topics picked from this week ({start} to {end}) as JSON. Each has:
- aired: what was broadcast (date and narration at the time).
- sources: the reports cited then (outlet, title, url, summary). Some have no title or summary; for those rely on the aired narration.
- later: reports published after it aired (outlet, title, url, summary, time). They may be real follow-ups or unrelated items that only share a word; judge for yourself.

Tasks:
1. Write one story per topic, ordered by importance. In one or two sentences give where things stand as of today: if "later" has a real new development (a new number, decision, response or result), lead with it and set updated to true.
2. Use ONLY facts in aired, sources and later. Do not copy the earlier narration; retell it.
3. Order: hook, then the stories. The hook is one punchy, factual sentence (8-14 words) about the biggest story of the week, which must be story 1; no greeting. The program adds "Here's your week in review." after the hook and the sign-off at the end; do not write them.
4. Length: hook plus all narration together {lo}-{hi} words (about two minutes). Never exceed {max} words. About 30-36 words per story.
5. This is a review: events happened earlier in the week, so say "on Monday", "on Wednesday", "this week", using the aired dates. Never say "today".
6. source_urls must be copied verbatim from that topic's sources or later, 1-2 per story; if you used a later report, list it.
7. The category rule is relaxed for the review: at most 2 Politics and 2 Business stories.
8. video_title joins the 2-3 biggest topics with commas; description says in 1-2 sentences that this is the week in review and what it covers.

Today's date: {date} ({weekday})

Topics:
{topics}
"""


def aired_at(story: dict, slots: dict) -> datetime:
    """這則播出的時間（當地時間的早報／晚報時段），之後才發布的報導才算後續。"""
    return datetime.fromisoformat(f"{story['date']}T{slots[story['edition']]['time']}:00").replace(tzinfo=TZ)


def week_topics(picks: list[dict], stories: list[dict], news: list[dict], slots: dict) -> list[dict]:
    by_id = {s["id"]: s for s in stories}
    by_url = {n["url"]: n for n in news}
    readable = [n for n in news if n.get("ai", "claude") == "claude"]  # 後續報導只給 Claude 它能讀的
    topics = []
    for pick in picks:
        aired = [by_id[i] for i in dict.fromkeys(pick["ids"]) if i in by_id]
        if not aired:
            continue
        used = list(dict.fromkeys(src["url"] for s in aired for src in s.get("sources", [])))
        last = max(aired_at(s, slots) for s in aired)
        keys = [w.lower() for w in pick["keywords"] if len(w) >= 3]
        later = [n for n in readable if n["url"] not in used and datetime.fromisoformat(n["published"]) > last
                 and any(w in (n["title"] + " " + n.get("summary", "")).lower() for w in keys)]
        later.sort(key=lambda n: n["published"], reverse=True)
        sources = []
        for url in used:
            item = by_url.get(url)
            if not item:
                continue
            open_to_claude = item.get("ai", "claude") == "claude"
            sources.append({"outlet": item["outlet"], "url": url,
                            **({"title": item["title"], "summary": item.get("summary", "")} if open_to_claude else {})})
        topics.append({
            "keywords": pick["keywords"],
            "aired": [{"date": s["date"], "headline": s["headline"], "narration": s["narration"]} for s in aired],
            "sources": sources,
            "later": [{"outlet": n["outlet"], "title": n["title"], "url": n["url"], "summary": n.get("summary", ""),
                       "published": n["published"][:16]} for n in later[:MAX_LATER]],
        })
    return topics


def write_week(day: str, cfg: dict, rules: str):
    stories, news = history.week_stories(day), history.week_news(day)
    count = cfg["stories"]
    if len(stories) < count:
        raise RuntimeError(f"本週只播過 {len(stories)} 則新聞，不足以挑 {count} 則做回顧")
    days = history.week_days(day)
    listing = [{"id": s["id"], "date": s["date"], "category": s.get("category", ""), "headline": s["headline"],
                "narration": s["narration"]} for s in stories]
    log(f"一週回顧：本週播過 {len(stories)} 則、新聞清單 {len(news)} 則，請 claude 挑 {count} 個主題")
    picks = run_claude(PICK_PROMPT.format(start=days[0], end=day, count=count,
                                          stories=json.dumps(listing, ensure_ascii=False)), PICK_SCHEMA)["picks"]
    topics = week_topics(picks, stories, news, region()["slots"])
    for n, topic in enumerate(topics, 1):
        log(f"主題 {n}：{topic['aired'][0]['headline']}（關鍵詞 {'、'.join(topic.pop('keywords'))}；後續報導 {len(topic['later'])} 篇）")
    lo, hi = cfg["words"]
    prompt = WEEK_PROMPT.format(rules=rules, count=len(topics), start=days[0], end=day, lo=lo, hi=hi,
                                max=cfg["max_body_words"], date=day, weekday=date.fromisoformat(day).strftime("%A"),
                                topics=json.dumps(topics, ensure_ascii=False))
    schema = script_schema(len(topics), updated=True)

    def generate(note: str = "", use_radar: bool = True) -> dict:
        data = run_claude(prompt + note, schema)
        google = {n["url"] for n in news if n.get("ai") == "google"}
        for story in data["stories"]:
            # 回顧引用的來源如果是只交給 Gemini 的那幾家（當時那一則是 Gemini 寫的），照樣標示
            if story["source_urls"] and all(u in google for u in story["source_urls"]):
                story["via"] = "google"
            else:
                story["source_urls"] = [u for u in story["source_urls"] if u not in google]
        return data

    return generate, news


LIMITED_WEEK = {"Politics": 2, "Business": 2}


def main() -> int:
    key = run_date(sys.argv)
    day, edition = split_key(key)
    cfg = editions()[edition]
    out_dir = work_dir(key, create=True)
    rules = (REGION_DIR / "rules.md").read_text(encoding="utf-8").strip()
    week = edition == "week"
    generate, news = write_week(day, cfg, rules) if week else write_daily(key, day, edition, cfg, rules)
    max_words, min_stories = cfg["max_body_words"], cfg["min_stories"]
    state = {"radar": True}

    def build(note: str) -> dict:
        try:
            data = generate(note, state["radar"])
        except GeminiFailed as exc:
            log(f"{exc}；改成只用 Claude 能讀的來源重寫")
            state["radar"] = False
            data = generate(note, False)
        script = attach_sources(data, news, min_stories, cfg["max_sources"])
        script["date"], script["edition"] = day, edition
        return script

    def produce(note: str = "") -> dict:
        script = build(note)
        if not week and category_excess(script["stories"]):
            log("類別重覆或政治、財經超過一則，請模型重選")
            script = build(note + "\n\nNote: your previous version broke the category rule. Every story must be in a "
                                  "different category, with at most one Politics and one Business story.")
        if not week:
            extra = category_excess(script["stories"])
            if extra:
                drop_stories(script, extra, "類別重覆或超過上限")
            extra = repeat_excess(script["stories"], cfg.get("max_repeats", 99))
            if extra:
                drop_stories(script, extra, f"和上一集重覆的主題超過 {cfg['max_repeats']} 則")
        if len(script["stories"]) < min_stories:
            raise RuntimeError(f"拿掉重覆與超額的新聞之後只剩 {len(script['stories'])} 則，不足以成片")
        return script

    script = produce()
    for _ in range(MAX_REWRITES):
        if body_words(script) <= max_words:
            break
        log(f"旁白 {body_words(script)} 個字，超過上限 {max_words}，請模型重寫短一點")
        # 模型不擅長數字數：把上一版每則的字數和這次每則的上限直接告訴它
        lens = [words(s["narration"]) for s in script["stories"]]
        # 除數用這次要寫的則數（上一版可能有幾則被剔除）；hook 被清空時也預留它的字數
        each = (cfg["rewrite_words"] - max(words(script.get("hook", "")), 12)) // max(cfg["stories"], len(lens))
        script = produce(f"\n\nNote: your previous version had {body_words(script)} words in hook plus narration, over the limit. "
                         f"Its story narrations had {', '.join(map(str, lens))} words. This time keep hook plus narration within "
                         f"{cfg['rewrite_words']} words: write all {cfg['stories']} stories, at most {each} words per story.")
    while body_words(script) > max_words and len(script["stories"]) > min_stories:
        drop_stories(script, [len(script["stories"]) - 1], f"重寫後仍有 {body_words(script)} 個字")

    channel = region()["channel"]["name"]
    heads = [s["headline"] for s in script["stories"]]
    hook = script.get("hook", "").strip()
    if not hook:  # 第一則被拿掉時 hook 也清掉了：用新的第一則的大標當開場，開場才不會是空的
        hook = heads[0]
    script = {"intro": intro_text(hook, cfg.get("intro_tail", "")), **script, "hook": hook, "lang": region()["lang"],
              "outro": cfg["outro"], "hashtags": [], "tags": []}
    script["video_title"] = video_title(day, script["video_title"], channel, cfg["title_tag"], heads)
    path = out_dir / "script.json"
    path.write_text(json.dumps(script, ensure_ascii=False, indent=1), encoding="utf-8")
    via = sum(1 for s in script["stories"] if any(src.get("via") for src in s["sources"]))
    log(f"稿子完成（{cfg['label']}）：{len(script['stories'])} 則（其中 Gemini 寫的 {via} 則）、旁白 {body_words(script)} 個字"
        f"、類別 {'／'.join(s['category'] for s in script['stories'])} → {path}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        log(f"write_script_en 失敗：{exc}")
        sys.exit(1)
