import { AbsoluteFill, Series, useVideoConfig } from "remotion";
import { Background } from "../components/Background";
import { BrandBar } from "../components/BrandBar";
import { Disclaimer } from "../components/Disclaimer";
import { Enter } from "../components/Enter";
import { Phrases } from "../components/Phrases";
import { useStrings } from "../lib/i18n";
import { COLORS, FONT_FAMILY, SAFE, SAFE_WIDTH } from "../lib/theme";
import {
  SOURCES_LAYOUT as L,
  paginateSources,
  sourcesPageFrames,
} from "../lib/timing";
import type { Source } from "../schema";

// 媒體名稱給固定顏色，方便辨識
const OUTLET_COLORS = ["#4D96FF", "#FF9F1C", "#2EC4B6", "#FF4D5E", "#A66CFF", "#FFD23F"];
const outletColor = (outlet: string, all: string[]) =>
  OUTLET_COLORS[all.indexOf(outlet) % OUTLET_COLORS.length];

const SourcesPage: React.FC<{
  page: Source[];
  pageIndex: number;
  pageCount: number;
  totalSources: number;
  outlets: string[];
  date: string;
}> = ({ page, pageIndex, pageCount, totalSources, outlets, date }) => {
  const { fps } = useVideoConfig();
  const t = useStrings();
  return (
    <AbsoluteFill style={{ fontFamily: FONT_FAMILY }}>
      <Background accent="#4D96FF" />
      <BrandBar date={date} />
      {/* 標題列 */}
      <div
        style={{
          position: "absolute",
          left: SAFE.left,
          top: 250,
          width: SAFE_WIDTH,
          display: "flex",
          alignItems: "baseline",
          justifyContent: "space-between",
        }}
      >
        <div style={{ fontSize: 68, fontWeight: 900, color: COLORS.text }}>
          {t.sources}
        </div>
        <div
          style={{
            fontSize: 32,
            fontWeight: 700,
            color: COLORS.textDim,
            fontVariantNumeric: "tabular-nums",
          }}
        >
          {t.sourcesTotal(totalSources)}
          {pageCount > 1 ? (
            <span style={{ marginLeft: 24 }}>
              {t.page(pageIndex + 1, pageCount)}
            </span>
          ) : null}
        </div>
      </div>
      {/* 來源清單 */}
      <div
        style={{
          position: "absolute",
          left: SAFE.left,
          top: L.listTop,
          width: SAFE_WIDTH,
          height: L.listBottom - L.listTop,
          display: "flex",
          flexDirection: "column",
          gap: L.itemGap,
          overflow: "hidden",
        }}
      >
        {page.map((s, i) => {
          const color = outletColor(s.outlet, outlets);
          return (
            <Enter key={i} delay={Math.round(i * 0.06 * fps)} distance={20}>
              <div
                style={{
                  display: "flex",
                  gap: L.accentGap,
                  padding: `${L.itemPaddingY}px ${L.cardPaddingX}px`,
                  borderRadius: 18,
                  backgroundColor: COLORS.card,
                  border: `1px solid ${COLORS.cardBorder}`,
                  boxSizing: "border-box",
                }}
              >
                <div
                  style={{
                    flexShrink: 0,
                    width: L.accentWidth,
                    borderRadius: 4,
                    backgroundColor: color,
                  }}
                />
                <div style={{ display: "flex", flexDirection: "column", gap: L.outletGap }}>
                  <div
                    style={{
                      fontSize: L.outletFont,
                      lineHeight: `${L.outletLine}px`,
                      fontWeight: 800,
                      color,
                    }}
                  >
                    {s.outlet}
                  </div>
                  <div
                    style={{
                      fontSize: L.titleFont,
                      lineHeight: L.titleLineHeight,
                      fontWeight: 500,
                      color: COLORS.text,
                      lineBreak: "strict",
                      overflowWrap: "anywhere",
                    }}
                  >
                    <Phrases text={s.title} />
                  </div>
                </div>
              </div>
            </Enter>
          );
        })}
      </div>
      <Disclaimer />
    </AbsoluteFill>
  );
};

// 新聞來源卡：內容太多時自動分頁，每頁完整顯示
export const SourcesScene: React.FC<{ sources: Source[]; date: string }> = ({
  sources,
  date,
}) => {
  const { fps } = useVideoConfig();
  const pages = paginateSources(sources);
  const outlets = [...new Set(sources.map((s) => s.outlet))];
  return (
    <Series>
      {pages.map((page, i) => (
        <Series.Sequence
          key={i}
          name={`來源第 ${i + 1} 頁`}
          durationInFrames={sourcesPageFrames(page, fps)}
        >
          <SourcesPage
            page={page}
            pageIndex={i}
            pageCount={pages.length}
            totalSources={sources.length}
            outlets={outlets}
            date={date}
          />
        </Series.Sequence>
      ))}
    </Series>
  );
};
