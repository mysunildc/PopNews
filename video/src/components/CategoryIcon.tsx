import type { CategoryKey } from "../lib/theme";

// 類別圖示：24×24 線條圖，全部手寫 SVG，不用外部圖檔
const PATHS: Record<CategoryKey, React.ReactNode> = {
  // 政治：議會建築
  politics: (
    <>
      <path d="M3 9l9-5 9 5" />
      <path d="M5 10v8M9.5 10v8M14.5 10v8M19 10v8" />
      <path d="M3 20h18" />
    </>
  ),
  // 社會：兩個人
  society: (
    <>
      <circle cx="9" cy="8" r="3" />
      <path d="M3.5 19c.6-3.4 2.8-5 5.5-5s4.9 1.6 5.5 5" />
      <circle cx="16.5" cy="9" r="2.4" />
      <path d="M15.5 14.2c2.6-.3 4.5 1.2 5 4.3" />
    </>
  ),
  // 生活：太陽
  life: (
    <>
      <circle cx="12" cy="12" r="4" />
      <path d="M12 2.5v2.5M12 19v2.5M2.5 12H5M19 12h2.5M5.3 5.3l1.8 1.8M16.9 16.9l1.8 1.8M5.3 18.7l1.8-1.8M16.9 7.1l1.8-1.8" />
    </>
  ),
  // 國際：地球
  world: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M3 12h18" />
      <path d="M12 3c2.6 2.6 3.8 5.6 3.8 9s-1.2 6.4-3.8 9c-2.6-2.6-3.8-5.6-3.8-9S9.4 5.6 12 3z" />
    </>
  ),
  // 財經：長條圖
  finance: (
    <>
      <path d="M4 20V11M10 20V6M16 20v-6M21 20H3" />
      <path d="M4 7l6-3 6 5 5-3" />
    </>
  ),
  // 科技：晶片
  tech: (
    <>
      <rect x="6" y="6" width="12" height="12" rx="2" />
      <rect x="9.5" y="9.5" width="5" height="5" rx="1" />
      <path d="M9 3v3M15 3v3M9 18v3M15 18v3M3 9h3M3 15h3M18 9h3M18 15h3" />
    </>
  ),
  // 運動：球
  sports: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 3v18M3 12h18" />
      <path d="M5.6 5.6c3.5 3.5 3.5 9.3 0 12.8M18.4 5.6c-3.5 3.5-3.5 9.3 0 12.8" />
    </>
  ),
  // 娛樂：星星
  entertainment: (
    <path d="M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1-4.4-4.3 6.1-.9z" />
  ),
  // 其他：報紙
  general: (
    <>
      <rect x="3.5" y="4.5" width="17" height="15" rx="2" />
      <path d="M7 9h10M7 12.5h10M7 16h6" />
    </>
  ),
};

export const CategoryIcon: React.FC<{
  category: CategoryKey;
  size: number;
  color: string;
}> = ({ category, size, color }) => (
  <svg
    width={size}
    height={size}
    viewBox="0 0 24 24"
    fill="none"
    stroke={color}
    strokeWidth={2}
    strokeLinecap="round"
    strokeLinejoin="round"
  >
    {PATHS[category]}
  </svg>
);
