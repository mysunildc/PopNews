"""排程分派（P13）：每 10 分鐘被 Windows 工作排程器叫起來，依各地區的當地時間決定現在要不要做哪一集。

  python pipeline/dispatch.py            # 該做就做一集（做完才結束），沒有就馬上結束
  python pipeline/dispatch.py --plan     # 只印出接下來兩天的安排，不執行

地區設定在 config/regions/<地區>/region.json：
- dispatch=true 的地區（美國版）由這裡啟動：每個時段要在當地整點公開，所以提早開工，做完先以私人上傳並設定
  YouTube 定時公開（run_daily.py --publish-at）。
- dispatch=false 的地區（台灣版）有自己的排程，這裡不啟動，只把它們的時段當成「忙碌時段」避開：
  整台電腦沒有獨立顯示卡，兩集同時做會互相拖慢，台灣版優先。

開工時間怎麼排：每一集要在「公開時間前 MARGIN」做完，需要 budget_min 分鐘；從公開時間最晚的往前排，
碰到另一集、或台灣版的時段會在這一集進行中（或開工前 SLOT_GUARD 內）開始，就再往前挪。
台灣版的時段如果早就開始了（例：台灣 07:00 早報、美國版排 07:20 開工），不往前挪：到時間等台灣版實際做完就
開工（使用者 2026-12-20：開工時間要貼近公開時間，新聞才新），所以開工後不再等下一輪，而是在這一輪裡等。電腦關機錯過的時段，開機後在 makeup_hours 內補做最近的那一集（直接公開）。region.json 的 start 是各節目開始做的當地日期。
同一集最多試 MAX_ATTEMPTS 次。整台電腦一次只跑一個分派（鎖檔）。
"""
from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT, log, region_tz  # noqa: E402

REGIONS = ROOT / "config" / "regions"
STATE = ROOT / "logs" / "dispatch.json"
LOCK = ROOT / "logs" / "dispatch.lock"
MARGIN = timedelta(minutes=10)      # 做完到公開之間至少留這麼久
BUSY_LEAD = timedelta(minutes=5)    # 別的地區的時段開始前這麼久就算忙碌
SLOT_GUARD = timedelta(minutes=10)  # 別的地區的時段在開工前這麼久之內才開始的，也算撞到（它可能還沒寫下執行中的標記）
TICK = timedelta(minutes=10)        # 工作排程器多久叫一次；下一集在這段時間內要開工，就留在這一輪裡等
POLL_SEC = 20                       # 等別的地區做完時，多久看一次
WAIT_MAX_SEC = 60 * 60              # 一輪最多等這麼久
WAITING = "等別的地區做完："         # pick() 回傳這個開頭的原因時，main() 留在這一輪裡等
LOOK_AHEAD = timedelta(hours=30)
MAX_ATTEMPTS = 2
STALE_LOCK = timedelta(hours=7)     # 要大於 WAIT_MAX_SEC 加上最長的 launch() 上限（一週回顧 300 分鐘）；排程器的時間上限也是 7 小時
PY = Path(sys.executable).with_name("python.exe")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def load_regions() -> dict[str, dict]:
    out = {}
    for file in sorted(REGIONS.glob("*/region.json")):
        cfg = json.loads(file.read_text(encoding="utf-8"))
        out[cfg["name"]] = cfg
    return out


def suffixes(name: str) -> dict[str, str]:
    file = ROOT / "config" / "editions.json" if name == "tw" else REGIONS / name / "editions.json"
    return {ed: cfg["suffix"] for ed, cfg in json.loads(file.read_text(encoding="utf-8")).items()}


def slot_times(cfg: dict, tz, start: datetime, end: datetime) -> list[tuple[str, datetime]]:
    """這個地區在 start～end 之間的每個時段：（節目、當地時間的公開時刻）。"""
    out = []
    day = start.astimezone(tz).date() - timedelta(days=1)
    last = end.astimezone(tz).date() + timedelta(days=1)
    while day <= last:
        for edition, slot in cfg["slots"].items():
            if "weekday" in slot and day.weekday() != slot["weekday"]:
                continue
            hour, minute = map(int, slot["time"].split(":"))
            when = datetime(day.year, day.month, day.day, hour, minute, tzinfo=tz)
            if start <= when <= end:
                out.append((edition, when))
        day += timedelta(days=1)
    return sorted(out, key=lambda x: x[1])


def plan(jobs: list[dict], busy: list[tuple[datetime, datetime]]) -> list[dict]:
    """替每一集排開工時間（start）與預計做完的時間（end）。jobs 每筆要有 publish_at 與 budget（分鐘）。

    和另一集重疊就往前挪。忙碌時段（別的地區）只有在「這一集進行中、或開工前 SLOT_GUARD 內」才開始的算撞到；
    早就開始的不算：到開工時間它多半已經做完，還沒做完就由 main() 等它。
    """
    taken = []
    out = []
    for job in sorted(jobs, key=lambda j: j["publish_at"], reverse=True):
        length = timedelta(minutes=job["budget"])
        end = job["publish_at"] - MARGIN
        while True:
            start = end - length
            clash = [w for w in taken if w[0] < end and w[1] > start]
            clash += [w for w in busy if start - SLOT_GUARD <= w[0] < end]
            if not clash:
                break
            end = min(w[0] for w in clash)
        taken.append((start, end))
        out.append({**job, "start": start, "end": end})
    return sorted(out, key=lambda j: j["start"])


