import { z } from "zod";

// 單一段落：開場、單則新聞、結尾
export const segmentSchema = z.object({
  kind: z.enum(["intro", "story", "outro"]),
  headline: z.string().optional(),
  category: z.string().optional(),
  keyPoints: z.array(z.string()).optional(),
  narration: z.string(),
  // public/ 底下的相對路徑（會用 staticFile 取得），或 http(s) 網址
  audioSrc: z.string().optional(),
  // 旁白長度（秒）；有音檔時為音檔實際長度，沒有時由字數估算
  durationSec: z.number().positive(),
});

export const sourceSchema = z.object({
  outlet: z.string(),
  title: z.string(),
});

// Composition `PopNews` 的 props，由 --props 傳入
export const popNewsSchema = z.object({
  date: z.string(),
  title: z.string(),
  segments: z.array(segmentSchema),
  sources: z.array(sourceSchema),
});

export type Segment = z.infer<typeof segmentSchema>;
export type Source = z.infer<typeof sourceSchema>;
export type PopNewsProps = z.infer<typeof popNewsSchema>;
