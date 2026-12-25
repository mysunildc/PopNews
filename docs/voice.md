# 配音

配音環境、聲音與模型都在本機，不進 git。

## 環境

- GPT-SoVITS：`~/tools/GPT-SoVITS`（bilibili/GPT-SoVITS commit `6d51ffc`），Python 3.11 venv（uv 建立，CPU 版 PyTorch），另補裝 `resampy`（官方 requirements 漏列）。
- 預訓練模型由官方 HuggingFace `XXXXRT/GPT-SoVITS-Pretrained` 下載。
- FFmpeg 共用程式庫：`~/tools/ffmpeg-8.1-shared`（BtbN autobuild-2026-11-28-13-45，SHA-256 已核對），torchcodec 需要。
- 本機 BIOS 未開 VT-x，Docker Desktop 無法啟動，所以目前是原生安裝；開了 VT-x 後可改成「配音時才啟動 Docker」。
- 英文縮寫用的另一個環境：`~/tools/seed-vc-env/.venv`（Python 3.11，uv 建立）裝 Kokoro 0.9.4（hexgrad，Apache-2.0，美式男聲 `am_michael`）與 Seed-VC 的相依套件；Seed-VC 程式在 `~/tools/seed-vc-src`（Plachtaa/seed-vc，GPL-3.0，已封存，commit `51383efd`），要在它的目錄執行、模型下載到它的 `checkpoints/`。torch 是 2.15（2.6 以上 `torch.load` 預設只載權重），另設 `TORCH_FORCE_WEIGHTS_ONLY_LOAD=1`。`transformers` 因 Seed-VC 固定在 4.46.3 仍有已知漏洞，只在載入不可信模型時有影響。

## 聲音設定（`config/voice.json`）

- 目前用第三次微調的模型 `popnews2`（RØDE Wireless GO II 重錄 16 段訓練）；參考音 `voice/v2/ref-lively.wav`（第 15 段的「你知道嗎？台北今天的氣溫…最高紀錄耶。」6 秒，語氣較活潑）；`temperature` 1.0、`top_k` 15。
- 舊模型 `popnews-e15.ckpt`／`popnews_e8_s384.pth` 與舊參考音 `voice/ref-2.wav` 保留，要換回去只需改 `voice.json`。
- 語速 `speed_factor` 1.1（2026-12-14 使用者聽過 1.0／1.1／1.2 倍試聽後決定，稿子字數不變）。英文縮寫是預先轉好的音檔，仍是原速。
- 斷句預設 `cut3`（只在句號切，整句一起生成，語調較連貫）；可在 `voice.json` 設 `text_split_method` 改回 `cut5`（每個標點都切）。

## 開場招呼語

- 開場由 `write_script.py` 組成：模型寫的 hook（一句 12～20 字的新聞）＋固定的「HI! Pop News 來囉，今天是二零二六年十二月二十五日星期五。」（年份逐字唸），再接各則新聞。
- 配音時「HI! Pop News 來囉」固定用 `voice/greeting.wav`（使用者本人錄的招呼語，取自 `voice/v2/greeting-3.wav`；舊的合成版備份在 `voice/greeting-舊聲音.wav`；都不進 git，格式須為 32 kHz 單聲道），其餘文字每天合成後接上。
- 模型只用中文訓練，英文整句合成不穩。檔案不在時退回整句合成，並用 `SPEAK_AS` 把發音用文字改成「Hi, Pop News!」，字幕照原文。

## 台灣讀音

- GPT-SoVITS 中文前端用大陸讀音（淑 shū、星期 qī、垃圾 lājī）與大陸輕聲習慣（休息 xiū xi）。
- `config/tw_pinyin.json` 是台灣讀音表與「取消輕聲」詞表，由 `pipeline/build_tw_pinyin.py` 到萌典（教育部辭典資料）逐一查證產生；`pipeline/tw_pinyin.py` 在合成（`tts.py`）與訓練文字前處理時套進前端。讀音表裡的詞也會登記進分詞詞典，避免被切開而對不到（例：「倒是」）。
- 要加字詞就改 `build_tw_pinyin.py` 的候選清單後重跑。
- 萌典查不到的口語唸法寫在 `build_tw_pinyin.py` 的 `MANUAL`（例：語助詞「欸」唸ㄟˊ）。
- 感嘆詞「欸」（前後都是標點）的尾音會拉長：`tts.py` 在「欸」前面切開分段合成，把後段開頭那個音的尾段拉長 `EI_HOLD` 倍（預設 2.2，`config/voice.json` 的 `ei_hold` 可改，設 1 關閉）。句尾的語氣詞「…欸。」不處理。

## 回聽重唸

