"""排程分派的排程邏輯（pipeline/dispatch.py）。執行：python -m pytest tests -q"""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import dispatch  # noqa: E402

TW = timezone(timedelta(hours=8))
NY = ZoneInfo("America/New_York")
SLOTS = {"am": {"time": "07:00"}, "pm": {"time": "19:00"}, "week": {"time": "21:00", "weekday": 6}}
REGIONS = {
    "tw": {"name": "tw", "dispatch": False, "slots": SLOTS, "budget_min": {"am": 40, "pm": 40, "week": 55}},
    "us": {"name": "us", "dispatch": True, "slots": SLOTS, "budget_min": {"am": 50, "pm": 50, "week": 100},
           "makeup_hours": {"am": 6, "pm": 6, "week": 20}},
}


def at(text):
    return datetime.fromisoformat(text).replace(tzinfo=TW)


def test_slot_times_follow_local_time_and_dst():
    winter = dispatch.slot_times(REGIONS["us"], NY, at("2026-12-21T00:00"), at("2026-12-22T00:00"))
    assert [(e, t.astimezone(TW).strftime("%d %H:%M")) for e, t in winter] == [("pm", "21 08:00"), ("week", "21 10:00"), ("am", "21 20:00")]
    summer = dispatch.slot_times(REGIONS["us"], NY, at("2026-07-06T00:00"), at("2026-07-07T00:00"))
    assert [(e, t.astimezone(TW).strftime("%d %H:%M")) for e, t in summer] == [("pm", "06 07:00"), ("week", "06 09:00"), ("am", "06 19:00")]


def test_week_slot_only_on_sunday():
    got = dispatch.slot_times(REGIONS["us"], NY, at("2026-12-22T00:00"), at("2026-12-29T00:00"))
    weeks = [t for e, t in got if e == "week"]
    assert len(weeks) == 1 and weeks[0].weekday() == 6 and weeks[0].hour == 21


def test_plan_finishes_before_publish_and_avoids_busy():
    pub = at("2026-12-21T20:00")
    busy = [(at("2026-12-21T18:55"), at("2026-12-21T19:40"))]  # 台灣晚報
    (job,) = dispatch.plan([{"publish_at": pub, "budget": 50}], busy)
    assert job["end"] == at("2026-12-21T18:55") and job["start"] == at("2026-12-21T18:05")
    (free,) = dispatch.plan([{"publish_at": pub, "budget": 50}], [])
    assert free["end"] == pub - dispatch.MARGIN and free["start"] == at("2026-12-21T19:00")


def test_plan_keeps_two_jobs_apart():
    jobs = [{"publish_at": at("2026-12-21T08:00"), "budget": 50, "id": "pm"},
            {"publish_at": at("2026-12-21T09:00"), "budget": 100, "id": "week"}]
    busy = [(at("2026-12-21T06:55"), at("2026-12-21T07:40"))]
    out = {j["id"]: j for j in dispatch.plan(jobs, busy)}
    windows = sorted((j["start"], j["end"]) for j in out.values())
    assert all(a[1] <= b[0] for a, b in zip(windows, windows[1:]))  # 兩集不重疊
    # 台灣版的時段不會在任何一集進行中（或開工前 10 分鐘內）才開始
    assert not any(j["start"] - dispatch.SLOT_GUARD <= b[0] < j["end"] for j in out.values() for b in busy)
    assert all(j["end"] <= j["publish_at"] - dispatch.MARGIN for j in out.values())


def test_schedule_skips_before_start_and_makes_up_latest(monkeypatch):
    monkeypatch.setattr(dispatch, "suffixes", lambda name: {"am": "", "pm": "-pm", "week": "-week"})
    now = at("2026-12-21T09:00")  # 美東 12/20 20:00：晚報（19:00）剛錯過 1 小時
    planned, missed, busy = dispatch.schedule(now, REGIONS)
    assert [j["key"] for j in missed] == ["2026-12-20-pm"]
    assert planned[0]["key"] == "2026-12-20-week" and planned[0]["publish_at"] == at("2026-12-21T10:00")
    regions = {**REGIONS, "us": {**REGIONS["us"], "start": {"am": "2026-12-21", "pm": "2026-12-21", "week": "2026-12-27"}}}
    planned, missed, _ = dispatch.schedule(now, regions)
    assert missed == [] and [j["key"] for j in planned] == ["2026-12-21", "2026-12-21-pm"]
    assert all(b[1] - b[0] >= timedelta(minutes=45) for b in busy)


