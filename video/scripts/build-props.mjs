#!/usr/bin/env node
// 把 pipeline 產出的 work/<日期>/script.json（＋可選的音檔 manifest）轉成 Remotion `PopNews` 的 props JSON。
//
// 用法：
//   node scripts/build-props.mjs <日期>                     例：node scripts/build-props.mjs 2026-11-29
//   node scripts/build-props.mjs <日期> --out props/x.json  指定輸出路徑
//   node scripts/build-props.mjs <日期> --no-audio          忽略音檔，一律用字數估長度
//   node scripts/build-props.mjs <日期> --no-bgm            不加背景音樂
//   node scripts/build-props.mjs --script <script.json> [--manifest <manifest.json>] [--out <props.json>]
//
// 音檔 manifest 格式（work/<日期>/audio/manifest.json）：
//   { "segments": [ { "file": "00-intro.wav", "durationSec": 3.21 }, ... ] }
//   順序：intro、各則 story、outro；file 是相對於 manifest 所在資料夾的路徑（也可給絕對路徑）。
// 有音檔時會把檔案複製到 video/public/audio/<日期>/，props 裡的 audioSrc 為 "audio/<日期>/<檔名>"，
// 元件用 staticFile() 讀取。
//
// 新聞照片：work/<日期>/images.json（pipeline/fetch_images.py 產生）有哪幾則就放哪幾則，
// 檔案複製到 video/public/images/<日期>/；--no-images 可關閉。
//
// 地區：環境變數 POPNEWS_REGION（沒設就是 tw）。其他地區的工作檔在 work/<地區>/<代號>/、節目設定在
// config/regions/<地區>/editions.json，輸出的 props 與 public 底下的資料夾名稱前面加「<地區>-」，並帶上語言。
//
// 背景音樂：config/bgm.json 的 tracks 依日期輪流選一首（檔案放在 video/public/bgm/），沒有設定檔或清單是空的就不加。

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const VIDEO_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const REPO_DIR = path.resolve(VIDEO_DIR, "..");
const REGION = process.env.POPNEWS_REGION || "tw";
const REGION_DIR = path.join(REPO_DIR, "config", "regions", REGION);
const WORK_DIR = REGION === "tw" ? path.join(REPO_DIR, "work") : path.join(REPO_DIR, "work", REGION);
const mediaKey = (key) => (REGION === "tw" ? key : `${REGION}-${key}`);
const CHARS_PER_SEC = 4.3; // 沒有音檔時的估算語速（每秒中文字數）
const MIN_SEGMENT_SEC = 1.5;

const fail = (msg) => {
  console.error(`[build-props] 錯誤：${msg}`);
  process.exit(1);
};

// ---- 解析參數 ----
const args = process.argv.slice(2);
const opts = { date: null, script: null, manifest: null, out: null, noAudio: false, noBgm: false, noImages: false };
for (let i = 0; i < args.length; i++) {
  const a = args[i];
  if (a === "--script") opts.script = args[++i];
  else if (a === "--manifest") opts.manifest = args[++i];
  else if (a === "--out") opts.out = args[++i];
  else if (a === "--no-audio") opts.noAudio = true;
  else if (a === "--no-bgm") opts.noBgm = true;
  else if (a === "--no-images") opts.noImages = true;
  else if (/^\d{4}-\d{2}-\d{2}(-[a-z]+)?$/.test(a)) opts.date = a; // 執行代號：早報＝日期，晚報、一週回顧多 -pm／-week
  else fail(`看不懂的參數：${a}`);
}
if (!opts.date && !opts.script) fail("請給日期（YYYY-MM-DD）或 --script <路徑>");

const scriptPath = path.resolve(
  opts.script ?? path.join(WORK_DIR, opts.date, "script.json"),
);
if (!fs.existsSync(scriptPath)) fail(`找不到 script.json：${scriptPath}`);
const script = JSON.parse(fs.readFileSync(scriptPath, "utf8"));

