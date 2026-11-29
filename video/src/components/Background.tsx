import { AbsoluteFill, interpolate, useCurrentFrame } from "remotion";
import { COLORS } from "../lib/theme";

// 背景：深色漸層＋緩慢漂移的光暈與細斜紋，全部由程式產生
export const Background: React.FC<{ accent: string }> = ({ accent }) => {
  const frame = useCurrentFrame();
  const drift = interpolate(frame, [0, 600], [0, 1], {
    extrapolateRight: "extend",
  });

  return (
    <AbsoluteFill
      style={{
        background: `linear-gradient(180deg, ${COLORS.bgTop} 0%, ${COLORS.bgBottom} 100%)`,
        overflow: "hidden",
      }}
    >
      {/* 右上光暈 */}
      <div
        style={{
          position: "absolute",
          width: 1100,
          height: 1100,
          borderRadius: "50%",
          left: 380 + Math.sin(drift * Math.PI) * 60,
          top: -420 + Math.cos(drift * Math.PI) * 40,
          background: `radial-gradient(circle, ${accent}55 0%, ${accent}00 65%)`,
        }}
      />
      {/* 左下光暈 */}
      <div
        style={{
          position: "absolute",
          width: 1200,
          height: 1200,
          borderRadius: "50%",
          left: -620 + Math.cos(drift * Math.PI) * 50,
          top: 1050 + Math.sin(drift * Math.PI) * 50,
          background: `radial-gradient(circle, ${COLORS.brand}33 0%, ${COLORS.brand}00 65%)`,
        }}
      />
      {/* 細斜紋質感 */}
      <AbsoluteFill
        style={{
          backgroundImage:
            "repeating-linear-gradient(135deg, rgba(255,255,255,0.025) 0px, rgba(255,255,255,0.025) 2px, transparent 2px, transparent 26px)",
          backgroundPosition: `${drift * 52}px 0px`,
        }}
      />
    </AbsoluteFill>
  );
};
