"""把 output/<日期>.mp4 上傳到 YouTube（YouTube Data API v3，videos.insert）。

  python pipeline/upload.py auth                 # 第一次：授權（印出網址，用頻道擁有者帳號登入同意）
  python pipeline/upload.py auth-manage          # 管理用授權（改已上傳影片的說明欄；publish_site.py 補網站連結用）
  python pipeline/upload.py [日期] [--privacy private|unlisted|public]

輸入：work/<日期>/script.json（標題、說明、標籤、來源）、output/<日期>.mp4、config/youtube.json
輸出：work/<日期>/upload.json（影片 ID；已上傳過就不重複上傳）
憑證：secrets/client_secret.json（OAuth 電腦版用戶端）、secrets/token.json（授權後產生）；都在 .gitignore
      secrets/token-manage.json：管理用授權（youtube.force-ssl）。和上傳用的分開，它失效不影響每天上傳
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import FFMPEG_BIN, ROOT, editions, log, run_date, split_key, work_dir  # noqa: E402

SECRETS = ROOT / "secrets"
CLIENT_FILE = SECRETS / "client_secret.json"
TOKEN_FILE = SECRETS / "token.json"
SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]
MANAGE_TOKEN_FILE = SECRETS / "token-manage.json"
MANAGE_SCOPES = ["https://www.googleapis.com/auth/youtube.force-ssl"]
AUTH_PORT = 8765
RETRY_STATUS = {500, 502, 503, 504}


def credentials(interactive: bool = False, token_file: Path = TOKEN_FILE, scopes: list[str] = SCOPES):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    # auth 指令一律重新授權：舊 token 被撤銷時 refresh 會丟 invalid_grant，不能靠它修
    creds = None if interactive or not token_file.exists() else \
        Credentials.from_authorized_user_file(str(token_file), scopes)
    if creds and creds.valid:
        return creds
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
    elif interactive:
        from google_auth_oauthlib.flow import InstalledAppFlow
        flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_FILE), scopes)
        creds = flow.run_local_server(
            port=AUTH_PORT, open_browser=False,
            authorization_prompt_message="請用頻道擁有者的 Google 帳號開啟並同意：{url}",
            success_message="授權完成，可以關閉這個分頁。")
    else:
        cmd = "auth" if token_file == TOKEN_FILE else "auth-manage"
        raise RuntimeError(f"還沒授權或授權已失效，請先執行：python pipeline/upload.py {cmd}")
    token_file.write_text(creds.to_json(), encoding="utf-8")
    return creds


def clean(text: str, limit: int) -> str:
    """YouTube 標題／說明不接受 < >，並有長度上限。"""
    text = text.replace("<", "＜").replace(">", "＞")
    return text if len(text) <= limit else text[: limit - 1] + "…"


def bgm_credit(day: str) -> str:
    """render 用的 props 裡記著當天選到的背景音樂署名（CC BY 要附；CC0 沒有）。"""
    props = ROOT / "video" / "props" / f"{day}.json"
    if not props.exists():
        return ""
    return (json.loads(props.read_text(encoding="utf-8")).get("bgm") or {}).get("credit", "")


def image_credits(day: str) -> list[str]:
    """影片裡用到的新聞照片出處（fetch_images.py 產生的 images.json）。"""
    file = work_dir(day) / "images.json"
    if not file.exists():
        return []
    images = json.loads(file.read_text(encoding="utf-8"))
    return [f"・第 {key.removeprefix('story')} 則：{img['outlet']}（擷取部分畫面）\n  {img['url']}"
            for key, img in sorted(images.items(), key=lambda kv: int(kv[0].removeprefix("story")))]


def site_url(key: str) -> str:
    """這一集在網站上的網址（上傳後 publish_site.py 才發布，約一兩分鐘後可開）。沒有設定檔就不放。"""
    file = ROOT / "config" / "site.json"
    return f"{json.loads(file.read_text(encoding='utf-8'))['base_url']}{key}/" if file.exists() else ""


def build_description(script: dict, cfg: dict, credit: str = "", images: list[str] | None = None, page: str = "") -> str:
    lines = [script.get("description", "").strip(), ""]
    if page:  # 網站的文字稿頁：讓觀眾看全文與來源，也讓 Google 發現新頁面
        lines += [f"文字稿與新聞來源整理：{page}", ""]
    lines.append("新聞來源：")
    seen = set()
    for story in script["stories"]:
        for src in story.get("sources", []):
            if src["url"] in seen:
                continue
            seen.add(src["url"])
            lines.append(f"・{src['outlet']}｜{src['title']}\n  {src['url']}")
    if images:
        lines += ["", "圖片來源：", *images]
    if credit:
        lines += ["", f"背景音樂：{credit}"]
    lines += ["", cfg.get("disclosure", "")]
    # hashtag 放最後（前三個會顯示在標題上方）：固定的在前，當天主題在後；說明太長被截斷時也要留著
    tags = " ".join(f"#{t}" for t in dict.fromkeys([*cfg.get("hashtags", []), *script.get("hashtags", [])]))
    body = clean("\n".join(lines).strip(), 5000 - len(tags) - 2)
    return f"{body}\n\n{tags}" if tags else body


def build_tags(tags: list[str]) -> list[str]:
    """標籤總長（含分隔）上限 500 字元。"""
    out, total = [], 0
    for t in dict.fromkeys(t.strip() for t in tags if t.strip()):
        cost = len(t) + (2 if " " in t else 0) + (1 if out else 0)
        if total + cost > 500:
            break
        out.append(t)
        total += cost
    return out


def audio_streams(video: Path) -> int:
    """用 ffprobe 數影片裡的音軌（曾誤傳 render 時還沒配音的無聲版）。"""
    ffprobe = FFMPEG_BIN / "ffprobe.exe"
    if not ffprobe.exists():
        raise RuntimeError(f"找不到 ffprobe：{ffprobe}")
    proc = subprocess.run([str(ffprobe), "-v", "error", "-select_streams", "a", "-show_entries",
                           "stream=index", "-of", "csv=p=0", str(video)],
                          capture_output=True, text=True, check=True)
    return len(proc.stdout.split())


def upload(day: str, privacy: str | None) -> str:
    import httplib2
    from googleapiclient.discovery import build
    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload

    out_dir = work_dir(day)
    record = out_dir / "upload.json"
    if record.exists():
        vid = json.loads(record.read_text(encoding="utf-8"))["videoId"]
        log(f"{day} 已上傳過（{vid}），略過")
        return vid
    video = ROOT / "output" / f"{day}.mp4"
    if not video.exists():
        raise RuntimeError(f"找不到影片 {video}，請先 render")
    if not audio_streams(video):
        raise RuntimeError(f"{video.name} 沒有音軌，不上傳（是不是 render 前還沒跑 tts.py？）")
    script = json.loads((out_dir / "script.json").read_text(encoding="utf-8"))
    cfg = json.loads((ROOT / "config" / "youtube.json").read_text(encoding="utf-8"))
    privacy = privacy or cfg["privacy"]
    edition = split_key(day)[1]
    edition_tags = [] if edition == "am" else [editions()[edition]["label"]]

    body = {
        "snippet": {
            "title": clean(script["video_title"], 100),
            "description": build_description(script, cfg, bgm_credit(day), image_credits(day),
                                             # 網站只發布公開的集數，私人／不公開上傳時放了連結會 404
                                             site_url(day) if privacy == "public" else ""),
            "tags": build_tags(script.get("tags", []) + cfg.get("extra_tags", []) + edition_tags),
            "categoryId": cfg["category_id"],
            "defaultLanguage": "zh-Hant",
            "defaultAudioLanguage": "zh-Hant",
        },
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": False,
            # 旁白是使用者聲音的 AI 複製：依 YouTube 規定揭露為合成內容
            "containsSyntheticMedia": True,
        },
    }
    youtube = build("youtube", "v3", credentials=credentials())
    media = MediaFileUpload(str(video), mimetype="video/mp4", chunksize=8 * 1024 * 1024, resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    log(f"開始上傳 {video.name}（{video.stat().st_size / 1e6:.1f} MB，{privacy}）")
    response, retries = None, 0
    while response is None:
        try:
            status, response = request.next_chunk()
            if status:
                log(f"上傳進度 {status.progress() * 100:.0f}%")
        except (HttpError, httplib2.HttpLib2Error, ConnectionError, TimeoutError) as exc:
            transient = not isinstance(exc, HttpError) or exc.resp.status in RETRY_STATUS
            if not transient or retries >= 5:
                raise
            retries += 1
            log(f"上傳暫時失敗（{exc!r}），{2 ** retries} 秒後從中斷處續傳")
            time.sleep(2 ** retries)
    vid = response["id"]
    record.write_text(json.dumps({"videoId": vid, "privacy": privacy, "url": f"https://youtu.be/{vid}",
                                  "uploadedAt": time.strftime("%Y-%m-%dT%H:%M:%S%z")},
                                 ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"上傳完成：https://youtu.be/{vid}（{privacy}）")
    return vid


def main() -> int:
    args = sys.argv[1:]
    if args[:1] == ["auth"]:
        credentials(interactive=True)
        log("YouTube 授權完成，token 存在 secrets/token.json")
        return 0
    if args[:1] == ["auth-manage"]:
        credentials(interactive=True, token_file=MANAGE_TOKEN_FILE, scopes=MANAGE_SCOPES)
        log("YouTube 管理用授權完成，token 存在 secrets/token-manage.json")
        return 0
    privacy = None
    if "--privacy" in args:
        i = args.index("--privacy")
        if i + 1 >= len(args):
            raise ValueError("--privacy 後面要接 private／unlisted／public")
        privacy = args[i + 1]
        if privacy not in ("private", "unlisted", "public"):
            raise ValueError(f"--privacy 只能是 private／unlisted／public：{privacy}")
        del args[i:i + 2]
    upload(run_date([sys.argv[0], *args]), privacy)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        log(f"upload 失敗：{exc!r}")
        raise
