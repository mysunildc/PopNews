import { AbsoluteFill, useVideoConfig } from "remotion";
import { Background } from "../components/Background";
import { BrandBar, BrandMark } from "../components/BrandBar";
import { Disclaimer } from "../components/Disclaimer";
import { Enter } from "../components/Enter";
import { SubscribeHint } from "../components/SubscribeHint";
import { useStrings } from "../lib/i18n";
import { COLORS, FONT_FAMILY, SAFE, SAFE_WIDTH } from "../lib/theme";

// 結尾：感謝收看＋明天見＋AI 合成語音聲明
export const OutroScene: React.FC<{ date: string; top?: string; bye?: string }> = ({ date, top, bye }) => {
  const { fps } = useVideoConfig();
  const t = useStrings();
  return (
    <AbsoluteFill style={{ fontFamily: FONT_FAMILY }}>
      <Background accent={COLORS.brand} />
      <BrandBar date={date} />
      <div
        style={{
          position: "absolute",
          left: SAFE.left,
          top: 420,
          width: SAFE_WIDTH,
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          gap: 30,
          textAlign: "center",
        }}
      >
        <Enter delay={0}>
          <BrandMark size={180} />
        </Enter>
        <Enter delay={Math.round(0.2 * fps)}>
          <div style={{ fontSize: 56, fontWeight: 700, color: COLORS.textDim }}>
            {top ?? t.outroTop}
          </div>
        </Enter>
        <Enter delay={Math.round(0.35 * fps)}>
          <div
            style={{
              fontSize: 128,
              fontWeight: 900,
              lineHeight: 1,
              color: COLORS.text,
            }}
          >
            PopNews
          </div>
        </Enter>
        <Enter delay={Math.round(0.6 * fps)}>
          <div
            style={{
              marginTop: 20,
              padding: "16px 48px",
              borderRadius: 60,
              backgroundColor: COLORS.brand,
              fontSize: 64,
              fontWeight: 900,
              color: COLORS.text,
            }}
          >
            {bye ?? t.outroBye}
          </div>
        </Enter>
        <Enter delay={Math.round(0.8 * fps)}>
          <SubscribeHint />
        </Enter>
        <Enter delay={Math.round(1.0 * fps)} style={{ marginTop: 40 }}>
          <Disclaimer inline />
        </Enter>
      </div>
    </AbsoluteFill>
  );
};
