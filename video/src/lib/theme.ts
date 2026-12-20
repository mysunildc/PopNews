import { loadVariableFont } from "@remotion/google-fonts/NotoSansTC";

// Noto Sans TC 可變字重（100–900）；中文字型由 Google Fonts 切成上百個 unicode-range 檔，
// 一次載入整組，避免某些字缺字。
const { fontFamily } = loadVariableFont("normal", {
  subsets: ["chinese-traditional", "latin"],
  ignoreTooManyRequestsWarning: true,
});

export const FONT_FAMILY = `${fontFamily}, sans-serif`;

// YouTube 頻道名稱（開場的訂閱提示用）
export const CHANNEL_NAME = "台灣新聞一分鐘";

export const VIDEO = {
  width: 1080,
  height: 1920,
  fps: 30,
} as const;

// 安全區：右側約 15%、底部約 20% 留給 YouTube Shorts 的按鈕與標題，不放重要文字
export const SAFE = {
  left: 64,
  right: Math.round(VIDEO.width * 0.85), // 918
  top: 120,
  bottom: Math.round(VIDEO.height * 0.8), // 1536
} as const;

export const SAFE_WIDTH = SAFE.right - SAFE.left; // 854

// 每段旁白結束後多停留的秒數，讓畫面不會在最後一個字就切走
export const TAIL_PAD_SEC = 0.5;

export const COLORS = {
  bgTop: "#0A0F1F",
  bgBottom: "#121A36",
  text: "#FFFFFF",
  textDim: "#B8C0D9",
  textFaint: "#7D87A6",
  card: "rgba(255,255,255,0.07)",
  cardBorder: "rgba(255,255,255,0.14)",
  brand: "#FF3D6E",
  brand2: "#FFB23D",
  subtitleBg: "rgba(5,8,18,0.82)",
} as const;

export type CategoryKey =
  | "politics"
  | "society"
  | "life"
  | "world"
  | "finance"
  | "tech"
  | "sports"
  | "entertainment"
  | "general";

// 類別名稱（pipeline 產出的中文）對應到顏色與圖示
const CATEGORY_MAP: Record<string, CategoryKey> = {
  政治: "politics",
  社會: "society",
  生活: "life",
  天氣: "life",
  國際: "world",
  兩岸: "world",
  財經: "finance",
  經濟: "finance",
  科技: "tech",
  體育: "sports",
  運動: "sports",
  娛樂: "entertainment",
  影劇: "entertainment",
  Politics: "politics",
  Justice: "society",
  Life: "life",
  Health: "life",
  Weather: "life",
  World: "world",
  Business: "finance",
  Tech: "tech",
  Science: "tech",
  Sports: "sports",
  Entertainment: "entertainment",
};

export const CATEGORY_COLORS: Record<CategoryKey, string> = {
  politics: "#FF4D5E",
  society: "#FF9F1C",
  life: "#2EC4B6",
  world: "#4D96FF",
  finance: "#FFD23F",
  tech: "#A66CFF",
  sports: "#3DDC84",
  entertainment: "#FF6FD8",
  general: "#8FA3BF",
};

export const categoryKey = (category: string | undefined): CategoryKey => {
  if (!category) return "general";
  return CATEGORY_MAP[category.trim()] ?? "general";
};

export const categoryColor = (category: string | undefined) =>
  CATEGORY_COLORS[categoryKey(category)];

// 日期字串 YYYY-MM-DD → 顯示用文字（以 UTC 計算星期，避免時區造成誤差）
const WEEKDAYS = ["日", "一", "二", "三", "四", "五", "六"];
const EN_WD = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
const EN_MO = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
export const formatDate = (date: string, lang: "zh" | "en" = "zh") => {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(date);
  if (!m) return { dotted: date, md: date, weekday: "", short: "" };
  const [, y, mo, d] = m;
  const wd = new Date(Date.UTC(Number(y), Number(mo) - 1, Number(d))).getUTCDay();
  if (lang === "en") {
    return { dotted: `${EN_MO[Number(mo) - 1]} ${Number(d)}, ${y}`, md: `${EN_MO[Number(mo) - 1]} ${Number(d)}`, weekday: EN_WD[wd], short: EN_WD[wd].slice(0, 3) };
  }
  return {
    short: `週${WEEKDAYS[wd]}`,
    dotted: `${y}.${mo}.${d}`,
    md: `${Number(mo)}月${Number(d)}日`,
    weekday: `星期${WEEKDAYS[wd]}`,
  };
};