// key 是執行代號（工作檔、音檔、照片、props 的資料夾／檔名都用它）；date 是畫面上顯示的日期
const editions = JSON.parse(
  fs.readFileSync(REGION === "tw" ? path.join(REPO_DIR, "config", "editions.json") : path.join(REGION_DIR, "editions.json"), "utf8"),
);
const regionCfg = JSON.parse(fs.readFileSync(path.join(REGION_DIR, "region.json"), "utf8"));
if (!opts.date && !script.date) fail("script.json 沒有 date 欄位，請用參數指定日期");
// 只給 --script 時，從稿子的日期與節目組出代號（稿子的 date 是純日期，節目另存在 edition）
const key = opts.date ?? script.date + (editions[script.edition ?? "am"]?.suffix ?? "");
const date = key.slice(0, 10);
const edition = Object.values(editions).find((e) => e.suffix === key.slice(10));
if (!edition) fail(`看不懂的執行代號：${key}`);

// ---- 字數估長度（只算文字與數字，不算標點空白；與 src/lib/captions.ts 一致）----
const spokenLength = (text) => (text.match(/[\p{L}\p{N}]/gu) ?? []).length;
const estimateSec = (text) =>
  Math.max(MIN_SEGMENT_SEC, Math.round((spokenLength(text) / CHARS_PER_SEC) * 100) / 100);

// ---- 組段落 ----
const stories = script.stories ?? [];
const segments = [
  { kind: "intro", narration: script.intro ?? "" },
  ...stories.map((s) => ({
    kind: "story",
    headline: s.headline,
    category: s.category,
    keyPoints: s.key_points ?? [],
    ...(s.chart ? { chart: s.chart } : {}),
    narration: s.narration ?? "",
  })),
  { kind: "outro", narration: script.outro ?? "" },
];

// ---- 音檔 manifest（可選）----
const manifestPath = opts.noAudio
  ? null
  : path.resolve(
      opts.manifest ?? path.join(path.dirname(scriptPath), "audio", "manifest.json"),
    );
let audioUsed = false;
if (manifestPath && fs.existsSync(manifestPath)) {
  const manifest = JSON.parse(fs.readFileSync(manifestPath, "utf8"));
  const list = manifest.segments ?? [];
  if (list.length !== segments.length) {
    fail(
      `manifest 有 ${list.length} 段，但 script 需要 ${segments.length} 段（intro＋${stories.length} 則＋outro）`,
    );
  }
  // 先檢查整份 manifest，全部通過才動到 public/audio/<日期>/，避免留下複製一半的資料夾
  const plan = list.map((item, i) => {
    if (!item.file) fail(`manifest 第 ${i + 1} 段缺 file`);
    if (!(typeof item.durationSec === "number" && item.durationSec > 0)) {
      fail(`manifest 第 ${i + 1} 段的 durationSec 必須是正數`);
    }
    const src = path.resolve(path.dirname(manifestPath), item.file);
    if (!fs.existsSync(src)) fail(`找不到音檔：${src}`);
    return { src, name: `${String(i).padStart(2, "0")}-${path.basename(src)}`, durationSec: item.durationSec };
  });
  // 複製到 public/audio/<日期>/（先清掉舊的，避免殘留）
  const destDir = path.join(VIDEO_DIR, "public", "audio", mediaKey(key));
  fs.rmSync(destDir, { recursive: true, force: true });
  fs.mkdirSync(destDir, { recursive: true });
  plan.forEach(({ src, name, durationSec }, i) => {
    fs.copyFileSync(src, path.join(destDir, name));
    segments[i].audioSrc = `audio/${mediaKey(key)}/${name}`;
    segments[i].durationSec = durationSec;
  });
  audioUsed = true;
}
for (const seg of segments) {
  if (seg.durationSec === undefined) seg.durationSec = estimateSec(seg.narration);
}

