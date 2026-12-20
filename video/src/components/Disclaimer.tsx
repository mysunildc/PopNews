import { COLORS, FONT_FAMILY, SAFE, SAFE_WIDTH, VIDEO } from "../lib/theme";

import { useStrings } from "../lib/i18n";

const textStyle: React.CSSProperties = {
  fontFamily: FONT_FAMILY,
  fontSize: 28,
  fontWeight: 500,
  color: COLORS.textFaint,
  letterSpacing: 2,
  textAlign: "center",
};

// 片尾小字：AI 合成語音聲明
// inline：放在版面流裡；否則絕對定位在底部 20% 之上（避免被 Shorts 標題蓋住）
export const Disclaimer: React.FC<{ inline?: boolean; bottomOffset?: number }> = ({
  inline = false,
  bottomOffset = 30,
}) => {
  const TEXT = useStrings().disclaimer;
  return inline ? (
    <div style={textStyle}>{TEXT}</div>
  ) : (
    <div
      style={{
        ...textStyle,
        position: "absolute",
        left: SAFE.left,
        width: SAFE_WIDTH,
        bottom: VIDEO.height - SAFE.bottom + bottomOffset,
      }}
    >
      {TEXT}
    </div>
  );
};
