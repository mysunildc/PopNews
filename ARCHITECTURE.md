# PopNews 功能方塊圖

- **一、功能圖**：照「會自己跑的節目」和「手動執行的工具」分區，一個方塊是一項功能。要加功能、改功能時看這張。
- **二、系統圖**：照程式的組成分區，一個方塊是一塊程式。想知道功能背後怎麼運作時看這張。
- 最後更新：2026-12-19
- 怎麼看：VSCode 開啟後按 `Ctrl+Shift+V` 預覽。
- 顏色：綠＝已上線；黃＝審核通過、正在做；灰虛線＝規劃中；**紅粗框＝本次變動、等審核**；藍＝外部服務。

## 一、功能圖

```mermaid
%%{init: {"themeCSS": ".flowchart-link{stroke:#ff9800 !important;stroke-width:2.5px !important} .marker{fill:#ff9800 !important;stroke:#ff9800 !important}"}}%%
flowchart TB
    APP(["PopNews 台灣新聞一分鐘"])

    F1[["F1 每日早報<br/>每天 07:00"]]
    F1_1["F1.1<br/>抓過去 24 小時新聞"]
    F1_2["F1.2<br/>挑 4 則改寫成旁白<br/>避開前一晚晚報"]
    F1_3["F1.3<br/>每則配一張照片"]
    F1_4["F1.4<br/>用本人聲音配音<br/>英文縮寫美式唸法"]
    F1_5["F1.5<br/>做成一分鐘直式影片"]
    F1_6["F1.6<br/>上傳 YouTube"]
    F1 --- F1_1 --- F1_2 --- F1_3 --- F1_4 --- F1_5 --- F1_6

    F2[["F2 每日晚報<br/>每天 19:00"]]
    F2_1["F2.1<br/>抓早報之後的新聞"]
    F2_2["F2.2<br/>選題避開早報<br/>最多 1 則重覆"]
    F2_3["F2.3<br/>配照片、配音、<br/>做影片、上傳"]
    F2 --- F2_1 --- F2_2 --- F2_3

    F3[["F3 一週回顧<br/>週日 20:00"]]
    F3_1["F3.1<br/>從本週各集挑 7 則"]
    F3_2["F3.2<br/>查後續發展<br/>更新內容"]
    F3_3["F3.3<br/>做成兩分鐘影片<br/>上限 3 分鐘"]
    F3_4["F3.4<br/>上傳 YouTube"]
    F3 --- F3_1 --- F3_2 --- F3_3 --- F3_4

    F4[["F4 聲音工具<br/>手動執行"]]
    F4_1["F4.1<br/>用錄音訓練聲音模型"]
    F4_2["F4.2<br/>回聽檢查唸錯重唸"]
    F4_3["F4.3<br/>台灣讀音對照表"]
    F4 --- F4_1 --- F4_2 --- F4_3

    F5[["F5 設定工具<br/>手動執行"]]
    F5_1["F5.1<br/>註冊排程"]
    F5_2["F5.2<br/>YouTube 授權登入"]
    F5 --- F5_1 --- F5_2

    F6[["F6 新聞網站<br/>bugaudi.cc/popnews"]]
    F6_1["F6.1<br/>每集一頁<br/>文字、來源、影片"]
    F6_2["F6.2<br/>首頁列出各集<br/>最新在上"]
    F6 --- F6_1 --- F6_2

    APP --> F1
    APP --> F2
    APP --> F3
    APP --> F4
    APP --> F5
    APP --> F6

    classDef group fill:#37474f,stroke:#263238,color:#fff
    classDef done fill:#d9f2d9,stroke:#2e7d32,color:#000
    classDef wip fill:#fff3c4,stroke:#b58900,color:#000
    classDef planned fill:#eeeeee,stroke:#888,color:#000,stroke-dasharray:5 5
    classDef changed fill:#ffe0e0,stroke:#c62828,color:#000,stroke-width:3px
    classDef ext fill:#e3ecf7,stroke:#4a6fa5,color:#000
    class F1,F2,F3,F4,F5,F6 group
    class F1_1,F1_2,F1_3,F1_4,F1_5,F1_6,F4_1,F4_2,F4_3,F5_2 done
    class F2_1,F2_2,F2_3,F3_1,F3_2,F3_3,F3_4,F5_1 done
    class F6_1,F6_2 done
```