def test_pick_waits_for_tw_and_respects_attempts(monkeypatch, tmp_path):
    monkeypatch.setattr(dispatch, "suffixes", lambda name: {"am": "", "pm": "-pm", "week": "-week"})
    monkeypatch.setattr(dispatch, "ROOT", tmp_path)
    monkeypatch.setattr(dispatch, "running", lambda name: "")
    regions = {**REGIONS, "us": {**REGIONS["us"], "start": {"week": "2026-12-27"}}}  # 不然會去補做前一晚錯過的回顧
    # 早報試滿 2 次後只剩前一晚錯過的回顧可補；但做 100 分鐘會撞到 18:55 開始的台灣晚報，所以先等
    job, why = dispatch.pick(at("2026-12-21T18:10"), REGIONS, {"us/2026-12-21": {"attempts": 2}})
    assert job is None and "2026-12-20-week" in why
    REGIONS_ = regions
    now = at("2026-12-21T18:10")  # 美國早報 20:00 公開，18:05 開工
    job, why = dispatch.pick(now, REGIONS_, {})
    assert job["key"] == "2026-12-21" and why == ""
    assert dispatch.pick(now, REGIONS_, {"us/2026-12-21": {"attempts": 2}})[0] is None
    monkeypatch.setattr(dispatch, "running", lambda name: "2026-12-21-pm" if name == "tw" else "")
    job, why = dispatch.pick(now, REGIONS_, {})
    assert job is None and "tw" in why
    monkeypatch.setattr(dispatch, "running", lambda name: "")
    (tmp_path / "work" / "us" / "2026-12-21").mkdir(parents=True)
    (tmp_path / "work" / "us" / "2026-12-21" / "upload.json").write_text("{}")
    assert dispatch.pick(now, REGIONS_, {}) == (None, "")
    assert dispatch.pick(at("2026-12-21T17:50"), REGIONS_, {}) == (None, "")  # 還沒到開工時間


def test_makeup_waits_until_it_fits(monkeypatch, tmp_path):
    monkeypatch.setattr(dispatch, "suffixes", lambda name: {"am": "", "pm": "-pm", "week": "-week"})
    monkeypatch.setattr(dispatch, "ROOT", tmp_path)
    monkeypatch.setattr(dispatch, "running", lambda name: "")
    regions = {**REGIONS, "us": {**REGIONS["us"], "start": {"week": "2026-12-27"}}}
    # 美國晚報原訂台灣 12/22 08:00 公開；09:00 才開機：到 20:00 的早報（18:05 開工）前都沒有別的事，可以補做
    job, why = dispatch.pick(at("2026-12-22T09:00"), regions, {})
    assert job["key"] == "2026-12-21-pm" and "start" not in job
    # 美國早報原訂 12/21 20:00 公開；20:30 才開機：做 50 分鐘會撞到 20:55 開始的台灣一週回顧，先等
    job, why = dispatch.pick(at("2026-12-20T20:30"), {**REGIONS, "us": {**REGIONS["us"], "start": {}}}, {})
    assert job is None and "先等" in why


def test_running_scans_per_episode_files_and_state_survives_corruption(monkeypatch, tmp_path):
    monkeypatch.setattr(dispatch, "ROOT", tmp_path)
    monkeypatch.setattr(dispatch, "STATE", tmp_path / "logs" / "dispatch.json")
    (tmp_path / "logs").mkdir()
    assert dispatch.running("tw") == ""
    (tmp_path / "logs" / "running-tw-2026-12-21.json").write_text('{"pid": 0, "key": "2026-12-21"}')       # 已結束的
    (tmp_path / "logs" / "running-tw-2026-12-21-pm.json").write_text('{"pid": %d, "key": "2026-12-21-pm"}' % __import__("os").getpid())
    (tmp_path / "logs" / "running-us-2026-12-21.json").write_text("壞掉的檔")
    assert dispatch.running("tw") == "2026-12-21-pm" and dispatch.running("us") == ""
    assert not (tmp_path / "logs" / "running-tw-2026-12-21.json").exists()  # 程序不在了的標記順手清掉
    assert (tmp_path / "logs" / "running-tw-2026-12-21-pm.json").exists()
    dispatch.STATE.write_text('{"us/2026-12-21": {"attem', encoding="utf-8")  # 寫到一半斷電
    assert dispatch.load_state() == {}
    dispatch.save_state({"a": {"attempts": 1}})
    assert dispatch.load_state() == {"a": {"attempts": 1}} and not dispatch.STATE.with_suffix(".tmp").exists()


