# PopNews

每天自動產生「台灣新聞一分鐘」直式短影音（1080×1920），用使用者自己的聲音（GPT-SoVITS 聲音複製）唸稿，並上傳 YouTube Shorts。

## 流程

```
pipeline/run_daily.py（Windows 工作排程器「PopNews 每日影片」，每天 07:00）
|
├─[1]─ pipeline/fetch_news.py    抓 17 家媒體的 RSS／新聞 sitemap／列表頁（過去 24 小時，見「內容原則」）→ work/<日期>/news.json
├─[2]─ pipeline/write_script.py  claude -p（走 Claude 訂閱額度）依 config/style.md 改寫成旁白稿 → script.json
├─[3]─ pipeline/fetch_images.py 每則新聞從來源文章頁取一張照片，只留中央一部分（最多原圖面積 2/3）→ images.json
├─[4]─ pipeline/tts.py           GPT-SoVITS（v2ProPlus，零樣本）用使用者聲音合成每段旁白 → work/<日期>/audio/
├─[5]─ video/                    Remotion 直式範本 render → output/<日期>.mp4
└─[6]─ pipeline/upload.py        YouTube Data API 上傳到「台灣新聞一分鐘」頻道，說明欄附新聞來源，標示 AI 合成內容
```

三個節目共用同一條流程（設定在 `config/editions.json`，方塊圖見 `ARCHITECTURE.md`）：

| 節目 | 排程 | 執行代號（工作檔資料夾、影片檔名） | 和早報的差別 |
|---|---|---|---|
| 早報 | 每天 07:00「PopNews 每日影片」 | `<日期>` | — |
| 晚報 | 每天 19:00「PopNews 晚報」 | `<日期>-pm` | 只抓當天 07:00 之後的新聞；和早報同主題、沒有新發展的最多 2 則（程式會拿掉多的），有後續發展的不算 |
| 一週回顧 | 週日 20:00「PopNews 一週回顧」 | `<日期>-week` | 不抓新聞；從本週（週一到週日）早晚報挑 7 則，再從本週每天的新聞清單找後續報導更新內容；目標 2 分鐘、硬上限 3 分鐘 |

手動跑：`python pipeline/run_daily.py [日期] --edition pm|week`；加 `--no-upload` 只做到影片、不上傳。一週回顧錯過週日、隔天補跑時會自動回到剛結束的那一週。

## 怎麼跑

一次跑完（排程就是跑這個；已有產出的步驟會略過，失敗後重跑會從中斷處接續，要重做某步就刪掉該步的產出檔）：

```powershell
python pipeline/run_daily.py                       # 日期可省略（預設今天）；測試可加 --privacy private
pwsh -File pipeline/register_task.ps1               # 註冊／更新三個排程（早報 07:00、晚報 19:00、週日回顧 20:00）
```

- 排程用 `pythonw.exe` 執行（不跳視窗），錯過時間（關機、睡眠）會在下次開機登入後補跑；電腦要開著且已登入，`claude` CLI 要維持登入。
- 過程與錯誤都在 `logs/popnews.log`（`[每日]` 開頭的是排程本身）。全程約 10 分鐘。
- `upload.py` 上傳前會用 ffprobe 檢查影片有沒有音軌，沒有就不傳。

分步驟跑：

```powershell
python pipeline/fetch_news.py 2026-11-29     # 日期可省略（預設今天）；同一次執行的各步驟要傳同一個日期
python pipeline/write_script.py 2026-11-29   # 需要本機已登入 claude CLI；可用 POPNEWS_MODEL 換模型
~/tools/GPT-SoVITS/.venv/Scripts/python.exe pipeline/tts.py 2026-11-29   # 約 4 分鐘（CPU）
cd video
node scripts/build-props.mjs 2026-11-29
pnpm exec remotion render PopNews ../output/2026-11-29.mp4 --props=props/2026-11-29.json
cd ..
python pipeline/upload.py 2026-11-29         # 公開狀態看 config/youtube.json；測試可加 --privacy private
```

影片 render 方式見 `video/README.md`。LOG 在 `logs/popnews.log`。

## YouTube 上傳