def schedule(now: datetime, regions: dict[str, dict]) -> tuple[list[dict], list[dict], list[tuple[datetime, datetime]]]:
    """回傳（排好開工時間的未來各集、錯過但還能補做的各集、忙碌時段）。"""
    busy, upcoming, missed = [], [], []
    for name, cfg in regions.items():
        tz = region_tz(name)
        if not cfg.get("dispatch"):
            for edition, when in slot_times(cfg, tz, now - timedelta(hours=4), now + LOOK_AHEAD):
                busy.append((when - BUSY_LEAD, when + timedelta(minutes=cfg["budget_min"][edition])))
            continue
        suffix = suffixes(name)
        makeup = cfg.get("makeup_hours", {})
        longest = timedelta(hours=max(makeup.values(), default=0))
        first = cfg.get("start", {})  # 各節目從哪一天（當地日期）開始做；更早的時段不做也不補
        late: dict[str, dict] = {}
        for edition, when in slot_times(cfg, tz, now - longest, now + LOOK_AHEAD):
            if when.strftime("%Y-%m-%d") < first.get(edition, ""):
                continue
            job = {"region": name, "edition": edition, "key": when.strftime("%Y-%m-%d") + suffix[edition],
                   "publish_at": when, "budget": cfg["budget_min"][edition]}
            if when > now:
                upcoming.append(job)
            elif now - when <= timedelta(hours=makeup.get(edition, 0)):
                late[edition] = job  # 同一種節目只補最近的一集
        missed += late.values()
    return plan(upcoming, busy), sorted(missed, key=lambda j: j["publish_at"]), busy


def done(job: dict) -> bool:
    return (ROOT / "work" / job["region"] / job["key"] / "upload.json").exists()


def pid_alive(pid: int) -> bool:
    handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return False
    code = ctypes.c_ulong()
    ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
    ctypes.windll.kernel32.CloseHandle(handle)
    return code.value == 259  # STILL_ACTIVE


def running(name: str) -> str:
    """這個地區的 run_daily.py 正在跑的話，回傳它在做的那一集（run_daily 每一集寫一個 running-<地區>-<代號>.json）。"""
    found = ""
    for file in sorted((ROOT / "logs").glob(f"running-{name}-*.json")):
        try:
            info = json.loads(file.read_text(encoding="utf-8"))
            age = time.time() - file.stat().st_mtime
        except (OSError, ValueError):
            continue
        # 被強制結束或當機的 run_daily 不會刪自己的標記：程序不在了、或檔案放太久（PID 可能已被別的程序重用）就清掉
        if pid_alive(info.get("pid", 0)) and age < STALE_LOCK.total_seconds():
            found = found or info.get("key", "?")
        else:
            file.unlink(missing_ok=True)
    return found


def load_state() -> dict:
    """讀分派紀錄；檔案壞了（寫到一半斷電）就當成沒有紀錄，不要讓整個分派停擺。"""
    try:
        state = json.loads(STATE.read_text(encoding="utf-8"))
        return state if isinstance(state, dict) else {}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        log(f"[分派] 讀不到分派紀錄（{exc!r}），當成沒有紀錄重新開始")
        return {}


def save_state(state: dict) -> None:
    tmp = STATE.with_suffix(".tmp")  # 先寫暫存檔再換名字，寫到一半斷電也不會留下半截的檔
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(STATE)


def pick(now: datetime, regions: dict[str, dict], state: dict) -> tuple[dict | None, str]:
    """現在該做的那一集；沒有或暫時不能做時回傳（None、原因）。"""
    planned, missed, busy = schedule(now, regions)
    due = [j for j in missed + [p for p in planned if p["start"] <= now]
           if not done(j) and state.get(f"{j['region']}/{j['key']}", {}).get("attempts", 0) < MAX_ATTEMPTS]
    if not due:
        return None, ""
    job = next((j for j in due if "start" in j), due[0])  # 有該開工的就先顧準時的，錯過要補的等下一輪
    for name, cfg in regions.items():
        if not cfg.get("dispatch") and (key := running(name)):
            return None, f"{WAITING}{name} 正在做 {key}，{job['region']}/{job['key']} 先等"
    if "start" not in job:  # 補做的：要能在下一個忙碌時段、下一集開工之前做完，否則先等
        until = now + timedelta(minutes=job["budget"])
        # 只算還會開工的集數；已經試滿次數、不會再做的不必讓路
        taken = busy + [(p["start"], p["end"]) for p in planned
                        if not done(p) and state.get(f"{p['region']}/{p['key']}", {}).get("attempts", 0) < MAX_ATTEMPTS]
        if any(w[0] < until and w[1] > now for w in taken):
            return None, f"補做 {job['region']}/{job['key']} 會撞到其他時段，先等"
    return job, ""