def test_makeup_ignores_planned_job_that_was_given_up(monkeypatch, tmp_path):
    monkeypatch.setattr(dispatch, "suffixes", lambda name: {"am": "", "pm": "-pm", "week": "-week"})
    monkeypatch.setattr(dispatch, "ROOT", tmp_path)
    monkeypatch.setattr(dispatch, "running", lambda name: "")
    regions = {"us": {**REGIONS["us"], "start": {"week": "2026-12-27"}}}  # 沒有台灣版的忙碌時段，只看美國版自己
    now = at("2026-12-22T18:20")  # 早報（20:00 公開）19:00 開工；晚報原訂 08:00，補做期限 6 小時已過 → 換成 12 小時測
    regions["us"]["makeup_hours"] = {"am": 6, "pm": 12, "week": 20}
    job, why = dispatch.pick(now, regions, {})
    assert job is None and "2026-12-21-pm" in why            # 補做 50 分鐘會撞到 19:00 開工的早報
    job, why = dispatch.pick(now, regions, {"us/2026-12-22": {"attempts": 2}})
    assert job["key"] == "2026-12-21-pm"                      # 早報已放棄，不必讓路


def test_plan_may_start_inside_a_busy_window_that_began_earlier():
    """台灣 19:00 晚報（忙碌時段 18:55 起）、美國早報 20:00 公開、做 30 分鐘：排 19:20 開工（等台灣版做完），不往前挪。"""
    pub = at("2026-12-21T20:00")
    busy = [(at("2026-12-21T18:55"), at("2026-12-21T19:40"))]
    (job,) = dispatch.plan([{"publish_at": pub, "budget": 30}], busy)
    assert job["start"] == at("2026-12-21T19:20") and job["end"] == at("2026-12-21T19:50")
    # 忙碌時段在開工前 10 分鐘內才開始：還是往前挪到它之前
    (job,) = dispatch.plan([{"publish_at": pub, "budget": 30}], [(at("2026-12-21T19:15"), at("2026-12-21T19:45"))])
    assert job["end"] == at("2026-12-21T19:15")
    # 夏令時間：美國晚報 07:00（台灣）公開，和台灣早報同一刻；06:20～06:50 做完，不受影響
    (job,) = dispatch.plan([{"publish_at": at("2026-07-06T07:00"), "budget": 30}], [(at("2026-07-06T06:55"), at("2026-07-06T07:40"))])
    assert job["start"] == at("2026-07-06T06:20")


def test_next_start_and_waiting_for_tw(monkeypatch, tmp_path):
    monkeypatch.setattr(dispatch, "suffixes", lambda name: {"am": "", "pm": "-pm", "week": "-week"})
    monkeypatch.setattr(dispatch, "ROOT", tmp_path)
    regions = {**REGIONS, "us": {**REGIONS["us"], "budget_min": {"am": 30, "pm": 30, "week": 100}, "start": {"week": "2026-12-27"}}}
    assert dispatch.next_start(at("2026-12-22T07:12"), regions, {}) == at("2026-12-22T07:20")  # 美國晚報 08:00 公開
    assert dispatch.next_start(at("2026-12-22T07:12"), regions, {"us/2026-12-21-pm": {"attempts": 2}}) == at("2026-12-22T19:20")
    monkeypatch.setattr(dispatch, "running", lambda name: "2026-12-22" if name == "tw" else "")
    job, why = dispatch.pick(at("2026-12-22T07:21"), regions, {})
    assert job is None and why.startswith(dispatch.WAITING) and "tw" in why
    monkeypatch.setattr(dispatch, "running", lambda name: "")
    job, why = dispatch.pick(at("2026-12-22T07:24"), regions, {})
    assert job["key"] == "2026-12-21-pm" and "start" in job