### 功能清單

| 代號 | 功能 | 使用者能做什麼 | 靠哪些系統方塊 | 狀態 |
|---|---|---|---|---|
| F1.1 | 抓過去 24 小時新聞 | 每天早上自動收集 15 家媒體的標題與摘要 | P2、X1 | 已上線 |
| F1.2 | 挑 4 則改寫成旁白 | 得到一份口語、約一分鐘的旁白稿；開場只唸一句重點就進第一則（不唸招呼語和日期），標題重點在前、「｜台灣新聞一分鐘 月/日 早報」在後；和前一晚晚報同主題的最多 1 則，有後續發展的不算 | P3、P8、P9、X2 | 已上線 |
| F1.3 | 每則配一張照片 | 每則新聞有一張來源報導的照片 | P4、X1 | 已上線 |
| F1.4 | 用本人聲音配音 | 旁白用使用者的聲音唸出來。本次加：ADR、OTP 這類逐字母唸的英文縮寫改用美式唸法（重音在最後一個字母），再轉成使用者的音色接回句子；AI 這種原本就唸得好的照舊 | P5、P10、X3、X6、D3 | 已上線 |
| F1.5 | 做成一分鐘直式影片 | 得到 1080×1920 的影片（上限 90 秒），含字幕、配樂、來源卡 | V1、V2、D4 | 已上線 |
| F1.6 | 上傳 YouTube | 影片自動公開到頻道，說明欄列來源 | P6、X4 | 已上線 |
| F2.1 | 抓早報之後的新聞 | 晚報只看當天 07:00 之後的新聞 | P2、P8、X1 | 已上線 |
| F2.2 | 選題避開早報 | 晚報和當天早報的主題最多 1 則重覆，重覆時盡量用不同來源；有後續新發展的不算重覆 | P3、P8、P9、X2 | 已上線 |
| F2.3 | 配照片、配音、做影片、上傳 | 晚上 7 點多一支晚報，流程與早報相同 | P4、P5、P6、V1、V2 | 已上線 |
| F3.1 | 從本週各集挑 7 則 | 週日得到本週（週一到週日）最重要的 7 則 | P3、P8、P9、X2 | 已上線 |
| F3.2 | 查後續發展、更新內容 | 回顧裡的每則新聞講的是最新進展，不是當天的舊說法 | P3、P9、X2 | 已上線 |
| F3.3 | 做成兩分鐘影片 | 目標 2 分鐘，硬上限 3 分鐘，超過就拿掉最後一則 | P1、P8、V1、V2 | 已上線 |
| F3.4 | 上傳 YouTube | 週日晚上 8 點多一支回顧 | P6、X4 | 已上線 |
| F4.1 | 用錄音訓練聲音模型 | 換一批錄音就能重訓一組聲音，不蓋掉排程在用的 | P7、X3、D3 | 已上線 |
| F4.2 | 回聽檢查唸錯重唸 | 合成的每一句都用語音辨識回聽，唸錯就重唸 | P5、X3 | 已上線 |
| F4.3 | 台灣讀音對照表 | 「垃圾」「和」等字照台灣讀音唸 | P5、D2 | 已上線 |
| F5.1 | 註冊排程 | 一個指令建立或更新排程；本次要從 1 個時段變成 3 個 | X5 | 已上線 |
| F5.2 | YouTube 授權登入 | token 失效時重新登入授權 | P6、X4 | 已上線 |
| F6.1 | 每集一頁 | 每集上傳完，bugaudi.cc/popnews/<日期>/ 自動多一頁：各則新聞的文字稿、來源連結、內嵌的 YouTube 影片、AI 配音說明；Google 搜得到 | P11、X7 | 已上線 |
| F6.2 | 首頁列出各集 | bugaudi.cc/popnews/ 列出所有集數（最新在上），保留原本 Google OAuth 需要的頻道介紹與隱私權政策連結 | P11、X7 | 已上線 |

## 二、系統圖

