import { CHANNEL_NAME, COLORS } from "../lib/theme";

// 訂閱提示：開場與片尾共用（2026-12-14 使用者要求加在開場，12-15 同意片尾也放）
export const SubscribeHint: React.FC<{ style?: React.CSSProperties }> = ({
  style,
}) => (
  <div
    style={{
      padding: "18px 28px",
      borderRadius: 24,
      background: `linear-gradient(90deg, ${COLORS.brand} 0%, ${COLORS.brand2} 100%)`,
      color: "#FFFFFF",
      textAlign: "center",
      lineHeight: 1.3,
      ...style,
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