- 頻道：「台灣新聞一分鐘」（品牌帳戶，頻道 ID `UCZ6oedrqScBQtodC7jxlwPg`）。名稱「PopNews」建立時被 YouTube 拒絕。
- Google Cloud 專案 `PopNews`，OAuth 用戶端 `popnews-uploader`（電腦版），同意畫面已發布正式版（未驗證，會出現「未經驗證」警告，自用不影響）。首頁與隱私權政策放在 `https://bugaudi.cc/popnews/`。OAuth 憑證只存在本機 `secrets/`。
- `secrets/client_secret.json`、`secrets/token.json` 不進 git。token 失效（例如在 Google 帳戶移除授權）時重跑 `python pipeline/upload.py auth`，用頻道擁有者的 Google 帳號登入、選「台灣新聞一分鐘」頻道同意。
- 每部影片設 `containsSyntheticMedia=true`（Studio 的「AI 使用」顯示「是」）、非兒童專屬、類別「新聞與政治」。上傳完把影片 ID 寫進 `work/<日期>/upload.json`，重跑不會重複上傳。
- 配額：videos.insert 每天 100 次（官方文件 2026-12-02 查證），每天一支足夠。
- 頻道已在 2026-12-05 完成手機驗證，「中階功能」已啟用（自訂縮圖、超過 15 分鐘的影片、直播）。說明欄網址是否已變成可點的連結還沒確認。「進階功能」仍是「符合資格」，要另外通過進階驗證才會啟用。
- 頻道設定用自動化 Chrome（已登入頻道擁有者帳號，`--remote-debugging-port=9222`）加 Playwright `connect_over_cdp` 操作 YouTube Studio；YouTube Data API 不能換頭像。
- 營利（YouTube 合作夥伴計畫）門檻：1,000 位訂閱，加上 365 天內 4,000 小時觀看或 90 天內 1,000 萬次 Shorts 觀看（2026-12-05 讀 Studio 營利頁）。居住國家已設為台灣、已開啟「符合資格時通知」。達標後還要過營利政策審查：照同一範本大量產生、只唸 AI 稿子的內容，以及大量使用別人的照片影片，都可能被判定不符。

## 背景音樂

- 曲目清單在 `config/bgm.json`，檔案放 `video/public/bgm/`，`build-props.mjs` 依日期輪流選一首；整支影片循環播放，旁白時音量 `volume`（0.12），來源卡時 `sources_volume`（0.35），頭尾淡入淡出。有 `credit` 的曲目，`upload.py` 會在說明欄加「背景音樂：…」。
- 只用真實樂器實錄、可放 YouTube 的授權（CC0 優先），要在原始頁面查到錄音證據。
- 目前 11 首（原 12 首，_steef 那首 2026-12-10 依使用者意見停用；都是 Freesound CC0；前兩首 2026-12-02、後十首 2026-12-03 查證，每首的樂器與錄音器材記在 `config/bgm.json` 的 `instrument`、原始頁面在 `source`）：
  - （已停用）_steef〈ukulele.wav〉：烏克麗麗指彈，頁面寫「Recorded with sansa clip」，作者標可循環。https://freesound.org/people/_steef/sounds/173122/
  - Vassilis02〈ac. guitar loop.wav〉：木吉他，頁面寫「recorded Live on a ZOOM H5」。https://freesound.org/people/Vassilis02/sounds/565901/
  - 2026-12-03 加入：木吉他指彈（kvgarlic）、卡林巴（SamuelGremaud、iluppai）、直立鋼琴（jay_mar）、曼陀林（Jackie-makes-noiz、t-man95）、峇里島甘美朗木琴（thedialogueproject）、手風琴（isohoo、EKVelika）、烏克麗麗（SeryLis）。
- 下載的是 Freesound 的 HQ 預覽 mp3（不用登入），用 ffmpeg 剪掉頭尾靜音、`acompressor`（-26 dB、2.5:1）輕壓動態、`loudnorm` 統一到約 -20 LUFS（旁白約 -23 LUFS）。新增曲目也照這個處理。
- 沒採用：sandib〈Ukulele in the morning〉原始音量 -49 LUFS、雜訊只低 13 dB，拉大會放大戶外雜音；公有領域古典錄音（Musopen，以及 Freesound 上的布拉姆斯搖籃曲音樂盒、巴哈）有被唱片公司 Content ID 誤認領的風險；翻彈流行歌、混了鼓組取樣或合成器的也不用；YouTube 音樂庫無法確認是不是真樂器錄音。

## 內容原則

