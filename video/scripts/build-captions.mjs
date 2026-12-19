#!/usr/bin/env node
// 把 render 用的 props（video/props/<代號>.json）轉成 YouTube 的 CC 字幕檔（SRT）。
//
// 用法：
//   node scripts/build-captions.mjs <代號>                    例：node scripts/build-captions.mjs 2026-12-19-pm
//   node scripts/build-captions.mjs <props.json> <輸出.srt>   指定檔案
//
// 預設輸出到 work/<代號>/captions.srt，由 pipeline/captions.py 上傳。
//
// 和畫面上的字幕（src/lib/captions.ts）不同：CC 是給 YouTube 自動翻譯用的，所以一格放一整句，
// 太長才從逗號切開；畫面字幕為了好讀切得比較碎。時間算法相同：每段旁白照字數比例分配。
// 需要 Node 24（直接讀 .ts：國字數字轉阿拉伯數字的 src/lib/numerals.ts）。

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { toDisplayText } from "../src/lib/numerals.ts";

const VIDEO_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const REPO_DIR = path.resolve(VIDEO_DIR, "..");
// 和影片時間軸一致：src/Root.tsx 的 fps、src/lib/theme.ts 的 TAIL_PAD_SEC、src/lib/timing.ts 的 segmentFrames
const FPS = 30;
const TAIL_PAD_SEC = 0.5;
// 一格字幕最多幾個會唸出來的字（超過就從逗號切）、最少幾個（更短的併到隔壁，免得一閃而過）。
// 中文算字數；英文算的是字母數，所以上下限都放大
const LIMITS = { cjk: { max: 30, min: 6 }, latin: { max: 110, min: 15 } };
const limitsFor = (text) => (/[\u3400-\u9fff]/u.test(text) ? LIMITS.cjk : LIMITS.latin);

const spokenLength = (text) => (text.match(/[\p{L}\p{N}]/gu) ?? []).length;

// 縮寫與數字裡的標點不是句子的結尾（U.S.、Dr.、3.5、343,000、10:30），切句前先換成佔位字元
const HOLD = { ".": "", ",": "", ":": "" };
const UNHOLD = { "": ".", "": ",", "": ":" };
const hold = (s) => s.replace(/[.,:]/g, (c) => HOLD[c]);
const protect = (text) =>
  text
    .replace(/(?<=\d)[.,:](?=\d)/g, hold)
    .replace(/\b(?:\p{Lu}\.){2,}/gu, hold)
    .replace(/\b[ap]\.m\./gi, hold)
    .replace(/\b(?:Mr|Mrs|Ms|Dr|St|Jr|Sr|vs|Gov|Sen|Rep|Gen|Lt|Col|Sgt|Inc|Corp|Ltd)\.(?=\s|$)/g, hold);
const restore = (text) => text.replace(/[-]/g, (c) => UNHOLD[c]);

// 依字數上限把小段重新併成一格一格
const pack = (pieces, limit) => {
  const out = [];
  for (const piece of pieces) {
    const last = out[out.length - 1];
    if (last !== undefined && spokenLength(last + piece) <= limit) out[out.length - 1] = last + piece;
    else out.push(piece);
  }
  return out;
};

// 一段旁白 → 一格一格的字幕文字（還沒換成阿拉伯數字，時間要照原文的字數算）
export const splitCues = (narration) => {
  const { max, min } = limitsFor(narration);
  const sentences = protect(narration).match(/[^。！？；.!?;\n]+[。！？；.!?;]*["”’」』）)]*\s*/gu) ?? [];
  const cues = sentences.flatMap((sentence) =>
    spokenLength(sentence) <= max
      ? [sentence]
      : pack(sentence.match(/[^，、：,:]+[，、：,:]*\s*/gu) ?? [sentence], max),
  );
  // 太短的併到前一格（例：「對。」），第一格太短就併到下一格
  const merged = [];
  for (const cue of cues) {
    if (!spokenLength(cue)) continue;
    if (merged.length && spokenLength(cue) < min) merged[merged.length - 1] += cue;
    else merged.push(cue);
  }
  if (merged.length > 1 && spokenLength(merged[0]) < min) merged.splice(0, 2, merged[0] + merged[1]);
  // 字幕慣例：句尾的逗號、句號拿掉，保留！？。在還原佔位字元之前拿，縮寫結尾的點（9 a.m.）才留得住；
  // 旁白裡的換行換成空白，免得一格字幕中間出現空行（SRT 用空行分隔）
  return merged.map((cue) => restore(cue.replace(/\s+/gu, " ").trim().replace(/[，。；：、,.;:]+$/u, "")));
};

export const buildCues = (props) => {
  const cues = [];
  let frame = 0;
  for (const segment of props.segments) {
    const start = frame / FPS;
    const parts = splitCues(segment.narration ?? "");
    const total = parts.reduce((sum, part) => sum + spokenLength(part), 0);
    let acc = 0;
    for (const part of parts) {
      const from = start + (acc / total) * segment.durationSec;
      acc += spokenLength(part);
      cues.push({ start: from, end: start + (acc / total) * segment.durationSec, text: toDisplayText(part) });
    }
    frame += Math.max(1, Math.ceil((segment.durationSec + TAIL_PAD_SEC) * FPS));
  }
  return cues;
};

const stamp = (sec) => {
  const ms = Math.round(sec * 1000);
  const pad = (n, width = 2) => String(n).padStart(width, "0");
  return `${pad(Math.floor(ms / 3600000))}:${pad(Math.floor(ms / 60000) % 60)}:${pad(Math.floor(ms / 1000) % 60)},${pad(ms % 1000, 3)}`;
};

export const toSrt = (cues) =>
  cues.map((cue, i) => `${i + 1}\n${stamp(cue.start)} --> ${stamp(cue.end)}\n${cue.text}\n`).join("\n");

const main = () => {
  const [first, second] = process.argv.slice(2);
  if (!first) {
    console.error("用法：node scripts/build-captions.mjs <代號> ｜ <props.json> <輸出.srt>");
    process.exit(2);
  }
  const isFile = first.endsWith(".json");
  const propsFile = isFile ? path.resolve(first) : path.join(VIDEO_DIR, "props", `${first}.json`);
  const outFile = second ? path.resolve(second) : isFile ? null : path.join(REPO_DIR, "work", first, "captions.srt");
  if (!outFile) {
    console.error("直接給 props.json 時要一併指定輸出的 .srt");
    process.exit(2);
  }
  const cues = buildCues(JSON.parse(fs.readFileSync(propsFile, "utf8")));
  if (!cues.length) {
    console.error(`${propsFile} 沒有旁白，產生不出字幕`);
    process.exit(1);
  }
  fs.mkdirSync(path.dirname(outFile), { recursive: true });
  fs.writeFileSync(outFile, toSrt(cues), "utf8");
  console.log(`字幕 ${cues.length} 格 → ${outFile}`);
};

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) main();
