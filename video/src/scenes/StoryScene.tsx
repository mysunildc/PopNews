import {
  AbsoluteFill,
  Img,
  interpolate,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { Background } from "../components/Background";
import { BrandBar } from "../components/BrandBar";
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
} from "../lib/theme";
import { balanceTwoLines, textWidth, wrapText } from "../lib/wrap";
import { useStrings } from "../lib/i18n";
import type { Chart, Segment } from "../schema";

// 內容區下緣：留給字幕框（字幕框約在 y 1330–1516）
const CONTENT_BOTTOM = 1300;

// 標題：放得下就縮字排成一行；太長才分兩行，在空白或詞的邊界換行，不讓單一個字掉到第二行
const HEADLINE_MAX = 100;
const HEADLINE_MIN_ONE_LINE = 76;
const HEADLINE_MIN = 60;
const headlineLayout = (text: string) => {
  const fit = (width: number) => Math.min(HEADLINE_MAX, Math.floor(SAFE_WIDTH / width));
  const oneLine = fit(textWidth(text.trim()));
  const two = oneLine >= HEADLINE_MIN_ONE_LINE ? null : balanceTwoLines(text);
  const lines = two ?? [text.trim()];
  const size = fit(Math.max(...lines.map(textWidth)));
  if (size >= HEADLINE_MIN) return { lines, size };
  // 兩行還放不下的超長標題：用最小字級排成三行以上，不讓字超出畫面
  return { lines: wrapText(text, Math.floor(SAFE_WIDTH / HEADLINE_MIN), 3), size: HEADLINE_MIN };
};

const Headline: React.FC<{ text: string }> = ({ text }) => {
  const { lines, size } = headlineLayout(text);
  return (
    <div
      style={{
        fontSize: size,
        fontWeight: 900,
        lineHeight: 1.2,
        color: COLORS.text,
        whiteSpace: "nowrap",
      }}
    >
      {lines.map((line, i) => (
        <div key={i}>{line}</div>
      ))}
    </div>
  );
};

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

// 新聞照片卡：照片只取原圖的一部分（pipeline/fetch_images.py 已裁好），右下角標出處
const PHOTO_HEIGHT = 400;

// 數值顯示：整數加千分位，小數照原樣
const formatValue = (v: number) =>
  Number.isInteger(v) ? v.toLocaleString("en-US") : String(v);

