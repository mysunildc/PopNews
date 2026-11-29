// 中文換行優化：在空白與「：、，；」後面切成片語，短片語用 inline-block 盡量不被拆開，
// 避免出現單一個字掉到下一行（例如「…國民黨11 / 席」）。
// 長片語（超過 LONG_PHRASE_CHARS 字）改成一般行內文字自然換行，避免整段被推到新行、留下大片空白。
export const LONG_PHRASE_CHARS = 12;

export const splitPhrases = (text: string): string[] =>
  text.match(/[^\s：、，；]+[：、，；]?\s*|\s+/g) ?? [text];

export const isLongPhrase = (phrase: string) =>
  Array.from(phrase).length > LONG_PHRASE_CHARS;

export const Phrases: React.FC<{ text: string }> = ({ text }) => {
  const parts = splitPhrases(text);
  return (
    <>
      {parts.map((p, i) => {
        const trimmed = p.trimEnd();
        if (!trimmed) return null;
        const hadSpace = trimmed.length !== p.length;
        return (
          <span
            key={i}
            style={{
              display: isLongPhrase(trimmed) ? "inline" : "inline-block",
              maxWidth: "100%",
              marginRight: hadSpace ? "0.3em" : 0,
            }}
          >
            {trimmed}
          </span>
        );
      })}
    </>
  );
};
