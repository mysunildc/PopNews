# 美國版正式上線與多地區架構（設計）

所屬方塊：F7 美國版（F7.1～F7.3）；系統圖 P1 抓新聞、P2 讀寫工作資料、P3 寫稿、P5 配音、P6 上傳、P8 字幕、P13 排程分派、P14 地區設定、V1／V2 影片、X8 Google Gemini API（見 ARCHITECTURE.md，2026-12-20 使用者審核通過）。

## 要做到什麼

- 美國頻道「US One Minute」每天兩支（美東 07:00、19:00）、每週日 21:00 一支回顧，**整點公開**。
- 台灣版照舊（同一台電腦、同一套程式），不能被美國版拖慢或改到。
- 以後再加地區，只要加一個設定資料夾。

不做：美國版的網頁（F6.3，之後再做）；英文以外的語言。

## 做法

1. **地區設定（P14）**：環境變數 `POPNEWS_REGION`（預設 `tw`）。台灣版的設定、工作資料、輸出都留在原位；其他地區用 `config/regions/<地區>/`（region.json、editions.json、sources.json、rules.md、youtube.json）、`work/<地區>/<代號>/`、`output/<地區>/`，影片參數與素材檔名加上 `<地區>-` 前綴。`run_daily.py --region us` 會設好環境變數，各步驟（含 node 的腳本）都讀它。
2. **排程分派（P13）**：工作排程器每 10 分鐘跑 `pipeline/dispatch.py`。它依各地區的當地時間（含日光節約時間）算出每一集的公開時刻，往前推「所需時間＋10 分鐘」當開工時間（早報、晚報是公開前 40 分鐘）；台灣版的時段會在這一集進行中才開始的就再往前挪，早就開始的不挪，到時間等台灣版實際做完就開工（使用者 2026-12-20：開工要貼近公開時間）。台灣版優先、一次只做一集。到開工時間就執行 `run_daily.py <代號> --region us --publish-at <時刻>`。台灣版正在跑就等；錯過的時段在 `makeup_hours` 內補做（直接公開）；同一集最多試 2 次。
3. **整點公開（P6）**：`upload.py --publish-at`：以私人上傳並設定 `status.publishAt`，YouTube 到點自動公開；時間已過或不到 3 分鐘就直接公開。其他地區上傳前先核對授權檔對應的頻道 ID。
4. **英文流程**：`fetch_rss.py`（29 個 RSS）→ `write_script_en.py` → `fetch_images.py` → `tts_en.py`（Kokoro → Seed-VC 本人音色 → 修整音量）→ `voice_check_en.py`（Whisper 回聽，漏字太多就失敗）→ render → 上傳 → 字幕。
5. **寫稿（P3）**：Claude 讀得到的來源由 Claude 選題寫稿；robots.txt 擋 Claude 但開放 Google AI 的 5 家只交給 Gemini：先做成「主題雷達」（不含內文）給 Claude 參考排名，Claude 選中雷達才有的主題時留空，由 Gemini 依那幾家的標題與摘要寫並自我複查；來源標 `via: google`，說明欄寫「summarized by Google AI」。Gemini 任何一步失敗，就只用 Claude 讀得到的來源重寫。

## 考慮過的其他做法

- **每個地區各自註冊排程**：美東時間換算成台灣時間會隨日光節約時間變動，而且會和台灣版撞在同一時段；改由分派程式統一安排。
- **做好立刻公開**：做完的時刻不固定，沒辦法整點上線；改用 YouTube 的定時公開。
- **整份稿都交給 Gemini**：試寫比較後 Claude 的選題與字數控制較穩，Gemini 只處理 Claude 不能讀的來源。

## 驗證

- `python -m pytest tests -q`：分派的時段換算、避開忙碌時段、等待與補做；英文寫稿的來源歸屬與各項檢查。
- 台灣版回歸：同一份稿子新舊程式產生的影片參數相同、說明欄逐字相同。
- 美國版整集實測（`--no-upload`）到算圖完成；第一集正式上傳後讀回 YouTube 的狀態（私人＋publishAt）。
