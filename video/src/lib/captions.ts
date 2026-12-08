import type { Caption } from "@remotion/captions";
import { toDisplayText } from "./numerals";

// 字幕一行約可放的中文字數（52px 字、約 790px 寬），超過兩行就再細切
const MAX_CHUNK_CHARS = 18;

// 計算「會唸出來的字數」：只算文字與數字，不算標點與空白
export const spokenLength = (text: string) =>
  (text.match(/[\p{L}\p{N}]/gu) ?? []).length;

// 依主要標點切句；句尾的逗號、句號拿掉（字幕慣例），保留！？
const splitByPunctuation = (text: string): string[] => {
  const parts = text.match(/[^，。！？；：,.!?;:\n]+[，。！？；：,.!?;:]*/g) ?? [];
  return parts
    .map((p) => p.trim().replace(/[，。；：,.;:]+$/u, ""))
    .filter((p) => spokenLength(p) > 0);
};

// 太長的句子再依頓號、空白切，仍太長就從中間對半切
const splitLong = (chunk: string): string[] => {
  if (spokenLength(chunk) <= MAX_CHUNK_CHARS) return [chunk];
  const byMinor = chunk.split(/(?<=[、\s])/u).map((s) => s.trim()).filter(Boolean);
  if (byMinor.length > 1) {
    // 把頓號切出來的小段重新合併成不超過上限的句子
    const merged: string[] = [];
    let cur = "";
    for (const piece of byMinor) {
      if (cur && spokenLength(cur + piece) > MAX_CHUNK_CHARS) {
        merged.push(cur);
        cur = piece;
      } else {
        cur += piece;
      }
    }
    if (cur) merged.push(cur);
    if (merged.length > 1) return merged.flatMap(splitLong);
  }
  const chars = Array.from(chunk);
  const mid = Math.ceil(chars.length / 2);
  return [chars.slice(0, mid).join(""), chars.slice(mid).join("")].flatMap(
    splitLong,
  );
};

export const splitNarration = (narration: string): string[] =>
  splitByPunctuation(narration).flatMap(splitLong);

// 把每句依字數比例平均分配到 [0, durationSec]，產生 Remotion 的 Caption 陣列
// （之後有逐字時間戳時，直接改成用真實時間產生同樣格式即可）
// 時間照旁白原文（國字數字）的字數分配，顯示的文字才換成阿拉伯數字
export const buildCaptions = (
  narration: string,
  durationSec: number,
): Caption[] => {
  const sentences = splitNarration(narration);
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
