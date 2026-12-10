"""已播紀錄：讀前幾集的稿子與每天抓的新聞清單。

- 晚報要避開當天早報講過的主題 → morning_stories()
- 一週回顧要從本週（週一到週日）各集挑新聞、找後續報導 → week_stories()、week_news()
"""
from __future__ import annotations

import json
from datetime import date, timedelta

from common import make_key, work_dir


def _load(key: str, name: str):
    file = work_dir(key) / name
    return json.loads(file.read_text(encoding="utf-8")) if file.exists() else None


def morning_stories(day: str) -> list[dict]:
    """當天早報的各則新聞（沒有早報就回傳空清單）。"""
    script = _load(make_key(day, "am"), "script.json")
    return script["stories"] if script else []


def week_days(day: str) -> list[str]:
    """day 所在那一週的週一到 day 當天。"""
    end = date.fromisoformat(day)
    start = end - timedelta(days=end.weekday())
    return [(start + timedelta(days=i)).isoformat() for i in range((end - start).days + 1)]


def week_stories(day: str) -> list[dict]:
    """本週早報、晚報播過的每一則：加上編號（id）、日期、節目。"""
    out = []
    for d in week_days(day):
        for edition in ("am", "pm"):
            script = _load(make_key(d, edition), "script.json")
            for story in (script or {}).get("stories", []):
                out.append({"id": len(out) + 1, "date": d, "edition": edition, **story})
    return out


def week_news(day: str) -> list[dict]:
    """本週每天抓到的新聞清單（早報＋晚報），依網址去重；沒有發布時間的用抓取當天的日期。"""
    seen, out = set(), []
    for d in week_days(day):
        for edition in ("am", "pm"):
            for item in _load(make_key(d, edition), "news.json") or []:
                if item["url"] in seen:
                    continue
                seen.add(item["url"])
                out.append({**item, "published": item.get("published") or f"{d}T00:00:00+08:00"})
    return out
