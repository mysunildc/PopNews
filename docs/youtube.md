# YouTube 上傳設定

- 頻道：「台灣新聞一分鐘」（品牌帳戶，頻道 ID `UCZ6oedrqScBQtodC7jxlwPg`）。名稱「PopNews」建立時被 YouTube 拒絕。
- Google Cloud 專案 `PopNews`，OAuth 用戶端 `popnews-uploader`（電腦版），同意畫面已發布正式版（未驗證，會出現「未經驗證」警告，自用不影響）。首頁與隱私權政策放在 `https://bugaudi.cc/popnews/`。OAuth 憑證只存在本機 `secrets/`。
- `secrets/client_secret.json`、`secrets/token.json` 不進 git。token 失效（例如在 Google 帳戶移除授權）時重跑 `python pipeline/upload.py auth`，用頻道擁有者的 Google 帳號登入、選「台灣新聞一分鐘」頻道同意。
- 每部影片設 `containsSyntheticMedia=true`（Studio 的「AI 使用」顯示「是」）、非兒童專屬、類別「新聞與政治」。上傳完把影片 ID 寫進 `work/<日期>/upload.json`，重跑不會重複上傳。公開狀態看 `config/youtube.json`。
- `upload.py` 上傳前會用 ffprobe 檢查影片有沒有音軌，沒有就不傳。
- 配額：videos.insert 每天 100 次（2026-12-02 查官方文件），早晚報加一週回顧每天最多 3 支，足夠。其他呼叫共用每天 10,000 單位（太平洋時間午夜、台灣下午 4 點重算）：captions.insert 一次 400、videos.update 一次 50（2026-12-20 查官方配額表）。
- CC 字幕：`pipeline/captions.py` 用管理用授權上傳，語言 `zh-Hant`，字幕軌 ID 記在 `work/<代號>/captions.json`。起因是 YouTube 自動產生的字幕把中文旁白標成英文（12/19 晚報），有的影片則完全沒有字幕軌。
- 頻道功能：已完成手機驗證，「中階功能」已啟用（自訂縮圖、超過 15 分鐘的影片、直播）。說明欄網址是否已變成可點的連結還沒確認。「進階功能」仍是「符合資格」，要另外通過進階驗證才會啟用。
- 頻道設定用自動化 Chrome（已登入頻道擁有者帳號，`--remote-debugging-port=9222`）加 Playwright `connect_over_cdp` 操作 YouTube Studio；YouTube Data API 不能換頭像。
- 營利（YouTube 合作夥伴計畫）門檻：1,000 位訂閱，加上 365 天內 4,000 小時觀看或 90 天內 1,000 萬次 Shorts 觀看（2026-12-05 讀 Studio 營利頁）。居住國家已設為台灣、已開啟「符合資格時通知」。達標後還要過營利政策審查：照同一範本大量產生、只唸 AI 稿子的內容，以及大量使用別人的照片影片，都可能被判定不符。
