# PopNews 短影音範本（Remotion）

每日台灣新聞直式短影音（1080×1920、30fps）。Composition id：`PopNews`，props 由 `--props` 傳入（schema 見 `src/schema.ts`）。

## 目前狀態

- 版型完成：開場（品牌＋日期＋今日目錄）→ 每則新聞（類別標籤、大標題、重點字卡依序進場）→ 結尾（含「本片旁白為 AI 合成語音」）→ 新聞來源卡（自動分頁，每頁完整顯示）。
- 底部字幕：旁白依標點切句，按字數比例平均分配到該段時間（之後有逐字時間戳再改 `src/lib/captions.ts`）。
- 安全區：重要文字都在 x 64–918、y 120–1536 內（右側 15%、底部 20% 留給 YouTube Shorts 介面）。
- 有 `work/<日期>/audio/manifest.json` 時用 GPT-SoVITS 音檔與實際長度；沒有音檔時以每秒 4.3 字估長度（只有預覽用，`upload.py` 不會上傳無聲影片）。背景音樂由 props 的 `bgm` 指定（循環播放、旁白時壓低，見上層 README「背景音樂」）。

## 安裝

```powershell
cd video
pnpm install
```

## 1. 產生 props

```powershell
node scripts/build-props.mjs 2026-11-29
```

- 讀 `../work/<日期>/script.json`，輸出 `props/<日期>.json`。
- 若有 `../work/<日期>/audio/manifest.json` 就一併使用，格式：

  ```json
  { "segments": [ { "file": "intro.wav", "durationSec": 3.21 }, { "file": "story1.wav", "durationSec": 14.0 } ] }
  ```

  順序為 intro、各則 story、outro，段數必須和 script 一致；`file` 相對於 manifest 所在資料夾（或絕對路徑）。
- 其他參數：`--out <路徑>`、`--no-audio`（忽略音檔）、`--script <script.json>`、`--manifest <manifest.json>`。

## 2. Render

```powershell
pnpm exec remotion render PopNews ../output/popnews-2026-11-29.mp4 --props=props/2026-11-29.json
```

擷取單張畫面檢查：

```powershell
pnpm exec remotion still PopNews ../.shots/frame.png --props=props/2026-11-29.json --frame=500
```

預覽（Studio）：`pnpm run dev`（Studio 內的預設 props 只是版型示範）。

本機不需要另外安裝 ffmpeg，Remotion 自帶的 compositor 就能輸出 mp4。

## 音檔放哪

- Remotion 只能用 `staticFile()` 讀 `public/` 底下的檔案（或 http 網址），所以 `build-props.mjs` 會把 manifest 列的音檔**複製**到 `public/audio/<日期>/`（每次先清空該日期資料夾），props 裡的 `audioSrc` 寫成 `audio/<日期>/<序號>-<檔名>`。
- 原始音檔仍以 `work/<日期>/audio/` 為準；`public/audio/` 與 `props/` 都是產生物，已列入 `.gitignore`。
- 有音檔時段落長度＝音檔秒數（manifest 的 `durationSec`）＋0.5 秒尾端留白。

## 檔案結構

- `src/Root.tsx`：註冊 `PopNews` composition（zod schema、`calculateMetadata` 依 props 算片長）。
- `src/PopNewsVideo.tsx`：主時間軸（`Series`：各段落 → 來源卡），每段掛旁白 `<Audio>` 與字幕。
- `src/scenes/`：`IntroScene`、`StoryScene`、`OutroScene`、`SourcesScene`。
- `src/components/`：背景、品牌列、字幕、類別圖示（手寫 SVG）、進場動畫、中文片語換行。
- `src/lib/`：`theme.ts`（字型、配色、安全區）、`captions.ts`（切句與字幕時間）、`timing.ts`（段落長度、來源卡分頁）。
- `scripts/build-props.mjs`：script.json → props。
