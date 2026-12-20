"""抓新聞（RSS／Atom 版）：讀地區設定的來源清單，輸出 work/<地區>/<代號>/news.json。美國版用。

  POPNEWS_REGION=us python pipeline/fetch_rss.py [代號]

來源：config/regions/<地區>/sources.json。每個 feed 有 outlet、url、limit（最多取幾則）、
ai（claude＝可以交給 Claude；google＝該媒體封鎖 Claude、允許 Google AI，只交給 Gemini）、section（題材分組，
各組限量，輸入才不會偏向政治或財經）。這支程式只抓標題、摘要、連結、時間，不經過任何 AI。
晚報（editions.json 有 news_since）只收當天那個時間之後的新聞。
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timedelta

from common import REGION_DIR, TZ, editions, log, run_date, split_key, work_dir
from fetch_news import UA, clean, fetch as py_fetch, parse_time

ATOM = "{http://www.w3.org/2005/Atom}"
DC = "{http://purl.org/dc/elements/1.1/}"
FEED_DELAY_SEC = 0.4
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def fetch(url: str) -> bytes:
    """Python 的憑證庫缺部分網站的中繼憑證（Gizmodo、KFF、Popular Science 驗證失敗），失敗時改用 curl（走系統憑證庫，照樣驗證）。"""
    try:
        return py_fetch(url)
    except Exception:
        proc = subprocess.run(["curl", "-sfL", "-m", "30", "-A", UA, url], capture_output=True, creationflags=NO_WINDOW)
        if proc.returncode:
            raise RuntimeError(f"curl 失敗（exit {proc.returncode}）")
        return proc.stdout


def parse_feed(outlet: str, data: bytes) -> list[dict]:
    """RSS 的 item 與 Atom 的 entry。英文摘要比中文長，上限放寬到 500 字元。"""
    root, out = ET.fromstring(data), []
    for it in root.iter("item"):
        out.append({"outlet": outlet, "title": clean(it.findtext("title"), 200), "url": (it.findtext("link") or "").strip(),
                    "summary": clean(it.findtext("description"), 500),
                    "published": parse_time(it.findtext("pubDate") or it.findtext(DC + "date"))})
    for it in root.iter(ATOM + "entry"):
        link = next((x.get("href") for x in it.findall(ATOM + "link") if x.get("rel") in (None, "alternate")), "")
        when = (it.findtext(ATOM + "published") or it.findtext(ATOM + "updated") or "").replace("Z", "+00:00")
        out.append({"outlet": outlet, "title": clean(it.findtext(ATOM + "title"), 200), "url": (link or "").strip(),
                    "summary": clean(it.findtext(ATOM + "summary") or it.findtext(ATOM + "content"), 500),
                    "published": parse_time(when)})
    return out


def main() -> int:
    key = run_date(sys.argv)
    day, edition = split_key(key)
    cfg = json.loads((REGION_DIR / "sources.json").read_text(encoding="utf-8"))
    now = datetime.now(TZ)
    cutoff = now - timedelta(hours=cfg.get("max_age_hours", 24))
    since = editions()[edition].get("news_since")
    if since:
        cutoff = max(cutoff, datetime.fromisoformat(f"{day}T{since}:00").replace(tzinfo=TZ))
    news, seen, ok = [], set(), 0
    for feed in cfg["feeds"]:
        try:
            parsed = parse_feed(feed["outlet"], fetch(feed["url"]))
            ok += 1
        except Exception as exc:  # 單一來源失敗不擋整體
            log(f"來源讀取失敗 {feed['outlet']}（{feed['section']}）：{exc!r}"[:200])
            continue
        items = [i for i in parsed if i["published"] and cutoff <= i["published"] <= now + timedelta(minutes=10)
                 and i["url"].startswith("http") and i["title"] and i["url"] not in seen]
        items.sort(key=lambda i: i["published"], reverse=True)
        for item in items[:feed["limit"]]:
            seen.add(item["url"])
            news.append({**item, "published": item["published"].astimezone(TZ).isoformat(),
                         "ai": feed["ai"], "section": feed["section"]})
        time.sleep(FEED_DELAY_SEC)
    if not news:
        log("沒有取得任何新聞，停止")
        return 1
    path = work_dir(key, create=True) / "news.json"
    path.write_text(json.dumps(news, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"取得 {len(news)} 則新聞（{ok}/{len(cfg['feeds'])} 個 feed 成功；只交給 Gemini 的 {sum(n['ai'] == 'google' for n in news)} 則）→ {path}")
    log("各題材則數：" + "、".join(f"{k} {v}" for k, v in Counter(n["section"] for n in news).items())
        + "｜媒體 " + str(len({n["outlet"] for n in news})) + " 家")
    return 0


if __name__ == "__main__":
    sys.exit(main())