- `tts.py` 逐句合成，每句用 faster-whisper（`voice_check.py`）聽回文字、和稿子比對無聲調拼音；對不上或辨識信心低於 0.5 就重唸，每句最多 5 次（`voice.json` 的 `check_tries`，設 0 關閉），有英文字母的句子最多 12 次、挑字母全對的一版；留分數最好的一版，結果寫在 `work/<日期>/audio/voice-check.json`。
- 擦音檢查（2026-12-23）：ㄙ、ㄒ、ㄘ、ㄑ 開頭的詞附近量不到以 4 kHz 以上為主的氣音，視為擦音糊掉（聽起來是嘶嘶的破音），算半分；捲舌的ㄕ、ㄔ量不準，不檢查。
- 配音一集約 10～20 分鐘（CPU）。
- 限制：比對不含聲調，聲調唸錯只能靠信心偏低間接抓到；模型本來就唸不好的音（例：「拳擊」三次都被聽成別的字）重唸也救不了，要靠補錄再訓練。

## 美國版的英文配音

- 流程（`pipeline/tts_en.py`）：英文語音模型唸稿 → Seed-VC 轉成使用者的音色 → 音量修整 → 後製。設定在 `config/regions/us/region.json` 的 `voice`。
- 誰唸英文由 `engine` 決定。`gemini`（2026-12-26 起）：Gemini 語音模型（`gemini_model`、底聲 `gemini_voice`）照 `gemini_style` 描述的語氣唸，每分鐘約 190 字；使用者說 Kokoro 唸起來像 1950 年代的人，對照試聽四個版本後選這個。沒設 `engine` 就用本機的 Kokoro（每分鐘約 145 字）。
- 免費額度一天只有 10 次（2026-12-26 實測，台灣時間約 16:00 重算），所以整集一次請 Gemini 唸完，再用語音辨識把音檔切回各段（`pipeline/align_en.py`，在 GPT-SoVITS 的環境跑）。試聽或測試也會用掉同一份額度，一天別超過 10 次。
- Gemini 唸不出來（忙線、額度用完）或切不準（聽出來的字太少、交界沒有停頓、長度不合理），整集退回 Kokoro，log 會寫「這一集改用 Kokoro」。
- 送給 Gemini 的只有稿子文字；使用者的聲音不上傳，音色轉換都在本機。
- 要換語氣改 `gemini_style` 的文字；要回到舊做法把 `engine` 拿掉。

## 英文縮寫

- 逐字母唸的縮寫（ADR、OTP、CPI）改用美式唸法再轉成使用者音色（`pipeline/acronym_voice.py`，見 `ARCHITECTURE.md` 的 P10）：Kokoro 在英文句子中唸縮寫、Seed-VC 轉成使用者音色、剪下縮寫接進中文句子。
- 轉好的縮寫存在 `voice/acronyms/<縮寫>/`（使用者的聲音，不進 git），刪掉資料夾就會重轉。保留原本唸法的清單在 `tts.py` 的 `ACRONYM_KEEP`（AI、NATO、NASA 等）。
- 使用者試聽過的候選記在各縮寫的 `meta.json`：`good`（說好的，照列出的順序優先用，最好的放第一個）、`bad`（說有雜音的，不用）；要換掉某個縮寫的唸法，把那一版加進 `bad` 即可。

## 微調聲音（只在補錄音後才需要重練，不是每天跑）

```powershell
$py = "$HOME/tools/GPT-SoVITS/.venv/Scripts/python.exe"
& $py pipeline/voice_train.py prepare   # voice/第N段.wav（沒有就用 sample*.wav）→ 依停頓切句、辨識、對照 voice/朗讀稿.md 換成正確文字
#   核對 work/voice-train/review.tsv（辨識結果 vs 採用文字），必要時直接改 list.txt
& $py pipeline/voice_train.py train     # 官方前處理 + SoVITS 8 輪 + GPT 15 輪，完成後寫入 config/voice.json
```

- 錄音檔名用「第N段.wav」（N 國字或數字皆可，例 `第十四段.wav`、`第11段.wav`），每檔只對照朗讀稿那一段（含標題，唸了標題也對得上）；有分段檔時就不用舊的 `sample*.wav`。
- 可用 `VOICE_DIR` 指定錄音資料夾（例 `VOICE_DIR=voice/v2`），用 `VOICE_EXP` 另存一組模型（例 `popnews2`），不蓋掉排程正在用的。
- 每次都從官方底模重練；含英文字母的句子會略過（中文前端會刪掉英文，跟聲音對不上）。
- `GPT_weights_v2ProPlus/popnews-e15.ckpt` 每次重練會被覆蓋，要保留舊版請先另存（例 `popnews-C-e15.ckpt`）。
- 模型存在 `~/tools/GPT-SoVITS/SoVITS_weights_v2ProPlus/`、`GPT_weights_v2ProPlus/`，`voice.json` 記相對路徑。
- 訓練時間約與資料量成正比：2 分 15 秒錄音（32 句）在 CPU（i5-6500）上 SoVITS 57 分鐘、GPT 21 分鐘。
