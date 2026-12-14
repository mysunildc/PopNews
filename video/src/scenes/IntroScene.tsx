import { AbsoluteFill, useVideoConfig } from "remotion";
import { Background } from "../components/Background";
import { BrandMark } from "../components/BrandBar";
import { CategoryIcon } from "../components/CategoryIcon";
import { Enter } from "../components/Enter";
import { Phrases } from "../components/Phrases";
import {
  CHANNEL_NAME,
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

// 超過這個則數（一週回顧 7 則）時卡片改緊湊版，騰出空間給訂閱提示
const COMPACT_OVER = 5;

// 開場：大品牌字、日期、今日新聞目錄
export const IntroScene: React.FC<{
  date: string;
  stories: Segment[];
  edition?: string;
  countText?: string;
}> = ({ date, stories, edition, countText }) => {
  const { fps } = useVideoConfig();
  const d = formatDate(date);
  const compact = stories.length > COMPACT_OVER;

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
                // 漸層字只畫在文字框內，p 的下半截超出框外會被切掉（2026-12-14 使用者回報）：
                // 往下多留空間讓漸層畫得到，再用負邊距抵掉，版面位置不變
                paddingBottom: "0.22em",
                marginBottom: "-0.22em",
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
        <div
          style={{
            display: "flex",
            flexDirection: "column",
            gap: compact ? 12 : 18,
          }}
        >
          {stories.map((s, i) => {
            const color = categoryColor(s.category);
            return (
              <Enter key={i} delay={Math.round((0.6 + i * 0.18) * fps)}>
                <div
                  style={{
                    display: "flex",
                    alignItems: "center",
                    gap: 22,
                    padding: compact ? "12px 26px" : "20px 26px",
                    borderRadius: 24,
                    backgroundColor: COLORS.card,
                    border: `2px solid ${COLORS.cardBorder}`,
                  }}
                >
                  <div
                    style={{
                      flexShrink: 0,
                      width: compact ? 56 : 64,
                      height: compact ? 56 : 64,
                      borderRadius: 18,
                      backgroundColor: color,
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "center",
                    }}
                  >
                    <CategoryIcon
                      category={categoryKey(s.category)}
                      size={compact ? 36 : 40}
                      color="#0A0F1F"
                    />
                  </div>
                  <div
                    style={{
                      fontSize: compact ? 40 : 44,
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
        <Enter delay={Math.round((0.8 + stories.length * 0.18) * fps)}>
          <SubscribeHint />
        </Enter>
      </div>
    </AbsoluteFill>
  );
};

// 訂閱提示（2026-12-14 使用者要求：開場明顯處提醒觀眾訂閱頻道）
const SubscribeHint: React.FC = () => (
  <div
    style={{
      marginTop: 12,
      padding: "18px 28px",
      borderRadius: 24,
      background: `linear-gradient(90deg, ${COLORS.brand} 0%, ${COLORS.brand2} 100%)`,
      color: "#FFFFFF",
      textAlign: "center",
      lineHeight: 1.3,
    }}
  >
    <div style={{ fontSize: 36, fontWeight: 700 }}>
      想在一分鐘內聽完每天的新聞？
    </div>
    <div style={{ fontSize: 48, fontWeight: 900 }}>
      記得訂閱「{CHANNEL_NAME}」
    </div>
  </div>
);
