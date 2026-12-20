"""英文寫稿的檢查函式（pipeline/write_script_en.py），不呼叫任何模型。"""
import os
import sys
from pathlib import Path

os.environ["POPNEWS_REGION"] = "us"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import write_script_en as w  # noqa: E402

NEWS = [
    {"outlet": "CBS News", "title": "T1", "url": "https://c/1", "summary": "S", "ai": "claude"},
    {"outlet": "CBS News", "title": "T2", "url": "https://c/2", "summary": "S", "ai": "claude"},
    {"outlet": "PBS News", "title": "T3", "url": "https://p/3", "summary": "S", "ai": "claude"},
    {"outlet": "Washington Post", "title": "T4", "url": "https://w/4", "summary": "S", "ai": "google"},
]


def story(cat, urls, via=None, narration="Two short sentences here. And one more.", **extra):
    return {"headline": f"H {cat}", "category": cat, "narration": narration, "key_points": [], "source_urls": urls,
            **({"via": via} if via else {}), **extra}


def test_attach_sources_separates_claude_and_gemini_sources():
    script = {"hook": "Hook.", "stories": [
        story("Justice", ["https://c/1", "https://c/2", "https://p/3", "https://w/4"]),   # Claude 寫的不能引用它讀不到的那家
        story("Health", ["https://w/4", "https://c/1"], via="google"),                    # Gemini 寫的只能引用它那幾家
        story("Sports", ["https://made-up/x"]),                                           # 編造的網址：整則丟掉
    ]}
    out = w.attach_sources(script, NEWS, min_stories=2, max_sources=4)
    assert [[s["outlet"] for s in st["sources"]] for st in out["stories"]] == [["CBS News", "PBS News"], ["Washington Post"]]
    assert out["stories"][1]["sources"][0]["via"] == "google" and "via" not in out["stories"][0]["sources"][0]
    assert "via" not in out["stories"][1] and "source_urls" not in out["stories"][0]


def test_dropping_first_story_clears_hook():
    script = {"hook": "Hook.", "stories": [story("Justice", ["https://bad"]), story("Health", ["https://c/1"]), story("Sports", ["https://p/3"])]}
    assert w.attach_sources(script, NEWS, 2, 4)["hook"] == ""


def test_category_excess():
    cats = ["Politics", "Business", "Politics", "Sports", "Sports", "Business"]
    assert w.category_excess([{"category": c} for c in cats]) == [2, 4, 5]
    assert w.category_excess([{"category": c} for c in ["Justice", "Politics", "Business", "Sports"]]) == []


def test_repeat_excess_ignores_followups():
    stories = [{"repeat_of": 1, "followup": False}, {"repeat_of": 2, "followup": True}, {"repeat_of": 3, "followup": False}, {"repeat_of": 0}]
    assert w.repeat_excess(stories, 1) == [2]


def test_video_title_fits_100_chars_and_strips_model_tail():
    heads = ["Mangione Sentenced", "Ford Mustang Recall", "BYU Ousts Indiana"]
    assert w.video_title("2026-12-19", "Mangione Sentenced, Ford Recall | US One Minute 12/19", "US One Minute", "Evening", heads) \
        == "Mangione Sentenced, Ford Recall | US One Minute 12/19 Evening"
    long = w.video_title("2026-12-19", "x" * 120, "US One Minute", "Week in Review", heads)
    assert len(long) <= 100 and long.startswith("Mangione Sentenced, Ford Mustang Recall, BYU Ousts Indiana |")


def test_words_and_intro():
    assert w.words("Luigi Mangione will spend 35 years in prison.") == 8
    assert w.intro_text("A hook without a period", "Here's your week in review.") == "A hook without a period. Here's your week in review."
    assert w.intro_text("Done!") == "Done!"


def test_week_topics_hide_gemini_only_content_from_claude():
    stories = [{"id": 1, "date": "2026-12-21", "edition": "am", "headline": "H", "narration": "N",
                "sources": [{"outlet": "Washington Post", "url": "https://w/4"}, {"outlet": "CBS News", "url": "https://c/1"}]}]
    news = [dict(n, published="2026-12-22T09:00:00-05:00") for n in NEWS] + [
        {"outlet": "PBS News", "title": "Mangione appeal filed", "url": "https://p/9", "summary": "", "ai": "claude", "published": "2026-12-22T10:00:00-05:00"},
        {"outlet": "Newsweek", "title": "Mangione reaction", "url": "https://n/9", "summary": "", "ai": "google", "published": "2026-12-22T10:00:00-05:00"},
        {"outlet": "PBS News", "title": "Mangione earlier", "url": "https://p/8", "summary": "", "ai": "claude", "published": "2026-12-20T10:00:00-05:00"}]
    slots = {"am": {"time": "07:00"}, "pm": {"time": "19:00"}}
    (topic,) = w.week_topics([{"ids": [1], "keywords": ["Mangione"]}], stories, news, slots)
    assert topic["sources"] == [{"outlet": "Washington Post", "url": "https://w/4"},
                                {"outlet": "CBS News", "url": "https://c/1", "title": "T1", "summary": "S"}]
    assert [n["url"] for n in topic["later"]] == ["https://p/9"]  # 只有播出後、Claude 能讀的那一篇


def test_gemini_error_becomes_gemini_failed(monkeypatch):
    import pytest

    def boom(prompt, schema):
        raise RuntimeError("Gemini 失敗：gemini-flash-latest HTTP 429")
    monkeypatch.setattr(w.gemini, "ask", boom)
    with pytest.raises(w.GeminiFailed):
        w.gemini_story({}, {"topic": "T"}, [NEWS[3]], "Writing:\nrules", "2026-12-21", [16, 21])
