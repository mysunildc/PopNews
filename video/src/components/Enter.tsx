import { spring, useCurrentFrame, useVideoConfig } from "remotion";

// 進場動畫：延遲 delay 影格後，由下往上淡入
export const Enter: React.FC<{
  delay: number;
  distance?: number;
  children: React.ReactNode;
  style?: React.CSSProperties;
}> = ({ delay, distance = 40, children, style }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const p = spring({
    frame: frame - delay,
    fps,
    config: { damping: 200 },
    durationInFrames: Math.round(0.5 * fps),
  });
  return (
    <div
      style={{
        ...style,
        opacity: p,
        translate: `0px ${(1 - p) * distance}px`,
      }}
    >
      {children}
    </div>
  );
};