- 新聞來源共 17 家（2026-12-10 加 NOWnews 與聯合早報），聯合早報原文是簡體，標題與摘要抓下來時轉成繁體（只換字、不換用詞，需要 `pip install opencc-python-reimplemented`；沒裝會照原文保留並記在 log），每天約 400 則，每家限制則數避免單一媒體佔掉大半清單。RSS：中央社（8 個分類各 6 則）、公視新聞網（25）、ETtoday新聞雲（30）、中央廣播電臺（30）、中天新聞網（30）、壹電視（30）、風傳媒（25）、遠見雜誌（15）、科技新報（15）、鉅亨網（20）、經濟日報（20）、中廣新聞網（10）。沒有 RSS 的 TVBS新聞網、東森新聞、NOWnews（各 25）與聯合早報（10）改讀新聞 sitemap，在 24 小時內平均取樣，摘要到文章頁讀 `og:description`。台視新聞網（約 25）沒有 RSS、sitemap 也停更，改從即時新聞列表頁取文章連結，標題、摘要、時間都到文章頁讀。
- 加來源前先看對方的 `robots.txt`，明文禁止 AI 使用或點名封鎖 Claude 的不收。2026-12-04 查證不收的：聯合新聞網（聯合報系明文禁止 LLM／AI 與商業使用）、中時與華視（點名封鎖 Claude 等 AI 爬蟲）、報導者（明文禁止 AI 用途）、Google 新聞（RSS 路徑禁止抓取）。其他沒收的：中視（只有節目影片頁）、年代（沒有新聞網站）、飛碟（只有電台公告）、三立（沒有 RSS）、Yahoo（沒標原始媒體）；自由時報、Newtalk 依使用者要求移除。例外：經濟日報同屬聯合報系、同樣有禁止條款，使用者知情後仍指定加回（2026-12-04）。
- 沒有外部的熱門排行：由 Claude 從清單裡挑 4 則（3～5 則），準則寫在 `write_script.py` 的 PROMPT：一般民眾最該知道、涵蓋不同類別、越多家媒體報導的事件越優先，來源盡量列不同媒體。
- 稿子只用 RSS 摘要裡的事實，用自己的話改寫，不逐句改寫單篇報導；程式會丟掉不在輸入清單內的來源網址。
- 畫面以程式產生的圖卡為主。2026-12-05 起依使用者決定，每則新聞加一張來源報導的照片：只取照片中央一部分（面積不超過原圖 2/3）、畫面與說明欄都標出處。新聞照片受著作權保護，裁切與標示出處只是縮小引用範圍，不等於取得授權；電視新聞截圖仍不使用（見智財局函釋）。
- 每支影片片尾與說明欄列出新聞來源。
- 聲音樣本（`voice/` 底下的錄音）與模型權重不進 git。
- 開場白固定由 `write_script.py` 產生：「HI! Pop News 來囉，今天是二零二六年十二月二十五日星期五。」（年份逐字唸），稿子從第一則新聞直接開始。配音時「HI! Pop News 來囉」固定用 `voice/greeting.wav`（2026-12-08 起是使用者本人錄的招呼語，取自 `voice/v2/greeting-3.wav`；舊的合成版備份在 `voice/greeting-舊聲音.wav`；都不進 git，格式須為 32 kHz 單聲道），「今天是…」每天合成後接上；模型只用中文訓練，英文整句合成不穩（實測唸成「Top News」「Pop Muse」）。檔案不在時退回整句合成，並用 `SPEAK_AS` 把發音用文字改成「Hi, Pop News!」，字幕照原文。

## 配音環境（本機，不進 git）

