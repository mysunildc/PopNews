import type { Caption } from "@remotion/captions";
import { toDisplayText } from "./numerals";

// 字幕一行約可放的中文字數（52px 字、約 790px 寬），超過兩行就再細切
const MAX_CHUNK_CHARS = 18;
// 英文：一個字母約半個中文字寬，以字母數計
const MAX_CHUNK_LETTERS_EN = 34;

// 計算「會唸出來的字數」：只算文字與數字，不算標點與空白
export const spokenLength = (text: string) =>
  (text.match(/[\p{L}\p{N}]/gu) ?? []).length;

// 不是斷句用的標點先換成佔位字元，切完再換回來，否則「U.S.」會被切成「U」「S」、
// 「343,000」會被切成「343」「000」（2026-12-19 使用者指出片尾字幕只剩「That's your U」）
const HOLD: Record<string, string> = { ".": "\uE000", ",": "\uE001", ":": "\uE002" };
const UNHOLD: Record<string, string> = { "\uE000": ".", "\uE001": ",", "\uE002": ":" };
const hold = (s: string) => s.replace(/[.,:]/g, (c) => HOLD[c]);
const protect = (text: string): string =>
  text
    .replace(/(?<=\d)[.,:](?=\d)/g, hold) // 3.5、343,000、10:30
    .replace(/\b(?:\p{Lu}\.){2,}/gu, hold) // U.S.、D.C.
    .replace(/\b[ap]\.m\./gi, hold) // a.m.、p.m.
    .replace(/\b(?:Mr|Mrs|Ms|Dr|St|Jr|Sr|vs|Gov|Sen|Rep|Gen|Lt|Col|Sgt|Inc|Corp|Ltd)\.(?=\s|$)/g, hold);
const restore = (text: string): string => text.replace(/[\uE000-\uE002]/g, (c) => UNHOLD[c]);

// 依主要標點切句；句尾的逗號、句號拿掉（字幕慣例），保留！？
// （保護縮寫與數字的標點只用在英文；中文旁白照原本的規則切，台灣版的字幕不變）
const splitByPunctuation = (text: string, lang: "zh" | "en" = "zh"): string[] => {
  const parts = (lang === "en" ? protect(text) : text).match(/[^，。！？；：,.!?;:\n]+[，。！？；：,.!?;:]*/g) ?? [];
  return parts
    .map((p) => restore(p.trim().replace(/[，。；：,.;:]+$/u, "")))
    .filter((p) => spokenLength(p) > 0);
};

// 太長的句子再依頓號、空白切，仍太長就從中間對半切
const splitLong = (chunk: string, max = MAX_CHUNK_CHARS): string[] => {
  if (spokenLength(chunk) <= max) return [chunk];
  const byMinor = chunk.split(/(?<=[、\s])/u).map((s) => s.trim()).filter(Boolean);
  if (byMinor.length > 1) {
    // 把頓號切出來的小段重新合併成不超過上限的句子
    const merged: string[] = [];
    let cur = "";
    for (const piece of byMinor) {
      if (cur && spokenLength(cur + piece) > max) {
        // 英文：一行不要停在數字或虛詞上（「35 years and 5」／「months」），把它帶到下一行
        const m = max !== MAX_CHUNK_CHARS ? cur.match(/^(.+\s)(\S+)$/u) : null;
        if (m && /^(?:[\d.,:$%]+|a|an|the|to|of|in|on|at|and|or|for|with|from)$/iu.test(m[2])) {
          merged.push(m[1].trim());
          cur = `${m[2]} ${piece}`;
        } else {
          merged.push(cur);
          cur = piece;
        }
      } else {
        cur += (cur && max !== MAX_CHUNK_CHARS ? " " : "") + piece;
      }
    }
    if (cur) merged.push(cur);
    if (merged.length > 1) return merged.flatMap((m) => splitLong(m, max));
  }
  const chars = Array.from(chunk);
  const mid = Math.ceil(chars.length / 2);
  return [chars.slice(0, mid).join(""), chars.slice(mid).join("")].flatMap((m) => splitLong(m, max));
};

export const splitNarration = (narration: string, lang: "zh" | "en" = "zh"): string[] =>
  splitByPunctuation(narration, lang).flatMap((c) => splitLong(c, lang === "en" ? MAX_CHUNK_LETTERS_EN : MAX_CHUNK_CHARS));

// 把每句依字數比例平均分配到 [0, durationSec]，產生 Remotion 的 Caption 陣列
// （之後有逐字時間戳時，直接改成用真實時間產生同樣格式即可）
// 時間照旁白原文（國字數字）的字數分配，顯示的文字才換成阿拉伯數字
export const buildCaptions = (
  narration: string,
  durationSec: number,
  lang: "zh" | "en" = "zh",
): Caption[] => {
  const sentences = splitNarration(narration, lang);
  const total = sentences.reduce((s, x) => s + spokenLength(x), 0);
  if (total === 0) return [];
  const totalMs = durationSec * 1000;
  let acc = 0;
  return sentences.map((text) => {
    const startMs = (acc / total) * totalMs;
    acc += spokenLength(text);
    const endMs = (acc / total) * totalMs;
    return { text: toDisplayText(text), startMs, endMs, timestampMs: null, confidence: null };
  });
};
