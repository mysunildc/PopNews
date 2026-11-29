import { AbsoluteFill, useVideoConfig } from "remotion";
import { Background } from "../components/Background";
import { BrandBar } from "../components/BrandBar";
import { CategoryIcon } from "../components/CategoryIcon";
import { Enter } from "../components/Enter";
import { Phrases } from "../components/Phrases";
import { spokenLength } from "../lib/captions";
import {
  COLORS,
  FONT_FAMILY,
  SAFE,
  SAFE_WIDTH,
  categoryColor,
  categoryKey,
} from "../lib/theme";
import type { Segment } from "../schema";

// 內容區下緣：留給字幕框（字幕框約在 y 1330–1516）
const CONTENT_BOTTOM = 1300;

// 標題依字數調整字級
const headlineSize = (text: string) => {
  const n = spokenLength(text);
  if (n <= 10) return 100;
  if (n <= 14) return 92;
  if (n <= 20) return 80;
  return 68;
};

// 標題以片語為單位換行
const Headline: React.FC<{ text: string }> = ({ text }) => (
  <div
    style={{
      fontSize: headlineSize(text),
      fontWeight: 900,
      lineHeight: 1.2,
      color: COLORS.text,
      lineBreak: "strict",
    }}
  >
    <Phrases text={text} />
  </div>
);

const KeyPoint: React.FC<{ index: number; text: string; color: string }> = ({
  index,
  text,
  color,
}) => (
  <div
    style={{
      display: "flex",
      alignItems: "center",
      gap: 24,
      padding: "24px 28px",
      borderRadius: 26,
      backgroundColor: COLORS.card,
      border: `2px solid ${COLORS.cardBorder}`,
      borderLeft: `10px solid ${color}`,
    }}
  >
    <div
      style={{
        flexShrink: 0,
        width: 60,
        height: 60,
        borderRadius: 30,
        backgroundColor: color,
        color: "#0A0F1F",
        fontSize: 36,
        fontWeight: 900,
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
      }}
    >
      {index + 1}
    </div>
    <div
      style={{
        fontSize: 48,
        fontWeight: 700,
        lineHeight: 1.3,
        color: COLORS.text,
        lineBreak: "strict",
      }}
    >
      <Phrases text={text} />
    </div>
  </div>
);

export const StoryScene: React.FC<{
  segment: Segment;
  index: number;
  total: number;
  date: string;
  durationInFrames: number;
}> = ({ segment, index, total, date, durationInFrames }) => {
  const { fps } = useVideoConfig();
  const color = categoryColor(segment.category);
  const keyPoints = segment.keyPoints ?? [];

  // 重點字卡依序進場：第一張在 0.9 秒，其餘平均分布在段落前 65% 的時間內
  const firstAt = Math.round(0.9 * fps);
  const spread = Math.max(0, durationInFrames * 0.65 - firstAt);
  const keyPointDelay = (i: number) =>
    keyPoints.length <= 1
      ? firstAt
      : Math.round(firstAt + (spread * i) / (keyPoints.length - 1));

  return (
    <AbsoluteFill style={{ fontFamily: FONT_FAMILY }}>
      <Background accent={color} />
      <BrandBar date={date} />
      <div
        style={{
          position: "absolute",
          left: SAFE.left,
          top: 250,
          width: SAFE_WIDTH,
          height: CONTENT_BOTTOM - 250,
          display: "flex",
          flexDirection: "column",
          gap: 40,
        }}
      >
        <Enter delay={0} distance={24}>
          <div style={{ display: "flex", alignItems: "center", gap: 20 }}>
            <div
              style={{
                display: "flex",
                alignItems: "center",
                gap: 12,
                padding: "10px 26px 10px 20px",
                borderRadius: 40,
                backgroundColor: color,
                color: "#0A0F1F",
                fontSize: 38,
                fontWeight: 900,
              }}
            >
              <CategoryIcon
                category={categoryKey(segment.category)}
                size={40}
                color="#0A0F1F"
              />
              {segment.category ?? "新聞"}
            </div>
            <div
              style={{
                fontSize: 34,
                fontWeight: 700,
                color: COLORS.textDim,
                fontVariantNumeric: "tabular-nums",
              }}
            >
              第 {index + 1} 則／共 {total} 則
            </div>
          </div>
        </Enter>
        <Enter delay={Math.round(0.15 * fps)}>
          <Headline text={segment.headline ?? ""} />
        </Enter>
        <div style={{ display: "flex", flexDirection: "column", gap: 22 }}>
          {keyPoints.map((kp, i) => (
            <Enter key={i} delay={keyPointDelay(i)} distance={50}>
              <KeyPoint index={i} text={kp} color={color} />
            </Enter>
          ))}
        </div>
      </div>
    </AbsoluteFill>
  );
};
