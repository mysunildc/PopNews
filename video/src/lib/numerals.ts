// 字幕顯示用：把旁白裡的國字數字換成阿拉伯數字（旁白本身仍是國字，給語音合成唸）。
// 例：「二零二六年十二月七日」→「2026年12月7日」、「百分之十點三六」→「10.36%」、「兩萬三千八百點」→「2萬3800點」
// 拿不準的（「一起」「第一次」「十分誇張」「三四個」「千萬不要」）一律不動。

const DIGIT: Record<string, number> = {
  零: 0, "〇": 0, 一: 1, 二: 2, 兩: 2, 三: 3, 四: 4, 五: 5, 六: 6, 七: 7, 八: 8, 九: 9,
};
const D = "一二兩三四五六七八九";
const NUM = "零〇一二兩三四五六七八九十百千萬億";
const PURE = "零〇一二三四五六七八九";

// 專有名詞等不轉的詞
const PROTECT = ["五月天", "五十嵐", "九二共識", "三三兩兩", "十全十美", "一五一十", "七七八八"];

// 單獨一個數字字（二～九、十、兩）後面接這些單位才轉
const UNITS = [
  "年", "月", "日", "號", "點", "度", "歲", "元", "塊", "成", "倍", "天", "週", "個", "小時", "分鐘", "秒",
  "名", "人", "次", "票", "席", "件", "則", "家", "支", "張", "台", "輛", "季", "樓", "坪", "%",
  "公里", "公尺", "公斤", "公分", "公噸", "美元", "日圓", "歐元",
];
// 「一」太常出現在一般詞裡（一起、一度、一天、一個），只在這些單位前才轉
const UNITS_ONE = ["月", "號", "歲", "元", "小時", "公里", "公斤", "公尺", "票", "席", "%", "美元"];

// 千位以下一節：三千六百五十、兩千零七十七、十五、兩千五（＝2500）
const SECTION = new RegExp(
  `^(?:([${D}])千)?(零)?(?:([${D}])百)?(零)?(?:([${D}])?(十))?([${D}])?$`,
);
const parseSection = (s: string): number | null => {
  if (!s) return null;
  const m = SECTION.exec(s);
  if (!m) return null;
  const [, q, z1, b, z2, t, ten, u] = m;
  if (!q && !b && !ten && !u) return null;
  let n = (q ? DIGIT[q] * 1000 : 0) + (b ? DIGIT[b] * 100 : 0) + (ten ? (t ? DIGIT[t] : 1) * 10 : 0);
  if (u) {
    // 口語省略：「兩千五」＝2500、「一百五」＝150
    if (!ten && !z2 && b) n += DIGIT[u] * 10;
    else if (!ten && !b && !z1 && !z2 && q) n += DIGIT[u] * 100;
    else n += DIGIT[u];
  }
  return n;
};

// 一整串國字數字 → 顯示文字；看不懂回傳 null
const parseRun = (run: string): string | null => {
  const chars = Array.from(run);
  if (chars.every((c) => PURE.includes(c))) {
    // 逐位唸的數字：二零二六、一一九
    if (chars.length >= 3) return chars.map((c) => DIGIT[c]).join("");
    if (chars.length === 2) {
      const [a, b] = chars.map((c) => DIGIT[c]);
      if (a === b || b === a + 1) return null; // 「一一」「三四（個）」是概數或疊字
      return `${a}${b}`;
    }
    return null;
  }
  if (!chars.some((c) => c in DIGIT) && !run.startsWith("十")) return null; // 千萬、百萬、萬
  let rest = run;
  let out = "";
  for (const big of ["億", "萬"]) {
    const i = rest.indexOf(big);
    if (i === -1) continue;
    const n = parseSection(rest.slice(0, i));
    if (n === null) return null;
    out += `${n}${big}`;
    rest = rest.slice(i + 1);
    if (big === "萬" && rest.length === 1 && D.includes(rest)) {
      return `${out}${DIGIT[rest] * 1000}`; // 「三萬五」＝3萬5000
    }
  }
  if (rest) {
    const lead = rest.startsWith("零");
    const n = parseSection(lead ? rest.slice(1) : rest);
    if (n === null) return null;
    out += out && n < 1000 ? String(n).padStart(4, "0") : String(n);
  }
  return out || null;
};

const startsWithAny = (s: string, list: string[]) => list.some((u) => s.startsWith(u));

export const toDisplayDigits = (text: string): string => {
  const held: string[] = [];
  let s = text;
  PROTECT.forEach((word) => {
    s = s.split(word).join(`\u0000${held.push(word) - 1}\u0000`);
  });
  const re = new RegExp(`(百分之)?([${NUM}]+)(?:點([${PURE}]+)(?![${NUM}分刻]))?`, "g");
  s = s.replace(re, (all, pct: string | undefined, run: string, dec: string | undefined, offset: number) => {
    const before = s.slice(0, offset);
    const after = s.slice(offset + all.length);
    if (/[數幾上好]$/u.test(before) && /^[十百千萬億]/u.test(run)) return all; // 概數：數十萬、幾十個
    const decimal = dec ? "." + Array.from(dec).map((c) => DIGIT[c]).join("") : "";
    const single = Array.from(run).length === 1;
    let num: string | null;
    if (single) {
      const lone = run === "十" ? "10" : run in DIGIT && run !== "零" && run !== "〇" ? String(DIGIT[run]) : null;
      if (lone === null) return all;
      const afterAll = dec ? after : s.slice(offset + (pct?.length ?? 0) + run.length);
      const ok =
        pct !== undefined ||
        dec !== undefined ||
        (!/(?:星期|週|禮拜|拜)$/u.test(before) &&
          (startsWithAny(afterAll, run === "一" ? UNITS_ONE : UNITS) ||
            (run === "一" && afterAll.startsWith("日") && before.endsWith("月"))));
      if (!ok) return all;
      num = lone;
    } else {
      num = parseRun(run);
    }
    if (num === null) return all;
    return pct ? `${num}${decimal}%` : `${num}${decimal}`;
  });
  held.forEach((word, i) => {
    s = s.split(`\u0000${i}\u0000`).join(word);
  });
  return s;
};

// 字幕顯示文字：數字換成阿拉伯數字；開場報日期那句在「星期」前換行
export const toDisplayText = (text: string): string =>
  toDisplayDigits(text).replace(
    /今天是(\d+)年(\d+)月(\d+)([日號])(星期.)/u,
    "今天是 $1 年 $2 月 $3 $4\n$5",
  );
