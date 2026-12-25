# PopNews

每天自動產生「台灣新聞一分鐘」直式短影音（1080×1920）並上傳 YouTube Shorts：抓台灣各家媒體的新聞，由 Claude 改寫成旁白稿，用使用者自己的聲音（GPT-SoVITS 聲音複製）配音，再用 Remotion 做成影片。個人自用，在自己的 Windows 電腦上每天自動執行。

## 功能

- **三個節目自動產出**：早報（每天 07:00）、晚報（每天 19:00）、一週回顧（週日 21:00），做完自動上傳到 YouTube「台灣新聞一分鐘」頻道。
- **抓新聞與選稿**：17 家台灣媒體（RSS／新聞 sitemap／列表頁），由 Claude 從清單挑 6 則（每則一兩句）一般民眾最該知道、和台灣相關的新聞，越多家媒體報導的事件越優先。
- **改寫旁白**：依 `config/style.md` 的風格用自己的話改寫，約一分鐘、硬上限 1 分 30 秒；開場先講一句當天最吸引人的新聞（hook），再接「HI! Pop News 來囉，今天是…」。
- **本人聲音配音**：GPT-SoVITS 微調模型；中文用台灣讀音表修正讀音，逐字母唸的英文縮寫改用美式唸法再轉成本人音色；每句聽回檢查，唸錯就重唸。
- **直式影片**：程式產生的圖卡與統計長條圖、每則一張來源報導照片（只取中央一部分並標出處）、阿拉伯數字字幕、真實樂器錄音的背景音樂，片尾列出新聞來源。
- **上傳**：說明欄附新聞來源與 hashtag，標示 AI 合成內容；已上傳的不會重複上傳。每支影片附 CC 字幕（照稿子與每段時間產生，不靠語音辨識），台灣版另附一條自己翻的英文字幕；其他語言可用 YouTube 自動翻譯。

- **美國版「US One Minute」**（2026-12-20 上線）：同一套程式做英文版，美東時間每天 07:00、19:00 與週日 21:00 整點公開到另一個頻道。新聞來自 29 個美國媒體的 RSS；Claude 選題寫稿，封鎖 Claude 但開放 Google AI 的 5 家只交給 Gemini 處理並在說明欄標明；配音是 Gemini 語音模型用現代新聞主播的語氣唸英文（失敗時退回本機的 Kokoro），再轉成使用者本人的音色。

## 重點

- 電腦要開著且已登入，`claude` CLI 要維持登入（寫稿走 Claude 訂閱額度）；錯過排程時間（關機、睡眠）會在下次開機登入後補跑。
- 這個 repo 是公開的。**不進 git**：`voice/`（使用者的錄音與聲音）、模型權重、`secrets/`（YouTube OAuth 憑證）、每天抓的新聞照片、`work/`、`output/`、`logs/`。
- 稿子只用新聞摘要裡的事實、用自己的話改寫，不逐句改寫單篇報導；程式會丟掉不在輸入清單內的來源網址。每支影片片尾與說明欄都列出新聞來源。
- 和台灣無關的外國新聞，每天（早晚報合計）最多一則，而且必須是會影響國際情勢的重大新聞。
- 加新聞來源前先看對方的 `robots.txt`，明文禁止 AI 使用或點名封鎖 Claude 的不收（例外與已排除的名單見 `docs/news-sources.md`）。
- 新聞照片受著作權保護：只取中央一部分（面積不超過原圖 2/3）並標出處，這只是縮小引用範圍、不等於取得授權；電視新聞截圖不使用（見智財局函釋）。
- 每部影片設 `containsSyntheticMedia=true`（Studio 的「AI 使用」顯示「是」）。
- 多地區：台灣版的設定、工作資料、輸出都在原位；其他地區放在 `config/regions/<地區>/`、`work/<地區>/`、`output/<地區>/`。美國版由每 10 分鐘執行一次的 `pipeline/dispatch.py` 依美東時間安排開工（公開前 40 分鐘，台灣版還在做就等它做完；一次只做一集），做完先私人上傳並設定 YouTube 定時公開。
- 背景音樂只用真實樂器實錄、可放 YouTube 的授權（CC0 優先）。