```mermaid
%%{init: {"themeCSS": ".flowchart-link{stroke:#ff9800 !important;stroke-width:2.5px !important} .marker{fill:#ff9800 !important;stroke:#ff9800 !important}"}}%%
flowchart TB
    X5["X5 Windows 工作排程器<br/>07:00／19:00／週日 20:00"]

    subgraph PIPE["pipeline（Python）"]
        P1["P1 排程入口<br/>依序跑各步驟、控制長度"]
        P8["P8 節目設定<br/>早報／晚報／一週回顧"]
        P9["P9 已播紀錄<br/>讀前幾集的稿子與新聞"]
        P2["P2 抓新聞"]
        P3["P3 寫稿"]
        P4["P4 找照片"]
        P5["P5 配音與回聽檢查"]
        P6["P6 上傳"]
        P7["P7 聲音訓練"]
        P10["P10 英文縮寫配音<br/>美式唸法轉本人音色"]
        P11["P11 網站發布<br/>每集轉成網頁資料"]
    end

    subgraph VID["video（Remotion）"]
        V1["V1 產生影片資料<br/>長度、配樂、照片"]
        V2["V2 影片範本<br/>場景、字幕、來源卡"]
    end

    subgraph DATA["本機資料"]
        D1[("D1 每集工作檔<br/>work/")]
        D2[("D2 設定<br/>config/")]
        D3[("D3 聲音與模型<br/>voice/")]
        D4[("D4 成品影片<br/>output/")]
    end

    X1["X1 新聞媒體網站"]
    X2["X2 Claude CLI"]
    X3["X3 GPT-SoVITS"]
    X4["X4 YouTube Data API"]
    X6["X6 Kokoro＋Seed-VC<br/>英文 TTS、聲音轉換"]
    X7["X7 bugaudi.cc<br/>Astro＋Vercel"]

    X5 -->|"指定節目"| P1
    P8 -->|"時段、則數、長度"| P1
    P1 --> P2 --> P3 --> P4 --> P5
    P5 --> V1 --> V2 --> P6
    P9 -->|"上一集主題／本週各集"| P3
    D1 --> P9
    P2 <--> X1
    P4 <--> X1
    P3 <--> X2
    P5 <--> X3
    P5 -->|"逐字母縮寫"| P10
    P10 <--> X6
    D3 -->|"參考錄音"| P10
    P7 <--> X3
    P6 --> X4
    P7 --> D3
    D3 --> P5
    D2 --> PIPE
    PIPE <--> D1
    V2 --> D4
    P6 -->|"影片網址"| P11
    P11 -->|"git push"| X7

    classDef group fill:#37474f,stroke:#263238,color:#fff
    classDef done fill:#d9f2d9,stroke:#2e7d32,color:#000
    classDef wip fill:#fff3c4,stroke:#b58900,color:#000
    classDef planned fill:#eeeeee,stroke:#888,color:#000,stroke-dasharray:5 5
    classDef changed fill:#ffe0e0,stroke:#c62828,color:#000,stroke-width:3px
    classDef ext fill:#e3ecf7,stroke:#4a6fa5,color:#000
    class P4,P5,P7,V1,V2,D2,D3,D4 done
    class P1,P2,P3,P6,P8,P9,P10,D1 done
    class X1,X2,X3,X4,X5,X6,X7 ext
    class P11 done
```

外部服務：X1 各家媒體的 RSS／新聞 sitemap／文章頁；X2 本機已登入的 `claude` CLI（走訂閱額度）；X3 本機的 GPT-SoVITS；X4 YouTube 上傳；X5 Windows 工作排程器（本次從 1 個觸發時間變成 3 個）；X6 本機的 Kokoro（美式英文 TTS）與 Seed-VC（聲音轉換），裝在 `~/tools/seed-vc-env` 獨立的 Python 環境，由 P10 以子程序呼叫。X7 使用者的個人網站 bugaudi.cc（另一個 repo：Astro 靜態網站，push 到 GitHub 後 Vercel 自動部署），PopNews 只寫它的 `/popnews/` 子目錄。

### 系統方塊清單