// 自製長條圖卡：和照片卡同一個位置、同樣高度；長條從 startFrame 開始長出來
const ChartCard: React.FC<{ chart: Chart; color: string; startFrame: number }> = ({
  chart,
  color,
  startFrame,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = useStrings();
  const max = Math.max(...chart.items.map((i) => i.value), 1e-9);
  const rowHeight = [0, 0, 100, 82, 60][chart.items.length] ?? 60;
  return (
    <div
      style={{
        width: "100%",
        height: PHOTO_HEIGHT,
        boxSizing: "border-box",
        padding: "22px 28px 16px",
        borderRadius: 26,
        backgroundColor: "rgba(12,18,38,0.94)",
        border: `2px solid ${COLORS.cardBorder}`,
        borderBottom: `8px solid ${color}`,
        display: "flex",
        flexDirection: "column",
      }}
    >
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline" }}>
        <div style={{ fontSize: 40, fontWeight: 900, color: COLORS.text }}>{chart.title}</div>
        <div style={{ fontSize: 28, fontWeight: 600, color: COLORS.textDim }}>{t.unit(chart.unit)}</div>
      </div>
      <div style={{ flex: 1, display: "flex", flexDirection: "column", justifyContent: "center", gap: 14 }}>
        {chart.items.map((item, i) => {
          const grow = spring({
            frame: frame - startFrame - i * Math.round(0.15 * fps),
            fps,
            config: { damping: 200 },
            durationInFrames: Math.round(0.8 * fps),
          });
          return (
            <div key={i} style={{ display: "flex", alignItems: "center", gap: 18, height: rowHeight }}>
              <div
                style={{
                  flexShrink: 0,
                  width: 250,
                  fontSize: 34,
                  fontWeight: 700,
                  lineHeight: 1.15,
                  color: COLORS.text,
                  textAlign: "right",
                  whiteSpace: "nowrap",
                }}
              >
                {item.label}
              </div>
              <div style={{ flex: 1, display: "flex", alignItems: "center", gap: 14 }}>
                <div
                  style={{
                    width: `${Math.max(2, (item.value / max) * 62 * grow)}%`,
                    height: rowHeight - 22,
                    borderRadius: 10,
                    backgroundColor: color,
                    opacity: i === 0 ? 1 : 0.72,
                  }}
                />
                <div
                  style={{
                    fontSize: 38,
                    fontWeight: 900,
                    color: COLORS.text,
                    fontVariantNumeric: "tabular-nums",
                    opacity: grow,
                  }}
                >
                  {formatValue(item.value)}
                </div>
              </div>
            </div>
          );
        })}
      </div>
      <div style={{ fontSize: 24, fontWeight: 600, color: COLORS.textFaint, textAlign: "right" }}>
        {t.chartNote}
      </div>
    </div>
  );
};
const Photo: React.FC<{ src: string; credit?: string; color: string }> = ({ src, credit, color }) => {
  const t = useStrings();
  return (
  <div
    style={{
      position: "relative",
      width: "100%",
      height: PHOTO_HEIGHT,
      borderRadius: 26,
      overflow: "hidden",
      border: `2px solid ${COLORS.cardBorder}`,
      borderBottom: `8px solid ${color}`,
    }}
  >
    <Img
      src={/^https?:/.test(src) ? src : staticFile(src)}
      style={{ width: "100%", height: "100%", objectFit: "cover" }}
    />
    {credit ? (
      <div
        style={{
          position: "absolute",
          right: 0,
          bottom: 0,
          padding: "6px 18px",
          borderTopLeftRadius: 16,
          backgroundColor: "rgba(10,15,31,0.78)",
          color: COLORS.text,
          fontSize: 28,
          fontWeight: 600,
        }}
      >
        {t.photo(credit)}
      </div>
    ) : null}
  </div>
  );
};

export const StoryScene: React.FC<{
  segment: Segment;
  index: number;
  total: number;
  date: string;
  durationInFrames: number;
}> = ({ segment, index, total, date, durationInFrames }) => {
  const { fps } = useVideoConfig();
  const t = useStrings();
  const color = categoryColor(segment.category);
  // 有照片時版面較擠，重點字卡只放前兩張
  const frame = useCurrentFrame();
  const hasPhoto = Boolean(segment.imageSrc);
  const hasMedia = hasPhoto || Boolean(segment.chart);
  const keyPoints = (segment.keyPoints ?? []).slice(0, hasMedia ? 2 : 3);
  // 照片和圖表共用同一格：兩者都有時前半段放照片、後半段換成圖表
  const mediaAt = Math.round(0.3 * fps);
  const chartAt = hasPhoto ? Math.round(durationInFrames * 0.5) : mediaAt;
  const fade = Math.round(0.4 * fps);
  const chartOpacity = hasPhoto
    ? interpolate(frame, [chartAt, chartAt + fade], [0, 1], {
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
      })
    : 1;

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
          gap: hasMedia ? 28 : 40,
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
              {segment.category ?? t.newsFallback}
            </div>
            <div
              style={{
                fontSize: 34,
                fontWeight: 700,
                color: COLORS.textDim,
                fontVariantNumeric: "tabular-nums",
              }}
            >
              {t.storyOf(index + 1, total)}
            </div>
          </div>
        </Enter>
        <Enter delay={Math.round(0.15 * fps)}>
          <Headline text={segment.headline ?? ""} />
        </Enter>
        {hasMedia ? (
          <Enter delay={mediaAt}>
            <div style={{ position: "relative", height: PHOTO_HEIGHT }}>
              {segment.imageSrc ? (
                <div style={{ opacity: segment.chart ? 1 - chartOpacity : 1 }}>
                  <Photo src={segment.imageSrc} credit={segment.imageCredit} color={color} />
                </div>
              ) : null}
              {segment.chart ? (
                <div style={{ position: "absolute", inset: 0, opacity: chartOpacity }}>
                  <ChartCard chart={segment.chart} color={color} startFrame={chartAt + (hasPhoto ? fade : Math.round(0.4 * fps))} />
                </div>
              ) : null}
            </div>
          </Enter>
        ) : null}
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
