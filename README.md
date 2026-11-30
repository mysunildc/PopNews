# PopNews

每天自動產生「台灣新聞一分鐘」直式短影音（1080×1920），用使用者自己的聲音（GPT-SoVITS 聲音複製）唸稿，並上傳 YouTube Shorts。

## 流程

```
run_daily（Windows 工作排程器，每天一次）
|
├─[1]─ pipeline/fetch_news.py    抓中央社、公視、自由時報 RSS（過去 24 小時）→ work/<日期>/news.json
├─[2]─ pipeline/write_script.py  claude -p（走 Claude 訂閱額度）依 config/style.md 改寫成旁白稿 → script.json
├─[3]─ pipeline/tts.py           GPT-SoVITS（v2ProPlus，零樣本）用使用者聲音合成每段旁白 → work/<日期>/audio/
├─[4]─ video/                    Remotion 直式範本 render → output/<日期>.mp4
└─[5]─ （待做）上傳               YouTube Data API，說明欄附新聞來源，標示 AI 合成語音
```

## 怎麼跑

```powershell
python pipeline/fetch_news.py 2026-11-29     # 日期可省略（預設今天）；同一次執行的各步驟要傳同一個日期
python pipeline/write_script.py 2026-11-29   # 需要本機已登入 claude CLI；可用 POPNEWS_MODEL 換模型
~/tools/GPT-SoVITS/.venv/Scripts/python.exe pipeline/tts.py 2026-11-29   # 約 4 分鐘（CPU）
cd video
node scripts/build-props.mjs 2026-11-29
pnpm exec remotion render PopNews ../output/2026-11-29.mp4 --props=props/2026-11-29.json
```

影片 render 方式見 `video/README.md`。LOG 在 `logs/popnews.log`。

## 內容原則

- 稿子只用 RSS 摘要裡的事實，用自己的話改寫，不逐句改寫單篇報導；程式會丟掉不在輸入清單內的來源網址。
- 畫面只用程式產生的圖卡，不用新聞截圖（電視新聞畫面受著作權保護，見智財局函釋）。
- 每支影片片尾與說明欄列出新聞來源。
- 聲音樣本（`voice/*.wav`）與模型不進 git。

## 配音環境（本機，不進 git）

- GPT-SoVITS：`~/tools/GPT-SoVITS`（bilibili/GPT-SoVITS commit `6d51ffc`），Python 3.11 venv（uv 建立，CPU 版 PyTorch），另補裝 `resampy`（官方 requirements 漏列）。
- 預訓練模型由官方 HuggingFace `XXXXRT/GPT-SoVITS-Pretrained` 下載。
- FFmpeg 共用程式庫：`~/tools/ffmpeg-8.1-shared`（BtbN autobuild-2026-11-28-13-45，SHA-256 已核對），torchcodec 需要。
- 本機 BIOS 未開 VT-x，Docker Desktop 無法啟動，所以目前是原生安裝；開了 VT-x 後可改成「配音時才啟動 Docker」。
- 聲音設定在 `config/voice.json`；參考音 `voice/ref.wav` 由 `voice/sample-1.wav` 0.35～7.6 秒切出。

## 目前狀態

- 2026-11-29：抓新聞、Claude 改寫稿子、Remotion 直式範本都已實測可用（render 一支約 3～4 分鐘）。
- 2026-11-30：使用者錄了兩段約 87 秒的樣本；GPT-SoVITS 零樣本配音已接上，93 秒旁白在 CPU 約 3.5 分鐘，音量正規化到峰值 -1 dBFS。待使用者試聽：是否要微調模型、修正破音字（如「冠」）。YouTube 上傳與每日排程尚未做。
