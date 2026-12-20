import { z } from "zod";

// 自製統計圖表（長條圖）：數字取自新聞摘要，pipeline/write_script.py 已核對
export const chartSchema = z.object({
  title: z.string(),
  unit: z.string(),
  items: z.array(z.object({ label: z.string(), value: z.number().min(0) })).min(2).max(4),
});

// 單一段落：開場、單則新聞、結尾
export const segmentSchema = z.object({
  kind: z.enum(["intro", "story", "outro"]),
  headline: z.string().optional(),
  category: z.string().optional(),
  keyPoints: z.array(z.string()).optional(),
  narration: z.string(),
  // public/ 底下的相對路徑（會用 staticFile 取得），或 http(s) 網址
  audioSrc: z.string().optional(),
  // 這則新聞的照片（public/ 底下的相對路徑）與出處媒體；沒有照片就只顯示文字卡
  imageSrc: z.string().optional(),
  imageCredit: z.string().optional(),
  chart: chartSchema.optional(),
  // 旁白長度（秒）；有音檔時為音檔實際長度，沒有時由字數估算
  durationSec: z.number().positive(),
});

export const sourceSchema = z.object({
  outlet: z.string(),
  title: z.string(),
});

// 背景音樂：整支影片循環播放，旁白時壓低
export const bgmSchema = z.object({
  // public/ 底下的相對路徑，或 http(s) 網址
  src: z.string(),
  // 旁白時的音量（0～1）；來源卡（沒有旁白）時用 sourcesVolume
  volume: z.number().min(0).max(1),
  sourcesVolume: z.number().min(0).max(1),
  // 說明欄要附的署名（CC BY 需要；CC0 可省略）
  credit: z.string().optional(),
});

// Composition `PopNews` 的 props，由 --props 傳入
export const popNewsSchema = z.object({
  date: z.string(),
  // 畫面語言（地區設定的 lang），沒給就是中文
  lang: z.enum(["zh", "en"]).optional(),
  // 節目名（早報、晚報、一週回顧）；舊的 props 早報沒有這一欄
  edition: z.string().optional(),
  // 片尾畫面的兩行字（例：That's this week's／See you next week!）；沒給就用該語言的預設
  outroTop: z.string().optional(),
  outroBye: z.string().optional(),
  // 開場畫面的則數文字（今天 4 則新聞／本週 7 則大新聞）
  countText: z.string().optional(),
  title: z.string(),
  segments: z.array(segmentSchema),
  sources: z.array(sourceSchema),
  bgm: bgmSchema.optional(),
});

export type Chart = z.infer<typeof chartSchema>;
export type Segment = z.infer<typeof segmentSchema>;
export type Source = z.infer<typeof sourceSchema>;
export type Bgm = z.infer<typeof bgmSchema>;
export type PopNewsProps = z.infer<typeof popNewsSchema>;
