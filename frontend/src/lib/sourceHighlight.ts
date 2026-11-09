// Both extraction and detection offsets count Unicode code points, not UTF-16 units.
export function evidenceParts(
  text: string,
  quote: string,
  start?: number,
  end?: number,
) {
  const chars = Array.from(text);
  if (
    quote &&
    Number.isInteger(start) &&
    Number.isInteger(end) &&
    start! >= 0 &&
    end! > start! &&
    end! <= chars.length &&
    chars.slice(start, end).join("") === quote
  ) {
    return {
      before: chars.slice(0, start).join(""),
      quote,
      after: chars.slice(end).join(""),
      matched: true,
    };
  }
  // Exact matching only: do not suggest that an unrelated source span is evidence.
  const index = quote ? text.indexOf(quote) : -1;
  return index < 0
    ? { before: text, quote: "", after: "", matched: false }
    : {
        before: text.slice(0, index),
        quote,
        after: text.slice(index + quote.length),
        matched: true,
      };
}
