import { isLongPhrase, splitPhrases } from "../components/Phrases";
import type { PopNewsProps, Segment, Source } from "../schema";
import { SAFE_WIDTH, TAIL_PAD_SEC } from "./theme";

// 每段在時間軸上的影格數：旁白長度＋尾端留白
export const segmentFrames = (segment: Segment, fps: number) =>
  Math.max(1, Math.ceil((segment.durationSec + TAIL_PAD_SEC) * fps));

// ---- 新聞來源卡的分頁 ----
// 用字寬估算每則來源佔幾行，依可用高度分頁，確保每一頁都完整顯示（不切字、不溢出）

export const SOURCES_LAYOUT = {
  listTop: 400, // 清單起點 y
  listBottom: 1430, // 清單終點 y（下方留給頁碼與 AI 語音聲明，且在底部 20% 之上）
  cardPaddingX: 26,
  accentWidth: 8,
  accentGap: 18,
  outletFont: 26,
  outletLine: 34,
  outletGap: 4,
  titleFont: 31,
  titleLineHeight: 1.32,
  itemPaddingY: 12,
  itemGap: 10,
} as const;

const L = SOURCES_LAYOUT;

export const SOURCE_TITLE_WIDTH =
  SAFE_WIDTH - L.cardPaddingX * 2 - L.accentWidth - L.accentGap;

// 估算字寬（em）：全形字 1、半形英數約 0.6，保守估計避免低估行數
const charEm = (ch: string) => (/[\x20-\x7e]/.test(ch) ? 0.6 : 1);

// 模擬 <Phrases> 的換行：短片語放不下就整段換到下一行；長片語當一般文字從目前位置逐字續排
export const estimateLines = (text: string, fontPx: number, widthPx: number) => {
  const budget = widthPx * 0.94; // 預留字距與標點擠壓的誤差
  const width = (s: string) =>
    Array.from(s).reduce((w, ch) => w + charEm(ch) * fontPx, 0);
  let lines = 1;
  let cur = 0;
  const flowChars = (s: string) => {
    for (const ch of Array.from(s)) {
      const cw = charEm(ch) * fontPx;
      if (cur + cw > budget) {
        lines++;
        cur = cw;
      } else {
        cur += cw;
      }
    }
  };
  for (const raw of splitPhrases(text)) {
    const phrase = raw.trimEnd();
    if (!phrase) continue;
    const gap = raw.length !== phrase.length ? 0.3 * fontPx : 0;
    if (isLongPhrase(phrase)) {
      flowChars(phrase);
    } else {
      const w = width(phrase);
      if (cur > 0 && cur + w > budget) {
        lines++;
        cur = 0;
      }
      if (w > budget) flowChars(phrase);
      else cur += w;
    }
    cur += gap;
  }
  return lines;
};

export const sourceItemHeight = (source: Source) => {
  const lines = estimateLines(source.title, L.titleFont, SOURCE_TITLE_WIDTH);
  return (
    L.itemPaddingY * 2 +
    L.outletLine +
    L.outletGap +
    Math.ceil(lines * L.titleFont * L.titleLineHeight)
  );
};

export const paginateSources = (sources: Source[]): Source[][] => {
  const available = L.listBottom - L.listTop;
  const pages: Source[][] = [];
  let page: Source[] = [];
  let used = 0;
  for (const s of sources) {
    const h = sourceItemHeight(s) + (page.length > 0 ? L.itemGap : 0);
    if (page.length > 0 && used + h > available) {
      pages.push(page);
      page = [];
      used = 0;
    }
    used += page.length > 0 ? h : sourceItemHeight(s);
    page.push(s);
  }
  if (page.length > 0) pages.push(page);
  return pages;
};

// 每頁停留時間：基本 1.2 秒＋每則 0.35 秒，至少 3 秒
export const sourcesPageFrames = (page: Source[], fps: number) =>
  Math.ceil(Math.max(3, 1.2 + 0.35 * page.length) * fps);

export const sourcesFrames = (sources: Source[], fps: number) =>
  paginateSources(sources).reduce((s, p) => s + sourcesPageFrames(p, fps), 0);

export const totalFrames = (props: PopNewsProps, fps: number) =>
  props.segments.reduce((s, seg) => s + segmentFrames(seg, fps), 0) +
  (props.sources.length > 0 ? sourcesFrames(props.sources, fps) : 0);