def next_start(now: datetime, regions: dict[str, dict], state: dict) -> datetime | None:
    """還沒做、還會做的各集裡，最近一個還沒到的開工時間。"""
    planned, _, _ = schedule(now, regions)
    starts = [p["start"] for p in planned if p["start"] > now and not done(p)
              and state.get(f"{p['region']}/{p['key']}", {}).get("attempts", 0) < MAX_ATTEMPTS]
    return min(starts, default=None)


def launch(job: dict) -> int:
    cmd = [str(PY), str(ROOT / "pipeline" / "run_daily.py"), job["key"], "--region", job["region"],
           "--publish-at", job["publish_at"].isoformat()]
    env = {**os.environ, "POPNEWS_REGION": job["region"], "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    proc = subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            creationflags=NO_WINDOW)
    try:
        return proc.wait(timeout=max(job["budget"] * 3, 120) * 60)
    except subprocess.TimeoutExpired:
        # 只殺 run_daily 的話，它底下的配音、render 還會繼續跑，下一輪又啟動同一集就會兩套同時做：整棵程序樹一起結束
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, creationflags=NO_WINDOW)
        proc.wait(timeout=60)
        (ROOT / "logs" / f"running-{job['region']}-{job['key']}.json").unlink(missing_ok=True)  # 被強制結束的不會自己刪標記
        raise


def show_plan(now: datetime, regions: dict[str, dict]) -> None:
    planned, missed, busy = schedule(now, regions)
    local = timezone(timedelta(hours=8))
    fmt = lambda t: t.astimezone(local).strftime("%m/%d %H:%M")  # noqa: E731
    print(f"現在（台灣時間）{fmt(now)}")
    for job in missed:
        print(f"  錯過可補做 {job['region']}/{job['key']}：原訂 {fmt(job['publish_at'])} 公開{'（已完成）' if done(job) else ''}")
    for job in planned:
        tz = region_tz(job["region"])
        after = "；等別的地區做完才開工" if any(w[0] <= job["start"] < w[1] for w in busy) else ""
        print(f"  {job['region']}/{job['key']}：{fmt(job['start'])} 開工 → {fmt(job['end'])} 前做完 → {fmt(job['publish_at'])} 公開"
              f"（當地 {job['publish_at'].astimezone(tz).strftime('%a %H:%M')}{after}）{'（已完成）' if done(job) else ''}")
    for start, end in sorted(busy):
        if end > now:
            print(f"  忙碌時段 {fmt(start)}～{fmt(end)}")


def main() -> int:
    now = datetime.now(timezone.utc)
    regions = load_regions()
    if "--plan" in sys.argv:
        show_plan(now, regions)
        return 0
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    if LOCK.exists():
        try:
            info = json.loads(LOCK.read_text(encoding="utf-8"))
            fresh = time.time() - info.get("time", 0) < STALE_LOCK.total_seconds()
            if fresh and pid_alive(info.get("pid", 0)):
                return 0  # 上一次分派還在做
        except (OSError, ValueError):
            pass
    LOCK.write_text(json.dumps({"pid": os.getpid(), "time": time.time()}), encoding="utf-8")
    try:
        state = load_state()
        deadline = time.time() + WAIT_MAX_SEC
        while True:
            now = datetime.now(timezone.utc)
            job, why = pick(now, regions, state)
            if job:
                break
            if why and state.get("_waiting") != why:  # 同一個原因只記一次，不要每 10 分鐘洗 log
                log(f"[分派] {why}")
            if state.get("_waiting") != why:
                state["_waiting"] = why
                save_state(state)
            if time.time() > deadline:
                return 0
            if why.startswith(WAITING):  # 該開工了，但台灣版還在做：留在這一輪等它做完，一做完就開工
                time.sleep(POLL_SEC)
                continue
            soon = None if why else next_start(now, regions, state)
            if soon and soon - now <= TICK:  # 下一集馬上要開工：等到那個時間，不要因為排程器的時間差晚一輪
                time.sleep((soon - now).total_seconds() + 1)
                continue
            return 0
        name = f"{job['region']}/{job['key']}"
        entry = state.setdefault(name, {"attempts": 0})
        entry["attempts"] += 1
        entry["last"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        state["_waiting"] = ""
        state = dict(list(state.items())[-60:])  # 只留最近的紀錄
        save_state(state)
        LOCK.write_text(json.dumps({"pid": os.getpid(), "time": time.time()}), encoding="utf-8")  # 可能已經等了一陣子：重新計時
        log(f"[分派] 開始做 {name}（第 {entry['attempts']} 次），預定 {job['publish_at'].isoformat()} 公開")
        try:
            code = launch(job)
        except subprocess.TimeoutExpired:
            code = -1
            log(f"[分派] {name} 超過時間上限，已中止")
        log(f"[分派] {name} {'完成' if code == 0 else f'失敗（exit {code}），' + ('下一輪再試' if entry['attempts'] < MAX_ATTEMPTS else '不再重試')}")
        return 0 if code == 0 else 1
    finally:
        LOCK.unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        log(f"[分派] 失敗：{exc!r}")
        raise
