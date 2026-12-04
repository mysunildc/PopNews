"""抓取台灣新聞 RSS，輸出 work/<日期>/news.json。

來源：中央社（多個分類）、公視（Atom）、ETtoday、中央廣播電臺、科技新報、經濟日報、遠見雜誌、風傳媒。
每個 RSS 只取最新的幾則（FEEDS 第三欄），避免單一媒體佔掉大半清單。只用標準函式庫。
"""
from __future__ import annotations

import html
import json
import re
import ssl
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

from common import TZ, log, run_date, work_dir

CNA_CATEGORIES = ["politics", "finance", "social", "local", "lifehealth", "technology", "sport", "culture"]
# （媒體、RSS 網址、最多取幾則）。2026-12-04 實測：聯合新聞網的 RSS 內容是空的，
# 中時、TVBS、三立沒有提供 RSS；Yahoo 新聞的 RSS 沒標原始媒體，無法正確列來源，所以都沒收。
# 自由時報、Newtalk 依使用者要求移除（2026-12-04）
FEEDS = (
    [("中央社", f"https://feeds.feedburner.com/rsscna/{c}", 8) for c in CNA_CATEGORIES]
    + [("公視新聞網", "https://news.pts.org.tw/xml/newsfeed.xml", 25),
       ("ETtoday新聞雲", "https://feeds.feedburner.com/ettoday/realtime", 40),
       ("中央廣播電臺", "https://www.rti.org.tw/rss", 40),
       ("科技新報", "https://technews.tw/feed/", 15),
       ("經濟日報", "https://money.udn.com/rssfeed/news/1001/5591?ch=money", 20),
       ("遠見雜誌", "https://www.gvm.com.tw/rss", 20),
       ("風傳媒", "https://www.storm.mg/api/getRss/channel_id/2", 25)]
)
# 風傳媒 RSS 的連結是相對路徑（/11187728?utm_source=rss），文章實際在 /article/<編號>（2026-12-04 實測）
RELATIVE_LINK_BASE = {"風傳媒": "https://www.storm.mg/article"}
ATOM = "{http://www.w3.org/2005/Atom}"
UA = "Mozilla/5.0 (PopNews RSS reader)"
MAX_AGE = timedelta(hours=24)


def clean(text: str | None, limit: int = 200) -> str:
    text = html.unescape(re.sub(r"<[^>]+>", " ", text or ""))
    return re.sub(r"\s+", " ", text).strip()[:limit]


def parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        try:
            dt = datetime.fromisoformat(value)
        except ValueError:
            return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


# Python 3.13 起預設開啟 VERIFY_X509_STRICT，公視憑證缺 Subject Key Identifier 會被拒。
# 仍完整驗證憑證鏈與主機名稱，只關掉這項嚴格格式檢查（與 curl／瀏覽器行為一致）。
SSL_CTX = ssl.create_default_context()
SSL_CTX.verify_flags &= ~ssl.VERIFY_X509_STRICT


def fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30, context=SSL_CTX) as resp:
        return resp.read()


def parse_feed(outlet: str, data: bytes) -> list[dict]:
    root = ET.fromstring(data)
    items = []
    for it in root.iter("item"):  # RSS 2.0
        items.append({
            "outlet": outlet,
            "title": clean(it.findtext("title"), 120),
            "url": (it.findtext("link") or "").strip(),
            "summary": clean(it.findtext("description")),
            "published": parse_time(it.findtext("pubDate")),
        })
    for it in root.iter(f"{ATOM}entry"):  # Atom
        link = it.find(f"{ATOM}link")
        items.append({
            "outlet": outlet,
            "title": clean(it.findtext(f"{ATOM}title"), 120),
            "url": link.get("href", "") if link is not None else "",
            "summary": clean(it.findtext(f"{ATOM}summary") or it.findtext(f"{ATOM}content")),
            "published": parse_time(it.findtext(f"{ATOM}updated") or it.findtext(f"{ATOM}published")),
        })
    return items


def main() -> int:
    now = datetime.now(TZ)
    out_dir = work_dir(run_date(sys.argv), create=True)
    seen, news, ok_feeds = set(), [], 0
    for outlet, url, limit in FEEDS:
        try:
            items = parse_feed(outlet, fetch(url))
            ok_feeds += 1
        except Exception as exc:  # 單一來源失敗不擋整體
            log(f"RSS 讀取失敗 {url}: {exc}")
            continue
        items.sort(key=lambda x: x["published"] or now, reverse=True)
        taken = 0
        for it in items:
            if taken >= limit:
                break
            if it["url"].startswith("/"):
                base = RELATIVE_LINK_BASE.get(outlet)
                it["url"] = base + it["url"].split("?")[0] if base else ""
            if not it["url"] or not it["title"] or it["url"] in seen:
                continue
            if it["published"] and now - it["published"] > MAX_AGE:
                continue
            seen.add(it["url"])
            taken += 1
            it["published"] = it["published"].astimezone(TZ).isoformat() if it["published"] else None
            news.append(it)
    if ok_feeds == 0 or not news:
        log("沒有取得任何新聞，停止")
        return 1
    news.sort(key=lambda x: x["published"] or "", reverse=True)
    path = out_dir / "news.json"
    path.write_text(json.dumps(news, ensure_ascii=False, indent=1), encoding="utf-8")
    counts: dict[str, int] = {}
    for it in news:
        counts[it["outlet"]] = counts.get(it["outlet"], 0) + 1
    log(f"取得 {len(news)} 則新聞（{ok_feeds}/{len(FEEDS)} 個來源成功）→ {path}")
    log("各媒體則數：" + "、".join(f"{k} {v}" for k, v in counts.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