| 代號 | 方塊 | 負責什麼 | 主要位置 | 狀態 |
|---|---|---|---|---|
| P1 | 排程入口 | 依序跑各步驟、失敗可接續；影片超過上限就拿掉最後一則。本次改成可指定節目 | `pipeline/run_daily.py` | 已上線 |
| P2 | 抓新聞 | 抓各家媒體的標題、摘要、連結、時間。本次加「只抓某個時間之後」 | `pipeline/fetch_news.py` | 已上線 |
| P3 | 寫稿 | 請 Claude 挑新聞、改寫成旁白，檢查字數與來源；以台灣相關新聞為主，和台灣無關的外國新聞須重大、每天最多一則。晚報避重、週回顧選 7 則並更新後續 | `pipeline/write_script.py`、`config/style.md` | 已上線 |
| P4 | 找照片 | 從來源文章頁取一張照片並裁切 | `pipeline/fetch_images.py` | 已上線 |
| P5 | 配音與回聽檢查 | 合成每段旁白、回聽比對、唸錯重唸、台灣讀音修正 | `pipeline/tts.py`、`voice_check.py`、`tw_pinyin.py` | 已上線 |
| P6 | 上傳 | 上傳影片、寫說明欄與標籤、避免重複上傳。本次依節目換標題與說明 | `pipeline/upload.py` | 已上線 |
| P7 | 聲音訓練 | 用錄音訓練 GPT-SoVITS 模型 | `pipeline/voice_train.py` | 已上線 |
| P10 | 英文縮寫配音 | 新方塊。旁白有逐字母唸的縮寫時：Kokoro 用三種英文句子唸、Seed-VC 轉成使用者音色（每個縮寫 6 個候選，約 6 分鐘，一次最多轉 4 個），存在 `voice/acronyms/` 之後重用。P5 合成前後的中文，挑音高最穩、不超出中文音域的候選，限制音量；結尾被剪斷就補淡出、停 0.06 秒並把下一個字的開頭放輕；回聽字母全對才採用，否則退回原本整句合成 | `pipeline/acronym_voice.py`（新）、`pipeline/tts.py` | 已上線 |
| P8 | 節目設定 | 新方塊。三個節目各自的抓新聞時段、則數、長度目標與上限、標題與開場白 | `config/editions.json`（新） | 已上線 |
| P9 | 已播紀錄 | 讀上一集的稿子（晚報讀當天早報、早報讀前一晚晚報，給避重用）、讀本週各集的稿子與每天的新聞清單（給週回顧選材、找後續） | `pipeline/history.py` | 已上線 |
| P11 | 網站發布 | 新方塊。上傳完把這集的稿子、來源、YouTube 網址寫成 bugaudi.cc 專案裡的一個 JSON，commit＋push；失敗只記 log，不影響上傳，下一集會補送。第一次會把已上傳的各集補齊。YouTube 說明欄也會附上這一集的網站連結；說明欄還沒有連結的舊影片（或後來才改公開的）由這裡用管理用授權補上 | `pipeline/publish_site.py`、`config/site.json`；bugaudi.cc 的 `src/data/popnews/`、`src/pages/popnews/`、`src/lib/popnews.ts` | 已上線 |
| V1 | 產生影片資料 | 算每段長度、選配樂、複製音檔與照片 | `video/scripts/build-props.mjs` | 已上線 |
| V2 | 影片範本 | 開場、新聞、來源卡、片尾各場景，字幕與排版 | `video/src/` | 已上線 |
| D1 | 每集工作檔 | 每集的新聞清單、稿子、音檔、上傳紀錄。本次晚報與週回顧各用自己的資料夾（`work/<日期>-pm/`、`work/<日期>-week/`），早報維持 `work/<日期>/` | `work/` | 已上線 |
| D2 | 設定 | 風格、聲音、配樂、YouTube、讀音表 | `config/` | 已上線 |
| D3 | 聲音與模型 | 錄音、參考音、模型權重（不進 git） | `voice/` | 已上線 |
| D4 | 成品影片 | 每集的 mp4 | `output/` | 已上線 |

## 相關文件

- `README.md`：功能、重點、怎麼跑、目前狀態。
- `docs/`：新聞來源、配音環境、YouTube 上傳、背景音樂的詳細說明。
- `工作紀錄/`：每次工作的過程、使用者的決定與試聽結果（一天一個檔）。
- `video/README.md`：影片 render 方式。
- `config/style.md`：旁白的寫作風格。
