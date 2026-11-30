/**
 * Highlight categories (contracts/paper-note.md "Symbols and colours",
 * DESIGN.md "Note symbols"). The note template starts each item with a
 * symbol; the app strips it and shows the category colour instead.
 */

export type Category = "main" | "question" | "result" | "important" | "weakness" | "definition" | "future" | "method";

export const CATEGORY_NAME: Record<Category, string> = {
  main: "Main ideas and conclusions",
  question: "Questions and hypotheses",
  result: "Results",
  important: "Important",
  weakness: "Weaknesses and caveats",
  definition: "Definitions and concepts",
  future: "Future directions and project ideas",
  method: "Methods",
};

/** CSS variable for the category colour (index.css `--hl-*`). */
export function categoryVar(c: Category): string {
  return `var(--hl-${c})`;
}

/** Line-leading symbol -> category. `¿` (inferences) and `^` (citations) have none. */
export const SYMBOL_CATEGORY: Record<string, Category | null> = {
  $: "main",
  "?": "question",
  "€": "result",
  "&": "important",
  "!": "weakness",
  "~": "definition",
  "@": "future",
  "%": "method",
  "¿": null,
  "^": null,
};

const SYMBOL_RE = /^([$?€&!~@%¿^])\s+/;

/** Split "€  🤖 Some quote" into its symbol (if any) and the rest. */
export function splitSymbol(text: string): { symbol: string | null; category: Category | null; rest: string } {
  const m = SYMBOL_RE.exec(text);
  if (!m) return { symbol: null, category: null, rest: text };
  return { symbol: m[1], category: SYMBOL_CATEGORY[m[1]] ?? null, rest: text.slice(m[0].length) };
}

/** Category from a group or heading name such as "❔ Questions and hypotheses" or "⛔ Key issues". */
export function categoryFromName(name: string): Category | null {
  const n = stripEmoji(name).toLowerCase();
  if (/main idea|conclusion/.test(n)) return "main";
  if (/question|hypoth/.test(n)) return "question";
  if (/result|inconsisten/.test(n)) return "result";
  if (/important/.test(n)) return "important";
  if (/weakness|caveat|key issue/.test(n)) return "weakness";
  if (/defin|concept/.test(n)) return "definition";
  if (/future|project idea/.test(n)) return "future";
  if (/method/.test(n)) return "method";
  return null;
}

const EMOJI_RE = /^(?:[\p{Extended_Pictographic}\p{Emoji_Presentation}️‍⃣]|\p{Emoji_Modifier})+\s*/u;

/** "💡 Main ideas and conclusions" -> "Main ideas and conclusions". */
export function stripEmoji(s: string): string {
  return s.replace(EMOJI_RE, "").trim();
}
