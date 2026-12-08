// 中文換行：只在詞的邊界換行，最後一行不留一兩個字（例：「…晶片出口／管制」「…燒台／廠」）。

// 以「一個中文字＝1」估算寬度；半形字母、數字較窄
const charWidth = (ch: string) => {
  if (/\s/u.test(ch)) return 0.3;
  if (/[ -~]/u.test(ch)) return /[A-Z%@&MW]/.test(ch) ? 0.72 : 0.6;
  return 1;
};
export const textWidth = (text: string) =>
  Array.from(text).reduce((sum, ch) => sum + charWidth(ch), 0);

const segmenter = new Intl.Segmenter("zh-Hant", { granularity: "word" });

// 切成不可拆開的小段：一個詞一段；標點黏在前一段；數字和後面的單位黏在一起（23小時、12月）
export const splitWords = (text: string): string[] => {
  const out: string[] = [];
  let glueNext = false;
  for (const { segment, isWordLike } of segmenter.segment(text)) {
    const prev = out.length - 1;
    if (prev >= 0 && (glueNext || !isWordLike)) out[prev] += segment;
    else out.push(segment);
    glueNext = /^[\d.,%]+$/.test(segment) || /^[「『（(《〈]+$/u.test(segment);
  }
  return out;
};

// 分詞對人名、新詞常切成單字（輝｜達、台｜廠）；兩邊都不是單字的邊界才算「穩」，優先在那裡換行
const isSolid = (word: string) => Array.from(word.trim().replace(/[\p{P}\s]/gu, "")).length >= 2 || /[\p{P}\s]$/u.test(word);
const safeBreak = (words: string[], i: number) =>
  /[\p{P}\s]$/u.test(words[i]) || (isSolid(words[i]) && isSolid(words[i + 1]));

// 把一行文字排成數行：每行寬度不超過 capacity，最後一行至少 minLast 個字寬
export const wrapLine = (text: string, capacity: number, minLast: number): string[] => {
  const line = text.trim();
  if (textWidth(line) <= capacity) return [line];
  const words = splitWords(line);
  let any = -1; // 第一行到第幾個詞（含）為止
  let safe = -1;
  let acc = "";
  for (let i = 0; i < words.length - 1; i++) {
    acc += words[i];
    const width = textWidth(acc.trimEnd());
    if (width > capacity) break;
    if (textWidth(words.slice(i + 1).join("").trim()) < minLast) continue;
    any = i;
    if (width >= capacity / 2 && safeBreak(words, i)) safe = i;
  }
  const best = safe !== -1 ? safe : any;
  if (best === -1) {
    // 沒有合適的詞邊界（例如一個很長的詞）：照字數硬切
    const chars = Array.from(line);
    let n = 0;
    let w = 0;
    while (n < chars.length && w + charWidth(chars[n]) <= capacity) w += charWidth(chars[n++]);
    n = Math.max(1, Math.min(n, chars.length - 1));
    return [chars.slice(0, n).join("").trim(), ...wrapLine(chars.slice(n).join(""), capacity, minLast)];
  }
  const first = words.slice(0, best + 1).join("").trim();
  return [first, ...wrapLine(words.slice(best + 1).join(""), capacity, minLast)];
};

// 文字裡已有的換行照用，每行再各自排
export const wrapText = (text: string, capacity: number, minLast = 4): string[] =>
  text.split("\n").flatMap((line) => wrapLine(line, capacity, minLast));

// 兩行的標題：有空白就在空白處換行；否則挑最接近中間的詞邊界（優先選穩的邊界）
export const balanceTwoLines = (text: string): [string, string] | null => {
  const line = text.trim();
  const bySpace = line.split(/\s+/u);
  const spaced = bySpace.length > 1;
  const words = spaced ? bySpace : splitWords(line);
  if (words.length < 2) return null;
  const join = (list: string[]) => list.join(spaced ? " " : "").trim();
  let best: [string, string] | null = null;
  let bestCost = Infinity;
  for (let i = 1; i < words.length; i++) {
    const a = join(words.slice(0, i));
    const b = join(words.slice(i));
    const cost = Math.abs(textWidth(a) - textWidth(b)) + (spaced || safeBreak(words, i - 1) ? 0 : 100);
    if (cost < bestCost) {
      bestCost = cost;
      best = [a, b];
    }
  }
  return best;
};
