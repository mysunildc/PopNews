import type { Caption } from "@remotion/captions";
import {
  Easing,
  interpolate,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { COLORS, FONT_FAMILY, SAFE, SAFE_WIDTH, VIDEO } from "../lib/theme";
import { wrapText } from "../lib/wrap";

// 字幕框內一行可放的中文字數（52px 字、框內寬約 782px）
const LINE_CHARS = 15;

// 旁白字幕：放在安全區底緣之上（不進入畫面底部 20%），一次顯示一句
export const Subtitles: React.FC<{ captions: Caption[] }> = ({ captions }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const ms = (frame / fps) * 1000;

  if (captions.length === 0) return null;

  // 找出目前時間對應的句子；最後一句講完後繼續停留到段落結束
  let index = captions.findIndex((c) => ms >= c.startMs && ms < c.endMs);
  if (index === -1) {
    index = ms >= captions[captions.length - 1].endMs ? captions.length - 1 : 0;
  }
  const caption = captions[index];
  const startFrame = (caption.startMs / 1000) * fps;
  // 自己決定在哪裡換行（只在詞的邊界、最後一行不留一兩個字）；兩行以上靠左對齊
  const lines = wrapText(caption.text, LINE_CHARS);

  return (
    <div
      style={{
        position: "absolute",
        left: SAFE.left,
        width: SAFE_WIDTH,
        bottom: VIDEO.height - SAFE.bottom + 20,
        display: "flex",
        justifyContent: "center",
      }}
    >
      <div
        style={{
          backgroundColor: COLORS.subtitleBg,
          border: `2px solid ${COLORS.cardBorder}`,
          borderRadius: 26,
          padding: "20px 34px",
          maxWidth: SAFE_WIDTH,
          boxSizing: "border-box",
          fontFamily: FONT_FAMILY,
          fontSize: 52,
          fontWeight: 700,
          lineHeight: 1.36,
          color: COLORS.text,
          textAlign: lines.length > 1 ? "left" : "center",
          whiteSpace: "pre",
          opacity: interpolate(frame, [startFrame, startFrame + 4], [0, 1], {
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
          }),
          translate: interpolate(
            frame,
            [startFrame, startFrame + 6],
            ["0px 12px", "0px 0px"],
            {
              extrapolateLeft: "clamp",
              extrapolateRight: "clamp",
              easing: Easing.bezier(0.16, 1, 0.3, 1),
            },
          ),
        }}
      >
        {lines.join("\n")}
      </div>
    </div>
  );
};
