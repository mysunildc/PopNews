"""抓取台灣新聞，輸出 work/<日期>/news.json。除了簡體轉繁體用 opencc-python-reimplemented，其餘只用標準函式庫。

來源有兩種（見 FEEDS）：
- RSS／Atom：直接有標題、摘要、連結。
- 新聞 sitemap（TVBS、東森沒有 RSS；風傳媒的 RSS 每天半夜清空）：sitemap 只有標題、連結、時間，摘要另外到文章頁讀 og:description。
- 列表頁（台視沒有 RSS，sitemap 也停更）：從即時新聞列表頁取文章連結，標題、摘要、時間都到文章頁讀。

每個來源限制則數，避免單一媒體佔掉大半清單。加新來源前先看對方的 robots.txt：
明文禁止 AI 使用或點名封鎖 Claude 的不收（2026-12-04 查證：聯合新聞網、中時、華視、報導者、Google 新聞）。
例外：經濟日報同屬聯合報系、robots.txt 同樣禁止 AI 使用，使用者知情後仍指定加回（2026-12-04）。
"""
from __future__ import annotations

import html
import json
import re
import ssl
import sys
import time
import urllib.request
from urllib.parse import urljoin
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

from common import TZ, editions, log, run_date, split_key, work_dir

CNA_CATEGORIES = ["politics", "finance", "social", "local", "lifehealth", "technology", "sport", "culture"]
# （媒體、網址、最多取幾則）。沒收的原因（2026-12-04 實測）：
# - 三立沒有 RSS；Yahoo 新聞的 RSS 沒標原始媒體，無法正確列來源
# - 中視網站只有節目影片頁；年代沒有新聞網站；飛碟電台的「最新消息」是電台公告
# - 自由時報、Newtalk 依使用者要求移除
# - 風傳媒 2026-12-12 改用 sitemap：RSS 每天半夜清空，早報只抓得到幾則；robots.txt 也已禁止 RSS 所在的 /api/
FEEDS = (
    [("中央社", f"https://feeds.feedburner.com/rsscna/{c}", 6) for c in CNA_CATEGORIES]
    + [("公視新聞網", "https://news.pts.org.tw/xml/newsfeed.xml", 25),
       ("ETtoday新聞雲", "https://feeds.feedburner.com/ettoday/realtime", 30),
       ("中央廣播電臺", "https://www.rti.org.tw/rss", 30),
       ("科技新報", "https://technews.tw/feed/", 15),
       ("經濟日報", "https://money.udn.com/rssfeed/news/1001/5591?ch=money", 20),
       ("遠見雜誌", "https://www.gvm.com.tw/rss", 15),
       ("中天新聞網", "https://ctinews.com/rss/google-news.xml", 30),
       ("壹電視", "https://www.nexttv.com.tw/nRSS.xml", 30),
       ("中廣新聞網", "https://bccnews.com.tw/feed/", 10),
       ("鉅亨網", "https://news.cnyes.com/rss/v1/news/category/headline", 20)]
)
# 新聞 sitemap：則數多（TVBS 兩天 800 則），在 24 小時內平均取樣，不是只拿最新的
SITEMAPS = [
    ("TVBS新聞網", "https://news.tvbs.com.tw/sitemap/news-sitemap", 25),
    ("東森新聞", "https://news.ebc.net.tw/sitemap/realtime.xml", 25),
    # 2026-12-10 使用者從候選名單挑的兩家（robots.txt 當天查證：NOWnews 沒有 AI 限制；聯合早報明列允許 ClaudeBot，Crawl-delay 10）
    ("NOWnews", "https://www.nownews.com/newsSitemap-daily.xml", 25),
    ("聯合早報", "https://www.zaobao.com.sg/googlenews.xml", 10),
    # 兩天約五百則；/lifestyle/ 是生肖、旅遊、名人排行這類，不收（SKIP_PATHS）
    ("風傳媒", "https://www.storm.mg/sitemaps/1/article-news-1.xml", 25),
]
# 國外媒體只收和台灣有關的（聯合早報一天四百多則，多數是新加坡、中國、國際新聞）
TITLE_MUST_MATCH = {"聯合早報": re.compile("台湾|台灣|臺灣|台北|两岸|台海|台积电|台股|赖清德|国民党|民进党|民众党|立法院|新台币")}
# 對方 robots.txt 指定的抓取間隔（秒）；沒列的用 ARTICLE_DELAY_SEC
OUTLET_DELAY_SEC = {"聯合早報": 10}
# 原文是簡體的來源：標題與摘要轉成繁體再存（片尾來源卡、說明欄會顯示標題）。只換字、不換用詞，標題仍是原文的說法
SIMPLIFIED_OUTLETS = {"聯合早報"}
_s2tw = None


def to_traditional(text: str) -> str:
    global _s2tw
    if _s2tw is None:
        try:
            from opencc import OpenCC
            _s2tw = OpenCC("s2tw").convert
        except ImportError:
            log("沒有安裝 opencc-python-reimplemented，簡體標題照原文保留（pip install opencc-python-reimplemented）")
            _s2tw = lambda t: t
    # OpenCC 的台灣標準用「臺」，台灣媒體標題慣用「台」；彎引號換成台灣用的引號
    return _s2tw(text).replace("臺", "台").translate(str.maketrans("“”‘’", "「」『』"))