- GPT-SoVITS：`~/tools/GPT-SoVITS`（bilibili/GPT-SoVITS commit `6d51ffc`），Python 3.11 venv（uv 建立，CPU 版 PyTorch），另補裝 `resampy`（官方 requirements 漏列）。
- 預訓練模型由官方 HuggingFace `XXXXRT/GPT-SoVITS-Pretrained` 下載。
- FFmpeg 共用程式庫：`~/tools/ffmpeg-8.1-shared`（BtbN autobuild-2026-11-28-13-45，SHA-256 已核對），torchcodec 需要。
- 本機 BIOS 未開 VT-x，Docker Desktop 無法啟動，所以目前是原生安裝；開了 VT-x 後可改成「配音時才啟動 Docker」。
- 聲音設定在 `config/voice.json`（2026-12-08 起用第三次微調的模型 `popnews2`，RØDE Wireless GO II 重錄 16 段訓練）；參考音 `voice/v2/ref-lively.wav`（第 15 段的「你知道嗎？台北今天的氣溫…最高紀錄耶。」6 秒，語氣較活潑）；`temperature` 1.0、`top_k` 15（使用者試聽後認為語調比 0.6／5 自然）。舊模型 `popnews-e15.ckpt`／`popnews_e8_s384.pth` 與舊參考音 `voice/ref-2.wav` 保留，要換回去只需改 `voice.json`。
- 台灣讀音：GPT-SoVITS 中文前端用大陸讀音（淑 shū、星期 qī、垃圾 lājī）與大陸輕聲習慣（休息 xiū xi）。`config/tw_pinyin.json` 是台灣讀音表與「取消輕聲」詞表，由 `pipeline/build_tw_pinyin.py` 到萌典（教育部辭典資料）逐一查證產生；`pipeline/tw_pinyin.py` 在合成（`tts.py`）與訓練文字前處理時套進前端。要加字詞就改 `build_tw_pinyin.py` 的候選清單後重跑。
- 回聽重唸（2026-12-04）：`tts.py` 逐句合成，每句用 faster-whisper（`voice_check.py`）聽回文字、和稿子比對無聲調拼音；對不上或辨識信心低於 0.5 就重唸，每句最多 5 次（`voice.json` 的 `check_tries`，設 0 關閉；原本 3 次，2026-12-05 實測不夠），留分數最好的一版，結果寫在 `work/<日期>/audio/voice-check.json`。配音時間從約 3 分鐘變成約 10～20 分鐘。限制：比對不含聲調，聲調唸錯只能靠信心偏低間接抓到；模型本來就唸不好的音（例：「拳擊」三次都被聽成別的字）重唸也救不了，要靠補錄再訓練。
- 斷句預設 `cut3`（只在句號切，整句一起生成，語調較連貫）；可在 `voice.json` 設 `text_split_method` 改回 `cut5`（每個標點都切）。
- 英文縮寫（2026-12-12）：逐字母唸的縮寫（ADR、OTP、CPI）改用美式唸法再轉成使用者音色（`pipeline/acronym_voice.py`，見 `ARCHITECTURE.md` 的 P10）。另一個環境 `~/tools/seed-vc-env/.venv`（Python 3.11，uv 建立）裝 Kokoro 0.9.4（hexgrad，Apache-2.0，美式男聲 `am_michael`）與 Seed-VC 的相依套件；Seed-VC 程式在 `~/tools/seed-vc-src`（Plachtaa/seed-vc，GPL-3.0，已封存，commit `51383efd`，執行前已做安全檢查：沒有讀取家目錄機密或對外傳資料，只從 HuggingFace 下載官方模型；campplus 權重比對過是官方 CAM++），要在它的目錄執行、模型下載到它的 `checkpoints/`。torch 是 2.15（2.6 以上 `torch.load` 預設只載權重），另設 `TORCH_FORCE_WEIGHTS_ONLY_LOAD=1`。`transformers` 因 Seed-VC 固定在 4.46.3 仍有已知漏洞，只在載入不可信模型時有影響。轉好的縮寫存在 `voice/acronyms/<縮寫>/`（使用者的聲音，不進 git），刪掉資料夾就會重轉。保留原本唸法的清單在 `tts.py` 的 `ACRONYM_KEEP`（AI、NATO、NASA 等）。

## 微調聲音（只在補錄音後才需要重練，不是每天跑）

```powershell
$py = "$HOME/tools/GPT-SoVITS/.venv/Scripts/python.exe"
& $py pipeline/voice_train.py prepare   # voice/第N段.wav（沒有就用 sample*.wav）→ 依停頓切句、辨識、對照 voice/朗讀稿.md 換成正確文字
#   核對 work/voice-train/review.tsv（辨識結果 vs 採用文字），必要時直接改 list.txt
& $py pipeline/voice_train.py train     # 官方前處理 + SoVITS 8 輪 + GPT 15 輪，完成後寫入 config/voice.json
```

- 錄音檔名用「第N段.wav」（N 國字或數字皆可，例 `第十四段.wav`、`第11段.wav`），每檔只對照朗讀稿那一段（含標題，唸了標題也對得上）；有分段檔時就不用舊的 `sample*.wav`。
- 每次都從官方底模重練；含英文字母的句子會略過（中文前端會刪掉英文，跟聲音對不上）。
- `GPT_weights_v2ProPlus/popnews-e15.ckpt` 每次重練會被覆蓋，要保留舊版請先另存（例 `popnews-C-e15.ckpt`）。
- 模型存在 `~/tools/GPT-SoVITS/SoVITS_weights_v2ProPlus/`、`GPT_weights_v2ProPlus/`，`voice.json` 記相對路徑。
- 2026-11-30 實測：2 分 15 秒錄音（32 句）→ SoVITS 57 分鐘、GPT 21 分鐘（CPU i5-6500）。訓練時間約與資料量成正比。