## 流程

```
pipeline/run_daily.py（Windows 工作排程器「PopNews 每日影片」，每天 07:00）
|
├─[1]─ pipeline/fetch_news.py    抓 17 家媒體的 RSS／新聞 sitemap／列表頁（過去 24 小時，見 docs/news-sources.md）→ work/<日期>/news.json
├─[2]─ pipeline/write_script.py  claude -p（走 Claude 訂閱額度）依 config/style.md 改寫成旁白稿 → script.json
├─[3]─ pipeline/fetch_images.py 每則新聞從來源文章頁取一張照片，只留中央一部分（最多原圖面積 2/3）→ images.json
├─[4]─ pipeline/tts.py           GPT-SoVITS（v2ProPlus）用使用者聲音合成每段旁白 → work/<日期>/audio/
├─[5]─ video/                    Remotion 直式範本 render → output/<日期>.mp4
├─[6]─ pipeline/upload.py        YouTube Data API 上傳到「台灣新聞一分鐘」頻道，說明欄附新聞來源，標示 AI 合成內容
├─[7]─ pipeline/captions.py      產生 CC 字幕檔並上傳成影片的字幕軌，順便補 2 支還沒有字幕的舊影片（失敗不影響這一集）
└─[8]─ pipeline/publish_site.py  把這集發布到 bugaudi.cc/popnews/tw/
```

三個節目共用同一條流程（設定在 `config/editions.json`，方塊圖見 `ARCHITECTURE.md`）：

| 節目 | 排程 | 執行代號（工作檔資料夾、影片檔名） | 和早報的差別 |
|---|---|---|---|
| 早報 | 每天 07:00「PopNews 每日影片」 | `<日期>` | — |
| 晚報 | 每天 19:00「PopNews 晚報」 | `<日期>-pm` | 只抓當天 07:00 之後的新聞；和早報同主題、沒有新發展的最多 2 則（程式會拿掉多的），有後續發展的不算 |
| 一週回顧 | 週日 21:00「PopNews 一週回顧」 | `<日期>-week` | 不抓新聞；從本週（週一到週日）早晚報挑 7 則，再從本週每天的新聞清單找後續報導更新內容；目標 2 分鐘、硬上限 3 分鐘 |

## 怎麼跑

一次跑完（排程就是跑這個；已有產出的步驟會略過，失敗後重跑會從中斷處接續，要重做某步就刪掉該步的產出檔）：

```powershell
python pipeline/run_daily.py                       # 日期可省略（預設今天）；測試可加 --privacy private
python pipeline/run_daily.py [日期] --edition pm|week   # 晚報／一週回顧；加 --no-upload 只做到影片、不上傳
pwsh -File pipeline/register_task.ps1               # 註冊／更新排程（早報 07:00、晚報 19:00、週日回顧 21:00，以及每 10 分鐘的分派）
python pipeline/dispatch.py --plan                  # 看美國版接下來兩天幾點開工、幾點公開（只印出，不執行）
python pipeline/run_daily.py [日期] --region us --edition pm --no-upload   # 手動做一集美國版（不上傳）
python -m pytest tests -q                           # 排程分派與英文寫稿檢查的測試
```

- 排程用 `pythonw.exe` 執行（不跳視窗）。一週回顧錯過週日、隔天補跑時會自動回到剛結束的那一週。
- 過程與錯誤都在 `logs/popnews.log`（`[每日]` 開頭的是排程本身）。近期一集全程約 20～35 分鐘，配音最久。
- 第一次使用或 token 失效時，先跑 `python pipeline/upload.py auth` 授權 YouTube（細節見 `docs/youtube.md`）。
- 管理用授權 `python pipeline/upload.py auth-manage`（`secrets/token-manage.json`，可改已上傳影片）：網站發布時用來替說明欄補網站連結，也用來上傳 CC 字幕；失效只會略過這兩件事，不影響上傳。

分步驟跑：