// ---- 新聞照片（可選）----
const imagesPath = path.join(path.dirname(scriptPath), "images.json");
let imageCount = 0;
if (!opts.noImages && fs.existsSync(imagesPath)) {
  const images = JSON.parse(fs.readFileSync(imagesPath, "utf8"));
  const destDir = path.join(VIDEO_DIR, "public", "images", mediaKey(key));
  fs.rmSync(destDir, { recursive: true, force: true });
  stories.forEach((_, i) => {
    const img = images[`story${i + 1}`];
    if (!img?.file) return;
    const src = path.resolve(path.dirname(imagesPath), img.file);
    if (!fs.existsSync(src)) return;
    fs.mkdirSync(destDir, { recursive: true });
    fs.copyFileSync(src, path.join(destDir, path.basename(src)));
    const seg = segments[i + 1]; // segments[0] 是開場
    seg.imageSrc = `images/${mediaKey(key)}/${path.basename(src)}`;
    seg.imageCredit = img.outlet;
    imageCount++;
  });
}

// ---- 來源：依新聞順序彙整，去除完全重複的 outlet＋title ----
const seen = new Set();
const sources = [];
for (const s of stories) {
  for (const src of s.sources ?? []) {
    const key = `${src.outlet}\u0000${src.title}`;
    if (seen.has(key)) continue;
    seen.add(key);
    sources.push({ outlet: src.outlet, title: src.title });
  }
}

// ---- 背景音樂：依日期輪流（同一天重跑會選到同一首）----
let bgm;
const bgmConfigPath = path.join(REPO_DIR, "config", "bgm.json");
if (!opts.noBgm && fs.existsSync(bgmConfigPath)) {
  const cfg = JSON.parse(fs.readFileSync(bgmConfigPath, "utf8"));
  const tracks = cfg.tracks ?? [];
  if (tracks.length > 0) {
    const dayNumber = Math.floor(Date.parse(`${date}T00:00:00Z`) / 86400000);
    const track = tracks[(dayNumber + (edition.bgm_offset ?? 0)) % tracks.length]; // 同一天的早報、晚報不要同一首
    const file = path.join(VIDEO_DIR, "public", "bgm", track.file);
    if (!fs.existsSync(file)) fail(`找不到背景音樂：${file}`);
    // 地區的旁白響度和台灣版不同時（美國版小 3 dB），背景音樂跟著調，兩者的比例才一樣
    const gain = 10 ** ((regionCfg.bgm_gain_db ?? 0) / 20);
    bgm = {
      src: `bgm/${track.file}`,
      volume: Math.round(cfg.volume * gain * 10000) / 10000,
      sourcesVolume: Math.round(cfg.sources_volume * gain * 10000) / 10000,
      ...(track.credit ? { credit: track.credit } : {}),
    };
  }
}

const props = {
  date,
  ...(regionCfg.lang && regionCfg.lang !== "zh" ? { lang: regionCfg.lang } : {}),
  ...(edition.outro_top ? { outroTop: edition.outro_top } : {}),
  ...(edition.outro_bye ? { outroBye: edition.outro_bye } : {}),
  // 節目名一律顯示（使用者 2026-12-20：早報也要看得出是早報）
  edition: edition.label,
  countText: edition.count_text.replace("{n}", String(stories.length)),
  title: script.video_title ?? `PopNews ${date}`,
  segments,
  sources,
  ...(bgm ? { bgm } : {}),
};

const outPath = path.resolve(opts.out ?? path.join(VIDEO_DIR, "props", `${mediaKey(key)}.json`));
fs.mkdirSync(path.dirname(outPath), { recursive: true });
fs.writeFileSync(outPath, JSON.stringify(props, null, 2) + "\n", "utf8");

const totalSec = segments.reduce((s, x) => s + x.durationSec, 0);
console.log(
  `[build-props] 已輸出 ${outPath}\n` +
    `  段落 ${segments.length}（新聞 ${stories.length} 則）、來源 ${sources.length} 筆、` +
    `旁白合計 ${totalSec.toFixed(1)} 秒（${audioUsed ? "依音檔長度" : `無音檔，依字數 ÷ ${CHARS_PER_SEC} 估算`}）、` +
    `照片 ${imageCount} 張、背景音樂 ${bgm ? bgm.src : "無"}`,
);
