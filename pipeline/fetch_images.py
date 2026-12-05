"""替每則新聞找一張報導照片：從來源文章頁的 og:image 下載，只擷取照片中央的一部分。

使用者指定（2026-12-05）：新聞網站的照片不可整張使用，最多取原圖面積的三分之二，
並在畫面與說明欄標出處。裁切不代表沒有著作權風險，只是把引用範圍縮小。

輸入：work/<日期>/script.json
輸出：work/<日期>/images/storyN.jpg、work/<日期>/images.json
      （{"story1": {"file", "outlet", "title", "url", "image_url"}}；找不到照片的那則不會出現）

找不到照片不算失敗（那則照舊只有文字卡），所以這支一律回傳 0，不擋每日排程。需要 Pillow。
"""
from __future__ import annotations

import io
import json
import sys
import time
import urllib.parse

from common import log, run_date, work_dir
from fetch_news import ARTICLE_DELAY_SEC, fetch, meta

KEEP_AREA = 2 / 3          # 最多保留原圖面積的比例（使用者指定）
ASPECT = 16 / 9            # 畫面上照片卡的比例
MIN_WIDTH, MIN_HEIGHT = 480, 270   # 太小的多半是網站 logo 或縮圖
MAX_BYTES = 8 * 1024 * 1024
OUT_WIDTH = 1280
# 網站預設分享圖（不是這則新聞的照片）常見的檔名
GENERIC = ("logo", "default", "og_image", "og-image", "share", "placeholder", "favicon", "noimage", "no-image")


def crop_box(width: int, height: int) -> tuple[int, int, int, int]:
    """置中裁成 16:9，且面積不超過原圖的 KEEP_AREA。"""
    w, h = width, height
    if w / h > ASPECT:
        w = h * ASPECT
    else:
        h = w / ASPECT
    limit = width * height * KEEP_AREA
    if w * h > limit:
        scale = (limit / (w * h)) ** 0.5
        w, h = w * scale, h * scale
    w, h = int(w), int(h)   # 無條件捨去，面積只會更小
    left, top = (width - w) // 2, (height - h) // 2
    return left, top, left + w, top + h


def article_image(url: str) -> str:
    page = fetch(url).decode("utf-8", errors="replace")
    image = meta(page, "og:image")
    return urllib.parse.urljoin(url, image.strip()) if image else ""


def pick(story: dict, used: set[str], out_file) -> dict | None:
    from PIL import Image, ImageOps
    for src in story.get("sources", []):
        try:
            image_url = article_image(src["url"])
            time.sleep(ARTICLE_DELAY_SEC)
            name = urllib.parse.urlparse(image_url).path.rsplit("/", 1)[-1].lower()
            if not image_url.startswith("http") or image_url in used or any(g in name for g in GENERIC):
                continue
            data = fetch(image_url)
            if len(data) > MAX_BYTES:
                continue
            img = ImageOps.exif_transpose(Image.open(io.BytesIO(data)))  # 直拍照片先轉正再量尺寸
            if img.width < MIN_WIDTH or img.height < MIN_HEIGHT:
                continue
            part = img.convert("RGB").crop(crop_box(img.width, img.height))
            kept_area = round(part.width * part.height / (img.width * img.height), 3)
            if part.width > OUT_WIDTH:
                part = part.resize((OUT_WIDTH, round(OUT_WIDTH * part.height / part.width)), Image.LANCZOS)
            part.save(out_file, "JPEG", quality=88)
            used.add(image_url)
            return {"file": f"images/{out_file.name}", "outlet": src["outlet"], "title": src["title"],
                    "url": src["url"], "image_url": image_url,
                    "original": [img.width, img.height], "kept_area": kept_area}
        except Exception as exc:  # noqa: BLE001 — 單一來源失敗就換下一個
            log(f"照片取得失敗（{src.get('outlet')}）：{exc!r}")
    return None


def main() -> int:
    out_dir = work_dir(run_date(sys.argv))
    result: dict = {}
    try:
        script = json.loads((out_dir / "script.json").read_text(encoding="utf-8"))
        (out_dir / "images").mkdir(exist_ok=True)
        used: set[str] = set()
        for i, story in enumerate(script["stories"], 1):
            found = pick(story, used, out_dir / "images" / f"story{i}.jpg")
            if found:
                result[f"story{i}"] = found
                log(f"第 {i} 則照片：{found['outlet']}（原圖 {found['original'][0]}×{found['original'][1]}）")
            else:
                log(f"第 {i} 則找不到可用的照片，只用文字卡")
    except Exception as exc:  # noqa: BLE001
        log(f"fetch_images 失敗，今天不放照片：{exc!r}")
        result = {}
    (out_dir / "images.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