## 目前狀態

- 2026-11-29：抓新聞、Claude 改寫稿子、Remotion 直式範本都已實測可用（render 一支約 3～4 分鐘）。
- 2026-11-30：使用者錄了兩段約 87 秒的樣本；GPT-SoVITS 零樣本配音已接上，93 秒旁白在 CPU 約 3.5 分鐘，音量正規化到峰值 -1 dBFS。使用者試聽後覺得不夠像、「像外國人在唸稿」。
- 2026-11-30：完成第一次微調（`voice_train.py`），斷句改 `cut3`。比較檔在 `output/voice-compare/`（A 零樣本逐標點切／B 零樣本整句／C 微調整句），待使用者試聽；若有效再請使用者把朗讀稿錄完（約 6～8 分鐘）重練一次。語音辨識回聽：「雲林」三版都被聽成別的詞，可能要加發音替換表。YouTube 上傳與每日排程尚未做。
- 2026-12-01：使用者試聽後選 C 版（微調）較像，重錄朗讀稿 14 段（約 9.4 分鐘，切成 105 句、480 秒全部對上稿子），開始第二次微調。新參考音候選 `voice/ref-2.wav`（第一段的「今天的台灣新聞…看看吧。」5 秒）。查證「雲林」唸錯不是文字前端問題（音素 `y vn2 l in2` 正確），發音替換表無效。
- 2026-12-01：第二次微調完成（SoVITS 108 分、GPT 46 分）。比較檔 C～G（`output/voice-compare/`）用語音辨識回聽，字正確率 C 86%／D 83%／E 86%／F 78%／G 89%；採用 G（新模型＋新參考音＋temperature 0.6、top_k 5），「雲林」「來囉」都唸對，剩下的錯多是人名同音字（張嘉郡→張家俊）。使用者表示聲音已經很像。
- 2026-12-01：使用者指出「游淑貞」的「淑」聲調不對 → 查出前端用大陸讀音 shū（台灣 shú），加上台灣讀音表（39 筆讀音、198 個詞取消輕聲）。試聽檔 `output/voice-compare/H-台灣讀音-前／後-*.wav`。目前模型是用大陸讀音標註訓練的，之後重練會改用台灣讀音標註。
- 2026-12-02：用台灣讀音標註重練一次（95 句裡 10 句的標註改變，SoVITS＋GPT 約 3.3 小時）。新舊模型各合成 3 次、語音辨識回聽，字正確率都是 493/528＝93.4%，「淑」兩邊都是 3 次錯 1 次（合成每次結果略有不同，固定 seed 也一樣）；新模型唯一穩定的差別是「只差」3 次都被聽成「只查」。沒有變好，所以維持原本的模型（`config/voice.json` 不變）。新模型改名保留為 `popnews-tw-e15.ckpt`／`popnews-tw_e8_s384.pth`，試聽檔 `output/voice-compare/I-台灣標註重練-*.wav`。`voice_train.py` 訓練前會自動把同名舊權重複製到 `backup-<時間>/`。
- 2026-12-02：使用者試聽後確認 H 版（原模型）較好。接上 YouTube 上傳：建 Google Cloud 專案與 OAuth、`bugaudi.cc/popnews/` 隱私權頁、品牌頻道「台灣新聞一分鐘」，`upload.py` 實測把 11/29 影片以私人狀態上傳成功（https://youtu.be/IBzjYtsVQo8，被認成 Shorts、AI 使用＝是）。每日排程尚未做。
- 2026-12-02：使用者回報 11/29 測試影片沒有聲音 → 查出傳到的是 11/29 配音前 render 的無聲版（`output/2026-11-29.mp4` 只有影像軌；有聲版是 `2026-11-29-voice.mp4`）。`upload.py` 改成上傳前檢查音軌。新增 `run_daily.py` 一次跑完五步，用今天新聞實測 9.3 分鐘完成、私人上傳 https://youtu.be/nFlv3zm2GaY（有聲，平均 -25 dB）。註冊工作排程器「PopNews 每日影片」每天 07:00，手動觸發一次確認可執行（已上傳過的日期全部略過）。之後每天以公開狀態上傳（`config/youtube.json`）。
- 2026-12-02：使用者反映沒有背景音樂、有點乾 → 加上背景音樂（見「背景音樂」段）。
- 2026-12-03：07:00 排程第一次正式執行成功，公開上傳 https://youtu.be/kFMpo7lxpmw（烏克麗麗配樂）。再找 10 首真實樂器 CC0 配樂，使用者試聽後全部採用，共 12 首輪播；試聽檔已刪。開場白改成固定的「HI! Pop News 來囉，今天是…」。repo 公開前做過隱私檢查（帳密、聲音、權重、個資都不在歷史中），README 拿掉頻道擁有者 email 與 GCP 專案 ID。
- 2026-12-04：07:00 排程成功（https://youtu.be/aYbx5_qBXX0）。使用者回報「天氣」唸成「天起」、「WB盃」的「盃」與「第一座」的「第一」不清楚 → 查證前端拼音都正確（`t ian1 q i4`、`b ei1`、`d i4 y i1`），是合成時含糊；同一句重唸 5 次，「氣」的辨識信心 0.29～0.78、「第一座」有 1 次被聽成別的字，所以加上回聽重唸。開場白加星期幾。新聞來源由 3 家增為 7 家並限制每家則數，選稿優先多家報導的事件。
- 2026-12-04：使用者指定來源名單（中天、中視、TVBS、東森、聯合、中時、風傳媒、中廣、飛碟、公視、台視、華視、報導者、年代、壹電視），條件是網站可爬。逐家查 robots.txt 與實際頁面後，加入中天、壹電視、中廣、TVBS、東森；移除自由時報、Newtalk、經濟日報。
- 2026-12-04：使用者要求再加台視與鉅亨網。台視文章編號結尾有一碼英數（先前少抓這碼才誤判成抓不到），改用列表頁抓取；鉅亨網 robots.txt 無 AI 限制，用 RSS。
- 2026-12-04：使用者指定把經濟日報加回（已告知其 robots.txt 禁止 AI 使用），並確認保留中央社、ETtoday、中央廣播電臺、科技新報。共 15 家。
- 2026-12-05：07:00 排程成功。使用者回報「季報」唸成「急報」、「一千零七十九點」的「點」沒唸出來、「共識」唸成「共時」。查證：「識」是讀音表漏收（大陸 shí、台灣 shì），已補，另收攜、儲、諷、績、跡、蹟、崖、椰；「點」是回聽檢查的錯——辨識器寫成「1079点」，比對時被逐字唸成「幺零七九」，8 次裡 5 次唸對的都被扣 3 分，反而選到唸成「元」的那版，已修正整數與「兩／二」的比對；「季報」是合成不穩（8 次只對 2 次），每句重唸上限從 3 次調到 5 次。
- 2026-12-05：做頻道頭像（品牌漸層＋「台灣新聞 1 分鐘」對話框）並在 Studio 發布；設定居住國家為台灣。當時訂閱 2 人、28 天觀看 144 次。
- 2026-12-05：使用者要求每則新聞放照片，條件是不整張使用（最多取原圖三分之二）並標出處。新增 `fetch_images.py`：取來源文章頁的 `og:image`，置中裁成 16:9 且面積不超過原圖 2/3，畫面右下角與說明欄都標出處；找不到照片的那則照舊只有文字卡。已告知使用者裁切不等於沒有著作權風險。
- 2026-12-05：使用者決定不做新聞短片（各家影片幾乎都放在自家 YouTube 頻道，下載重傳違反條款且會被版權比對），改做自製統計圖表。`write_script.py` 的稿子格式多一個選填的 `chart`（2～4 個同單位數字的長條圖），每個數字都要在該則來源的標題或摘要裡找得到阿拉伯數字寫法，對不上整張不用。畫面上圖表和照片共用同一格：兩者都有時前半段照片、後半段圖表。
- 2026-12-05：YouTube 標題開頭固定為「PopNews 年/月/日｜」（例：`PopNews 2026/12/5｜台積電…`，使用者指定）。模型只寫新聞部分，`write_script.py` 的 `video_title()` 會拿掉模型自己加的 PopNews 與日期再統一加上。
- 2026-12-05：使用者反映旁白有雜音感。量測發現訓練用的錄音帶著 60 Hz 電源哼聲（安靜處約 -47 dBFS），模型也學了進去。`tts.py` 的 `dehum()` 在輸出前濾掉 100 Hz 以下與 120／180 Hz，安靜處降到約 -65 dBFS，人聲音量不變。根本解法是在沒有哼聲的環境重錄再訓練（筆電拔掉充電器、麥克風遠離變壓器）。
- 2026-12-06：影片長度盡量一分鐘，硬上限 1 分 30 秒（使用者指定；12/6 早上那支實測 94 秒）。兩道限制：`write_script.py` 的旁白（不含開場）超過 270 字就請模型重寫，最多兩次，還是太長就拿掉最後一則；`run_daily.py` 在 render 前用 `remotion compositions` 量實際長度，超過 90 秒就拿掉最後一則再量，剩兩則還超過就停下不上傳。
- 2026-12-06：為了提高 Shorts 動態的留存，影片第一句改成 hook（模型從當天最吸引人的那則挑一個事實，12～20 字），之後才接固定的招呼語與日期；使用者同意調整原本指定的固定開場。`tts.py` 的招呼語仍用預錄的 `voice/greeting.wav`，前後文字各自合成再接起來。開場段從約 6 秒變成約 12 秒，hook 的字數算在 270 字上限內。
- 2026-12-06：說明欄最後加 hashtag：固定的 `#台灣新聞 #PopNews`（`config/youtube.json` 的 `hashtags`）加上模型給的 2～3 個當天主題詞。原本寫在聲明後面的 `#Shorts` 拿掉了（直式短片本來就會被歸成 Shorts）。
- 2026-12-08：使用者指出字幕與標題排版粗糙（國字數字不好讀、只有一兩個字掉到第二行）。字幕顯示改用阿拉伯數字（`video/src/lib/numerals.ts`；旁白稿仍是國字給語音合成唸，例：「二十三小時」唸法不變、字幕顯示「23小時」），開場報日期那句固定排成「今天是 2026 年 12 月 7 日／星期一」兩行。換行改由程式決定（`video/src/lib/wrap.ts`，用 `Intl.Segmenter` 分詞）：字幕只在詞的邊界換行、最後一行至少 4 個字、兩行時靠左對齊；標題放得下就縮字排成一行（最小 76px），太長才分兩行，在空白或詞的邊界換。拿不準的國字數字（一起、第一次、十分誇張、三四個）不轉。
- 2026-12-08：使用者用 RØDE Wireless GO II 重錄 16 段（`voice/v2/`，不進 git）並另外訓練一組模型（`VOICE_EXP=popnews2`，不蓋掉排程在用的）。試聽後選 H 版（新模型＋活潑參考音 `voice/v2/ref-lively.wav`＋`temperature` 1.0、`top_k` 15），雜音消失；用 12/8 整支稿子實測，回聽全部正確。另做了嚴肅新聞改用沉穩參考音的混用版（J），使用者聽完整支後仍選 H。**每日排程已換成 H 版**（`config/voice.json`），招呼語換成使用者本人錄的第 3 次；12/9 07:00 起的影片用新聲音。有觀眾反映聲音一直偏高昂、聽久會累（量測：使用者本人唸一般新聞約 141 Hz、嚴肅新聞約 122 Hz，H 版各段 148～160 Hz），這點尚未處理。
- 2026-12-08：使用者指出 12/8 影片把「收盤重摔」的「重」唸錯（應唸 zhòng）。查證文字前端給的音素是對的（`zh ong4`），是舊模型發音時唸偏；回聽檢查只比對不含聲調的拼音，抓不到這種錯。新舊聲音的同一句已剪出來給使用者比對（`output/voice-compare/重摔-*.wav`），結果待確認。
- 2026-12-08：依使用者提供的 YouTube 頻道設定教學影片檢查頻道設定（用自動化 Chrome 操作 Studio）。原本頻道說明與頻道關鍵字都是空的、目標觀眾是「每部影片個別設定」；已填入頻道說明、14 個頻道關鍵字，並把頻道設成「不是兒童專屬」，三項都重新載入讀回確認。居住國家原本就是台灣。橫幅圖片還沒有，首頁版面未調整；片尾畫面 Shorts 不能用；預設上傳設定用不到（說明與標籤由 `upload.py` 每天產生）。
- 2026-12-08：做頻道橫幅。先下載 BBC News、Vox、TVBS NEWS、中央社、志祺七七等新聞頻道的橫幅當參考，畫了 10 款（`output/banner/`，`banners.html` 加 `render.py` 輸出 2560×1440，文字都放在正中央 1546×423 的全裝置可視範圍內），使用者選第 4 款（標誌＋「每天 07:00 更新」＋內容分類），已在 Studio 發布並從公開頻道頁確認。
- 2026-12-10：使用者表示 12/9 影片的配樂（_steef 的烏克麗麗）不好、以後不要用，已從 `config/bgm.json` 的輪播清單移除，音檔也依使用者要求刪除。清單變 11 首，依日期輪流的順序跟著改變。
- 2026-12-10：使用者決定加每日晚報（19:00）與週日一週回顧（20:00），方塊圖見 `ARCHITECTURE.md`（新建，晚報與回顧標為進行中）。依使用者指示先把頻道橫幅與頻道說明改成「每天 07:00，19:00 更新」／早晚各一支，已在 Studio 發布並從公開頁確認；晚報程式尚未上線。另查了一批新增新聞來源的候選（含國外媒體對台報導），等使用者挑選。
- 2026-12-10：晚報與一週回顧上線。新增 `config/editions.json`（節目設定）、`pipeline/history.py`（讀前幾集的稿子與新聞清單）；`run_daily.py` 加 `--edition`、`--no-upload`；影片品牌列與開場顯示節目名。實測：晚報完整跑到 render（80.1 秒，試寫的 4 則與早報主題都不重覆；試跑影片留在 `output/晚報試跑-2026-12-10.mp4`，沒有上傳）；一週回顧只實測到寫稿（7 則、2 則有用後續報導更新，依字數估算約 2 分鐘），配音與 render 還沒實跑過，第一次正式執行是 12/13 20:00。`register_task.ps1` 改成一次註冊三個排程，已註冊。code review（low）發現的三個問題已修。
- 2026-12-11：使用者回報早報的「ADR」唸得很怪（回聽紀錄是聽成「AGL」；另試 5 種寫法各 3 次都唸不準，配音模型只學過中文）。使用者要求英文縮寫保留、照美式逐字母唸（前端給的音素本來就是逐字母，問題在模型發音不穩：同一句唸 6 次，ADR 對 3 次、OTP 對 1 次；改用未微調的模型或在字母間加標點都沒有比較好）。做法：回聽檢查開始比對英文字母，有英文的句子最多重唸 12 次、挑字母都對的一版。當天已上傳的影片沒有重做。
- 2026-12-11：聯合早報的標題與摘要改成轉繁體後再存，片尾來源卡與說明欄不再出現簡體（12/10 晚報已上傳的不改）。
- 2026-12-12：使用者指定選稿規則：頻道叫「台灣新聞一分鐘」，要精選和台灣相關的新聞；和台灣有關的事、台灣相關的人物或公司在國外的發言或行為都算台灣新聞。和台灣無關的外國新聞只有重大到會影響整個國際情勢的才能選，每天最多一則（早報、晚報合計；一週回顧那支也最多一則），以往的稿子不追溯。`write_script.py` 的稿子每則多 `taiwan`、`world_impact` 兩欄；晚報看到早報已用掉額度就不再選；有不該選的外國新聞先請模型重寫一次，還是有就直接拿掉。實測：用 12/11 晚報的新聞寫早報，原本會選的「以色列換總理」被判為不夠重大、沒有選；假設早報已用掉額度時晚報 4 則都和台灣相關；一週回顧 7 則只有「聯準會全票升息一碼」被判為重大外國新聞。
- 2026-12-12：英文縮寫改用美式唸法。使用者試聽 GPT-SoVITS 逐字母唸的縮寫（字母間加逗號、改重音都試過）覺得「A 突然上揚」、不自然；查證美式唸法是重音在最後一個字母、前面連著唸。改成 Kokoro 在英文句子中唸縮寫、Seed-VC 轉成使用者音色、剪下縮寫接進中文句子。使用者試聽回饋後加了：挑音高不超出中文音域的候選（「O 突然很大聲很嚇人」）、音量逐段限制、縮寫結尾被剪斷時補淡出並停 0.06 秒（0.12、0.08 秒都太長）、下一個字的開頭放輕（「驗」突然爆出來）。回聽改成多出來的英文字母也算錯（ADR 曾被聽成 ADRF 仍判對）。實測 6 句：ADR、CPI、OTP、ETF、GDP 都採用美式唸法且回聽字母全對，AI 照舊整句合成；第一次轉 4 個新縮寫共 23 分鐘，之後重用；`run_daily.py` 的配音時限從 1 小時放寬到 2 小時。
- 2026-12-10：查證一批新增來源的候選（本地 20 家、國外媒體 24 家，逐家實抓 feed 與 robots.txt），使用者挑 NOWnews 與聯合早報，不收 iThome。聯合早報是新加坡媒體，只收標題和台灣有關的（每次最多 10 則），標題與摘要是簡體、照原文保留，依對方 robots.txt 每篇間隔 10 秒。主流英美媒體（BBC、紐時、華爾街日報、衛報、路透、美聯社）都明文禁止 AI 使用或抓不到，沒收。同日依使用者要求刪掉 `output/` 裡的 8 支測試影片（搬到暫存刪除區）。
