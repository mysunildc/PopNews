import { createContext, useContext } from "react";
import { useLang } from "../lib/i18n";
import { COLORS, FONT_FAMILY, SAFE, SAFE_WIDTH, formatDate } from "../lib/theme";

// 節目名（早報、晚報、一週回顧）。由 PopNewsVideo 提供，品牌列顯示在 PopNews 旁邊
export const EditionContext = createContext("");

// 品牌圖示：漸層圓角方塊＋白色對話泡泡（純 SVG）
export const BrandMark: React.FC<{ size: number }> = ({ size }) => (
  <svg width={size} height={size} viewBox="0 0 64 64">
    <defs>
      <linearGradient id="pn-mark" x1="0" y1="0" x2="1" y2="1">
        <stop offset="0" stopColor={COLORS.brand} />
        <stop offset="1" stopColor={COLORS.brand2} />
      </linearGradient>
    </defs>
    <rect x="0" y="0" width="64" height="64" rx="16" fill="url(#pn-mark)" />
    <path
      d="M16 18h32a6 6 0 0 1 6 6v14a6 6 0 0 1-6 6H30l-9 8v-8h-5a6 6 0 0 1-6-6V24a6 6 0 0 1 6-6z"
      fill="#fff"
    />
    <circle cx="24" cy="31" r="3.2" fill={COLORS.brand} />
    <circle cx="32" cy="31" r="3.2" fill={COLORS.brand} />
    <circle cx="40" cy="31" r="3.2" fill={COLORS.brand2} />
  </svg>
);

// 頂部品牌列：左邊 PopNews，右邊日期（右緣停在安全區內）
export const BrandBar: React.FC<{ date: string }> = ({ date }) => {
  const lang = useLang();
  const d = formatDate(date, lang);
  const edition = useContext(EditionContext);
  return (
    <div
      style={{
        position: "absolute",
        left: SAFE.left,
        top: SAFE.top,
        width: SAFE_WIDTH,
        height: 72,
        display: "flex",
        alignItems: "center",
        justifyContent: "space-between",
        fontFamily: FONT_FAMILY,
      }}
    >
      <div style={{ display: "flex", alignItems: "center", gap: 18 }}>
        <BrandMark size={64} />
        <div
          style={{
            fontSize: 50,
            fontWeight: 900,
            color: COLORS.text,
            letterSpacing: -0.5,
          }}
        >
          PopNews
        </div>
        {edition ? (
          <div
            style={{
              fontSize: 38,
              fontWeight: 900,
              color: COLORS.bgTop,
              backgroundImage: `linear-gradient(90deg, ${COLORS.brand}, ${COLORS.brand2})`,
              borderRadius: 999,
              padding: "4px 22px 7px",
              whiteSpace: "nowrap",
            }}
          >
            {edition}
          </div>
        ) : null}
      </div>
      <div
        style={{
          fontSize: 34,
          fontWeight: 600,
          color: COLORS.textDim,
          fontVariantNumeric: "tabular-nums",
        }}
      >
        {lang === "en" ? `${d.short}, ${d.dotted}` : `${d.dotted} ${d.short}`}
      </div>
    </div>
  );
};
