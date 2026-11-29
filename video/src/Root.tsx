import { Composition } from "remotion";
import { PopNewsVideo, calculatePopNewsMetadata } from "./PopNewsVideo";
import { popNewsSchema } from "./schema";

// 實際 render 時用 --props=props/<日期>.json 覆蓋 defaultProps；
// 這裡的預設值只供 Studio 預覽版型用。
export const RemotionRoot: React.FC = () => {
  return (
    <Composition
      id="PopNews"
      component={PopNewsVideo}
      schema={popNewsSchema}
      calculateMetadata={calculatePopNewsMetadata}
      durationInFrames={300}
      fps={30}
      width={1080}
      height={1920}
      defaultProps={{
        date: "2026-11-29",
        title: "PopNews 範例",
        segments: [
          {
            kind: "intro" as const,
            narration: "哈囉大家好，今天有一則新聞跟你聊。",
            durationSec: 3.5,
          },
          {
            kind: "story" as const,
            headline: "範例標題 版型預覽",
            category: "生活",
            keyPoints: ["第一個重點", "第二個重點", "第三個重點"],
            narration:
              "這是一段範例旁白，用來預覽字幕和重點字卡的進場時間，正式影片請用 build-props 產生的 props。",
            durationSec: 10,
          },
          {
            kind: "outro" as const,
            narration: "以上就是今天的PopNews，明天見囉！",
            durationSec: 3.5,
          },
        ],
        sources: [{ outlet: "範例媒體", title: "範例新聞標題" }],
      }}
    />
  );
};
