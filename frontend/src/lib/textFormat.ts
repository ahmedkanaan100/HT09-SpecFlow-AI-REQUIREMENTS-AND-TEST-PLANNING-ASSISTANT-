// Small text helpers for the assistant dock (Week 12).

const LIST_ITEM = /^\s*(?:[-*•]|\d+[.)])\s/;

// Guide sections are hard-wrapped; join wrapped lines so answers flow in the narrow dock, but keep paragraph
// breaks and list items. A line after a list item joins it only when indented (a wrapped continuation), so a
// following "Totals: ..." line stays on its own.
export function reflow(text: string): string {
  const out: string[] = [];
  let current: { text: string; item: boolean } | null = null;
  const flush = () => {
    if (current) out.push(current.text);
    current = null;
  };
  for (const line of text.split("\n")) {
    if (line.trim() === "") {
      flush();
      out.push("");
      continue;
    }
    const item = LIST_ITEM.test(line);
    if (current && !item && (!current.item || /^\s/.test(line))) {
      current.text += ` ${line.trim()}`;
      continue;
    }
    flush();
    current = { text: line, item };
  }
  flush();
  return out.join("\n");
}