```powershell
python pipeline/fetch_news.py 2026-11-29     # 日期可省略（預設今天）；同一次執行的各步驟要傳同一個日期
python pipeline/write_script.py 2026-11-29   # 需要本機已登入 claude CLI；可用 POPNEWS_MODEL 換模型
~/tools/GPT-SoVITS/.venv/Scripts/python.exe pipeline/tts.py 2026-11-29
cd video
node scripts/build-props.mjs 2026-11-29
pnpm exec remotion render PopNews ../output/2026-11-29.mp4 --props=props/2026-11-29.json
cd ..
python pipeline/upload.py 2026-11-29         # 公開狀態看 config/youtube.json；測試可加 --privacy private
```

影片 render 方式見 `video/README.md`。配音環境的安裝與微調聲音（只在補錄音後才需要重練）見 `docs/voice.md`。

## 目前狀態

（2026-12-14）三個節目都已上線、每天自動跑：早報 07:00、晚報 19:00、週日 21:00 一週回顧（12/20 起，原本 20:00），做完自動上傳到「台灣新聞一分鐘」頻道。

- 新聞：17 家媒體，選稿以台灣相關新聞為主，和台灣無關的外國新聞每天最多一則且須重大。
- 配音：使用者的聲音（GPT-SoVITS 微調模型），中文讀音用台灣讀音表（`config/tw_pinyin.json`）修正；逐字母唸的英文縮寫改用美式唸法再轉成使用者音色。
- 待處理：使用者回報的讀音問題中，跌、「倒是」的倒已用讀音表修正；期、籍、艙與ㄡ韻母重新合成的試聽版本使用者聽過都說很好，屬於偶發唸不準，先觀察；「垃圾車」整個被切成一個詞時讀音表對不到，也還沒處理。

- 2026-12-19 新增新聞網站 https://bugaudi.cc/popnews/tw/ ：每集上傳後自動發布一頁（文字稿、來源、內嵌影片），YouTube 說明欄附連結（`pipeline/publish_site.py`，設定在 `config/site.json`）。
- 2026-12-20 每支影片加上 CC 字幕（`pipeline/captions.py`）；同日起台灣版另附英文字幕（Claude 翻譯，`config/youtube.json` 的 `caption_translations`）。舊影片分批補：每集順便補 2 條，中文先補完再補英文。
- 2026-12-19 依 Studio 數據調整（續看比率決定觀看數）：開場只唸一句重點、標題重點在前、早報和晚報與上一集重覆最多 1 則；之後每週看續看比率的變化。

- 2026-12-20 美國版「US One Minute」上線：美東每天 07:00、19:00 整點公開，一週回顧從美東 12/27（週日 21:00）開始；美國版的網頁還沒做。早報、晚報改成 6 則、每則一兩句（原本 4 則）。
- 2026-12-26 美國版的英文改由 Gemini 語音模型用新聞主播的語氣唸（使用者試聽後選定；免費額度一天 10 次，一集用 1 次），唸不出來時自動退回本機的 Kokoro。詳見 `工作紀錄/2026-12-26-工作紀錄.md`。

每次工作的過程、使用者的決定與試聽結果記在 [`工作紀錄/`](工作紀錄/)（一天一個檔）。

## 相關文件

- `ARCHITECTURE.md`：功能圖與系統圖（方塊圖）。
- `docs/superpowers/specs/2026-12-20-us-production-design.md`：美國版與多地區架構的設計。
- `docs/news-sources.md`：新聞來源清單、各家抓法與則數、不收的來源與原因。
- `docs/voice.md`：配音環境（GPT-SoVITS、Kokoro、Seed-VC）、聲音設定、台灣讀音、回聽重唸、英文縮寫、微調聲音。
- `docs/youtube.md`：頻道、OAuth、上傳設定、配額、頻道功能與營利門檻、用 Studio 改頻道設定的方法。
- `docs/bgm.md`：背景音樂的曲目、選曲條件與音檔處理方式。
- `video/README.md`：影片 render 方式。
- `config/style.md`：旁白的寫作風格。
- `工作紀錄/`：每次工作的過程（一天一個檔）。
