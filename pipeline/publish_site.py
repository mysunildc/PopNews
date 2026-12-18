"""網站發布（ARCHITECTURE.md 的 P11）：把已上傳的各集寫成 bugaudi.cc 專案裡的 JSON，commit＋push，Vercel 會自動部署。

  python pipeline/publish_site.py [代號]      # 每日流程在上傳後呼叫；代號只用來寫 log 與標記檔
  python pipeline/publish_site.py --dry-run   # 只寫 JSON、不 commit／push（測試用）

每次都會把「已公開上傳、網站上還沒有或內容不同」的各集全部補上，所以某次失敗（網路、git 衝突）下一集會自動補送。
網址：<base_url><代號>/，例 https://bugaudi.cc/popnews/tw/2026-12-18-pm/。網站那邊的頁面在 bugaudi.cc 的 src/pages/popnews/。
設定：config/site.json。
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from common import ROOT, editions, log, split_key, work_dir
from write_script import video_title, TITLE_TAG

CONFIG = json.loads((ROOT / "config" / "site.json").read_text(encoding="utf-8"))
REPO = Path(CONFIG["repo"]).expanduser()
DATA = REPO / CONFIG["data_dir"]


def page_url(key: str) -> str:
    return f"{CONFIG['base_url']}{key}/"


def episode(key: str) -> dict | None:
    """某一集的網站資料；還沒公開上傳的回傳 None。"""
    wd = work_dir(key)
    upload, script = wd / "upload.json", wd / "script.json"
    if not (upload.exists() and script.exists()):
        return None
    up = json.loads(upload.read_text(encoding="utf-8"))
    if up.get("privacy") != "public":
        return None
    sc = json.loads(script.read_text(encoding="utf-8"))
    day, edition = split_key(key)
    cfg = editions()[edition]
    # 舊集數的標題是「PopNews 晚報 2026/12/10｜…」，統一換成現在的格式（重點在前）
    title = video_title(day, TITLE_TAG.sub("", sc["video_title"]).strip(), cfg["title_tag"])
    uploaded = up["uploadedAt"]
    if len(uploaded) >= 5 and uploaded[-5] in "+-" and uploaded[-3] != ":":  # +0800 → +08:00（schema.org 要 ISO 8601）
        uploaded = f"{uploaded[:-2]}:{uploaded[-2:]}"
    return {
        "key": key, "date": day, "edition": edition, "editionLabel": cfg["label"], "title": title,
        "hook": sc.get("hook", ""), "description": sc.get("description", ""), "youtubeId": up["videoId"],
        "uploadedAt": uploaded,
        "stories": [{"headline": s["headline"], "category": s.get("category", ""), "narration": s["narration"],
                     "sources": [{"outlet": x["outlet"], "title": x["title"], "url": x["url"]} for x in s.get("sources", [])]}
                    for s in sc["stories"]],
    }


def all_keys() -> list[str]:
    keys = []
    for d in sorted((ROOT / "work").iterdir()):
        try:
            split_key(d.name)
        except ValueError:
            continue  # tts-run.log、voice-train 之類不是集數
        keys.append(d.name)
    return keys


def write_changed() -> list[Path]:
    """把內容有變的集數寫進網站專案，回傳寫了哪些檔。"""
    DATA.mkdir(parents=True, exist_ok=True)
    changed = []
    for key in all_keys():
        ep = episode(key)
        if ep is None:
            continue
        path = DATA / f"{key}.json"
        text = json.dumps(ep, ensure_ascii=False, indent=1) + "\n"
        if path.exists() and path.read_text(encoding="utf-8") == text:
            continue
        path.write_text(text, encoding="utf-8", newline="\n")
        changed.append(path)
    return changed


def git(*args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} 失敗：{(proc.stderr or proc.stdout).strip()[-500:]}")
    return proc.stdout


def commit(paths: list[Path]) -> None:
    """只提交 PopNews 寫的檔（網站專案裡其他未提交的改動不碰）。"""
    rel = [str(p.relative_to(REPO)).replace("\\", "/") for p in paths]
    git("add", "--", *rel)
    names = "、".join(Path(r).stem for r in rel[:3]) + ("…" if len(rel) > 3 else "")
    git("commit", "-m", f"PopNews 網站：新增／更新 {len(rel)} 集（{names}）", "--", *rel)


def push_if_ahead() -> bool:
    """本機有還沒推上去的 commit 就推（含上次 commit 成功、push 失敗留下的）；遠端比較新就先 rebase 再推。"""
    git("fetch", "--quiet")
    if int(git("rev-list", "--count", "@{u}..HEAD").strip() or 0) == 0:
        return False
    try:
        git("push")
    except RuntimeError:
        try:
            git("pull", "--rebase", "--autostash")
        except RuntimeError:
            # 衝突時不要讓網站專案卡在 rebase 進行中（之後每次都會失敗），退回原狀再回報
            subprocess.run(["git", "rebase", "--abort"], cwd=REPO, capture_output=True)
            raise
        git("push")
    return True


def main() -> int:
    args = sys.argv[1:]
    dry = "--dry-run" in args
    args = [a for a in args if a != "--dry-run"]
    key = args[0] if args else ""
    if not REPO.exists():
        raise RuntimeError(f"找不到網站專案：{REPO}")
    changed = write_changed()
    if dry:
        log(f"網站（dry-run）：寫了 {len(changed)} 集，未 commit／push")
        return 0
    if changed:
        commit(changed)
    pushed = push_if_ahead()
    if changed:
        log(f"網站：發布 {len(changed)} 集並推送，Vercel 會自動部署")
    else:
        log("網站：沒有新的集數要發布" + ("（補推了上次沒推成的 commit）" if pushed else ""))
    if key and not dry and (work_dir(key) / "upload.json").exists():
        (work_dir(key) / "site.json").write_text(json.dumps({"url": page_url(key)}, ensure_ascii=False) + "\n",
                                                 encoding="utf-8")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        log(f"publish_site 失敗：{exc}")
        sys.exit(1)
