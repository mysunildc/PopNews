import { AbsoluteFill, useVideoConfig } from "remotion";
import { Background } from "../components/Background";
import { BrandMark } from "../components/BrandBar";
import { CategoryIcon } from "../components/CategoryIcon";
import { Enter } from "../components/Enter";
import { Phrases } from "../components/Phrases";
import {
  COLORS,
  FONT_FAMILY,
  SAFE,
  SAFE_WIDTH,
  categoryColor,
  categoryKey,
  formatDate,
} from "../lib/theme";
import type { Segment } from "../schema";

// 內容區下緣：留給字幕框
const CONTENT_BOTTOM = 1300;

// 開場：大品牌字、日期、今日新聞目錄
export const IntroScene: React.FC<{
  date: string;
  stories: Segment[];
  edition?: string;
  countText?: string;
}> = ({ date, stories, edition, countText }) => {
  const { fps } = useVideoConfig();
  const d = formatDate(date);

  return (
    <AbsoluteFill style={{ fontFamily: FONT_FAMILY }}>
      <Background accent={COLORS.brand2} />
      <div
        style={{
          position: "absolute",
          left: SAFE.left,
          top: SAFE.top,
          width: SAFE_WIDTH,
          // 內容在字幕框上方的區域內垂直置中
          height: CONTENT_BOTTOM - SAFE.top,
          display: "flex",
          flexDirection: "column",
          justifyContent: "center",
          gap: 24,
        }}
      >
        <Enter delay={0} distance={30}>
          <div style={{ display: "flex", alignItems: "center", gap: 28 }}>
            <BrandMark size={128} />
            <div
              style={{
                fontSize: 132,
                fontWeight: 900,
                letterSpacing: -2,
                lineHeight: 1,
                backgroundImage: `linear-gradient(90deg, ${COLORS.text} 0%, ${COLORS.text} 55%, ${COLORS.brand2} 100%)`,
                backgroundClip: "text",
                WebkitBackgroundClip: "text",
                color: "transparent",
              }}
            >
              PopNews
            </div>
          </div>
        </Enter>
        <Enter delay={Math.round(0.2 * fps)}>
          <div style={{ display: "flex", alignItems: "baseline", gap: 20 }}>
            <div style={{ fontSize: 72, fontWeight: 900, color: COLORS.text }}>
              {d.md}
            </div>
            <div style={{ fontSize: 48, fontWeight: 700, color: COLORS.textDim }}>
              {d.weekday}
            </div>
          </div>
        </Enter>
        <Enter delay={Math.round(0.4 * fps)}>
          <div
            style={{
              marginTop: 30,
              fontSize: 44,
              fontWeight: 700,
              color: COLORS.brand2,
            }}
          >
            {edition ? `${edition}｜` : ""}
            {countText ?? `今天 ${stories.length} 則新聞`}
          </div>
        </Enter>
        <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
          {stories.map((s, i) => {
            const color = categoryColor(s.category);
            return (
              <Enter key={i} delay={Math.round((0.6 + i * 0.18) * fps)}>
                <div
                  style={{
                    display: "flex",
                    alignItems: "center",
                    gap: 22,
                    padding: "20px 26px",
                    borderRadius: 24,
                    backgroundColor: COLORS.card,
                    border: `2px solid ${COLORS.cardBorder}`,
                  }}
                >
                  <div
                    style={{
                      flexShrink: 0,
                      width: 64,
                      height: 64,
                      borderRadius: 18,
                      backgroundColor: color,
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "center",
                    }}
                  >
                    <CategoryIcon
                      category={categoryKey(s.category)}
                      size={40}
                      color="#0A0F1F"
                    />
                  </div>
                  <div
                    style={{
                      fontSize: 44,
                      fontWeight: 700,
                      lineHeight: 1.3,
                      color: COLORS.text,
                      lineBreak: "strict",
                    }}
                  >
                    <Phrases text={s.headline ?? ""} />
                  </div>
                </div>
              </Enter>
            );
          })}
        </div>
      </div>
    </AbsoluteFill>
  );
};
