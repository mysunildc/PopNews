import { createContext, useContext } from "react";

// 畫面上的固定文字依 props.lang 切換；沒給 lang 就是台灣版中文
export type Lang = "zh" | "en";

const STRINGS = {
  zh: {
    channel: "台灣新聞一分鐘",
    subscribeLine1: "想在一分鐘內聽完每天的新聞？",
    subscribeLine2: (c: string) => `記得訂閱「${c}」`,
    disclaimer: "本片旁白為 AI 合成語音",
    countText: (n: number) => `今天 ${n} 則新聞`,
    outroTop: "以上就是今天的",
    outroBye: "明天見！",
    sources: "新聞來源",
    sourcesTotal: (n: number) => `共 ${n} 則`,
    page: (i: number, n: number) => `${i}／${n} 頁`,
    unit: (u: string) => `單位：${u}`,
    chartNote: "PopNews 製圖・數字出自片尾所列報導",
    photo: (c: string) => `圖片來源：${c}`,
    newsFallback: "新聞",
    storyOf: (i: number, n: number) => `第 ${i} 則／共 ${n} 則`,
  },
  en: {
    channel: "US One Minute",
    subscribeLine1: "Today's news in one minute",
    subscribeLine2: (c: string) => `Subscribe to ${c}`,
    disclaimer: "Narrated with an AI-generated voice",
    countText: (n: number) => `${n} stories today`,
    outroTop: "That's today's",
    outroBye: "See you tomorrow!",
    sources: "Sources",
    sourcesTotal: (n: number) => `${n} articles`,
    page: (i: number, n: number) => `${i}/${n}`,
    unit: (u: string) => `Unit: ${u}`,
    chartNote: "Chart by PopNews · figures from the reports listed at the end",
    photo: (c: string) => `Photo: ${c}`,
    newsFallback: "News",
    storyOf: (i: number, n: number) => `${i} of ${n}`,
  },
};

export const LangContext = createContext<Lang>("zh");
export const useStrings = () => STRINGS[useContext(LangContext)];
export const useLang = () => useContext(LangContext);
