import { AbsoluteFill, useVideoConfig } from "remotion";
import { Background } from "../components/Background";
import { BrandMark } from "../components/BrandBar";
import { CategoryIcon } from "../components/CategoryIcon";
import { Enter } from "../components/Enter";
import { Phrases } from "../components/Phrases";
import { SubscribeHint } from "../components/SubscribeHint";
import {
  COLORS,
  FONT_FAMILY,
  SAFE,
  SAFE_WIDTH,
  categoryColor,
  categoryKey,
  formatDate,
} from "../lib/theme";
import { useLang, useStrings } from "../lib/i18n";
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
  const lang = useLang();
  const t = useStrings();
  const d = formatDate(date, lang);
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
              display: "flex",
              alignItems: "center",
              gap: 20,
              fontSize: 44,
              fontWeight: 700,
              color: COLORS.brand2,
            }}
          >
            {/* 節目名做成實心標籤，一眼看得出是早報、晚報還是一週回顧（使用者 2026-12-20） */}
            {edition ? (
              <div
                style={{
                  fontSize: 46,
                  fontWeight: 900,
                  color: COLORS.bgTop,
                  backgroundImage: `linear-gradient(90deg, ${COLORS.brand}, ${COLORS.brand2})`,
                  borderRadius: 999,
                  padding: "6px 30px 9px",
                  whiteSpace: "nowrap",
                }}
              >
                {edition}
              </div>
            ) : null}
            <div>{countText ?? t.countText(stories.length)}</div>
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
          <SubscribeHint style={{ marginTop: 12 }} />
        </Enter>
      </div>
    </AbsoluteFill>
  );
};