SKIP_PATHS = ("/entertainment", "/cars/", "/car/", "/travel/", "/lifestyle/")  # sitemap 裡不要的分類
SM = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
SMNEWS = "{http://www.google.com/schemas/sitemap-news/0.9}"
# 列表頁：（媒體、列表頁網址們、文章連結的 regex、最多取幾則）。台視文章編號是民國日期＋流水號＋一碼英數
LISTINGS = [
    ("台視新聞網", [f"https://news.ttv.com.tw/realtime{page}" for page in ("", "/2", "/3")],
     r"/news/\d{12,}[0-9A-Za-z]?", 25),
]
TITLE_SUFFIX = re.compile(r"\s*[-｜|]\s*台視新聞網\s*$")
ARTICLE_DELAY_SEC = 0.5  # 讀文章頁摘要時每則間隔，不要連續猛打對方網站
ATOM = "{http://www.w3.org/2005/Atom}"
UA = "Mozilla/5.0 (PopNews RSS reader)"
MAX_AGE = timedelta(hours=24)


def clean(text: str | None, limit: int = 150) -> str:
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
    for it in root.iter(f"{SM}url"):  # 新聞 sitemap（沒有摘要）
        news = it.find(f"{SMNEWS}news")
        if news is None:
            continue
        items.append({
            "outlet": outlet,
            "title": clean(news.findtext(f"{SMNEWS}title"), 120),
            "url": (it.findtext(f"{SM}loc") or "").strip(),
            "summary": "",
            "published": parse_time(news.findtext(f"{SMNEWS}publication_date")),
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


def meta(page: str, prop: str) -> str:
    """讀 <meta property="..." content="...">；單雙引號、大小寫都接受（台視用單引號和大寫 Property），
    content 寫在 property 前面也接受（風傳媒）。"""
    for tag in re.findall(r"<meta\b[^>]*>", page, re.I):
        if re.search(rf"property=['\"]{re.escape(prop)}['\"]", tag, re.I):
            found = re.search(r"content=(['\"])(.*?)\1", tag, re.I | re.S)
            return found.group(2) if found else ""
    return ""


def article_page(url: str, delay: float = ARTICLE_DELAY_SEC) -> str:
    try:
        return fetch(url).decode("utf-8", errors="replace")
    except Exception as exc:
        log(f"文章頁讀取失敗 {url}: {exc}")
        return ""
    finally:
        time.sleep(delay)


def listing_items(outlet: str, pages: list[str], link_pattern: str, limit: int) -> list[dict]:
    """從列表頁取文章連結（編號大的較新），平均取樣後逐篇讀標題、摘要、時間。"""
    links: set[str] = set()
    for page_url in pages:
        html_text = fetch(page_url).decode("utf-8", errors="replace")
        links.update(urljoin(page_url, path) for path in re.findall(link_pattern, html_text))
    ordered = sorted(links, reverse=True)
    items = []
    for url in ordered[::max(1, len(ordered) // limit)][:limit]:
        page = article_page(url)
        items.append({
            "outlet": outlet,
            "title": TITLE_SUFFIX.sub("", clean(meta(page, "og:title"), 120)),
            "url": url,
            "summary": clean(meta(page, "og:description")),
            "published": parse_time(meta(page, "article:published_time")),
        })
    return items


def main() -> int:
    now = datetime.now(TZ)
    key = run_date(sys.argv)
    day, edition = split_key(key)
    out_dir = work_dir(key, create=True)
    cutoff = now - MAX_AGE
    since = editions()[edition].get("news_since")  # 晚報只要當天早報之後的新聞
    if since:
        cutoff = max(cutoff, datetime.fromisoformat(f"{day}T{since}:00+08:00"))
    seen, news, ok_feeds = set(), [], 0
    sources = [(*f, False) for f in FEEDS] + [(*f, True) for f in SITEMAPS]
    for outlet, url, limit, is_sitemap in sources:
        try:
            items = parse_feed(outlet, fetch(url))
            ok_feeds += 1
        except Exception as exc:  # 單一來源失敗不擋整體
            log(f"來源讀取失敗 {url}: {exc}")
            continue
        items.sort(key=lambda x: x["published"] or now, reverse=True)
        usable = []
        for it in items:
            if not it["url"].startswith("http") or not it["title"] or it["url"] in seen:
                continue
            if it["published"] and it["published"] < cutoff:
                continue
            if is_sitemap and any(part in it["url"] for part in SKIP_PATHS):
                continue
            if outlet in TITLE_MUST_MATCH and not TITLE_MUST_MATCH[outlet].search(it["title"]):
                continue
            seen.add(it["url"])
            usable.append(it)
        if is_sitemap:  # 平均取樣；摘要到文章頁讀
            usable = usable[::max(1, len(usable) // limit)]
        for it in usable[:limit]:
            if is_sitemap:
                page = article_page(it["url"], OUTLET_DELAY_SEC.get(outlet, ARTICLE_DELAY_SEC))
                it["summary"] = clean(meta(page, "og:description"))
            if outlet in SIMPLIFIED_OUTLETS:
                it["title"], it["summary"] = to_traditional(it["title"]), to_traditional(it["summary"])
            it["published"] = it["published"].astimezone(TZ).isoformat() if it["published"] else None
            news.append(it)
    for outlet, pages, link_pattern, limit in LISTINGS:
        try:
            items = listing_items(outlet, pages, link_pattern, limit)
            ok_feeds += 1
        except Exception as exc:
            log(f"來源讀取失敗 {pages[0]}: {exc}")
            continue
        for it in items:
            # 列表頁混有舊文章，沒有時間的不收
            if not it["title"] or it["url"] in seen or not it["published"] or it["published"] < cutoff:
                continue
            seen.add(it["url"])
            it["published"] = it["published"].astimezone(TZ).isoformat()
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
    log(f"取得 {len(news)} 則新聞（{ok_feeds}/{len(sources) + len(LISTINGS)} 個來源成功）→ {path}")
    log("各媒體則數：" + "、".join(f"{k} {v}" for k, v in counts.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
