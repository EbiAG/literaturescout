/**
 * A small block parser for the Obsidian flavour the paper notes use
 * (contracts/paper-note.md "Obsidian syntax the renderer must handle").
 * Inline text is kept as markdown and rendered by components/notes/Inline.
 *
 * Handled: ATX headings with a `%% fold %%` marker, paragraphs, bullet and
 * numbered lists nested by tabs or spaces (task items too), callouts
 * `> [!kind]-` / `> [!kind]+` with a title and a nested body, pipe tables,
 * horizontal rules, `%% … %%` comments (hidden). Not handled: fenced code
 * (none in the samples; shown as a paragraph), block references, Dataview.
 */

export type ListItem = { text: string; task: boolean | null; children: Block[] };

export type Block =
  | { type: "heading"; level: number; text: string; fold: boolean; id: string }
  | { type: "para"; text: string }
  | { type: "list"; ordered: boolean; items: ListItem[] }
  | { type: "callout"; kind: string; open: boolean; title: string; body: Block[] }
  | { type: "table"; header: string[]; rows: string[][] }
  | { type: "hr" };

const FRONTMATTER_RE = /^﻿?---\r?\n[\s\S]*?\r?\n---\r?\n/;
const COMMENT_RE = /%%[^%]*?%%/g;
const FOLD_RE = /%%\s*fold\s*%%/;
const HEADING_RE = /^(#{1,6})\s+(.*?)\s*#*\s*$/;
const LIST_RE = /^([ \t]*)([-*+]|\d+[.)])\s+(.*)$/;
const CALLOUT_HEAD_RE = /^\[!([\w-]+)\]([-+]?)\s*(.*)$/;
const HR_RE = /^(?:-{3,}|\*{3,}|_{3,})\s*$/;
const TABLE_SEP_RE = /^\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/;

/** Strip the YAML frontmatter and normalise line endings. */
export function stripFrontmatter(text: string): string {
  return text.replace(/\r\n?/g, "\n").replace(FRONTMATTER_RE, "");
}

export function parseMarkdown(text: string): Block[] {
  const lines = stripFrontmatter(text).split("\n");
  return parseLines(lines);
}

export function slugify(s: string): string {
  return s
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, "-")
    .replace(/^-+|-+$/g, "");
}

function stripComments(line: string): { text: string; fold: boolean } {
  const fold = FOLD_RE.test(line);
  return { text: line.replace(COMMENT_RE, "").replace(/\s+$/, ""), fold };
}

function indentWidth(ws: string): number {
  let w = 0;
  for (const ch of ws) w += ch === "\t" ? 4 : 1;
  return w;
}

function parseLines(raw: string[]): Block[] {
  const blocks: Block[] = [];
  const lines = raw.map((l) => stripComments(l));
  let i = 0;
  const usedIds = new Map<string, number>();

  while (i < lines.length) {
    const { text, fold } = lines[i];
    if (!text.trim()) {
      i++;
      continue;
    }

    // callout / blockquote
    if (text.startsWith(">")) {
      const inner: string[] = [];
      while (i < lines.length && lines[i].text.startsWith(">")) {
        inner.push(lines[i].text.replace(/^>\s?/, ""));
        i++;
      }
      const head = CALLOUT_HEAD_RE.exec(inner[0] ?? "");
      if (head) {
        blocks.push({
          type: "callout",
          kind: head[1].toLowerCase(),
          open: head[2] !== "-",
          title: head[3].trim(),
          body: parseLines(inner.slice(1)),
        });
      } else {
        blocks.push({ type: "callout", kind: "quote", open: true, title: "", body: parseLines(inner) });
      }
      continue;
    }

    const h = HEADING_RE.exec(text);
    if (h) {
      const title = h[2].trim();
      let id = slugify(title) || "section";
      const n = usedIds.get(id) ?? 0;
      usedIds.set(id, n + 1);
      if (n) id = `${id}-${n + 1}`;
      blocks.push({ type: "heading", level: h[1].length, text: title, fold, id });
      i++;
      continue;
    }

    if (HR_RE.test(text)) {
      blocks.push({ type: "hr" });
      i++;
      continue;
    }

    // table: a header row followed by a separator row
    if (text.includes("|") && i + 1 < lines.length && TABLE_SEP_RE.test(lines[i + 1].text)) {
      const header = splitRow(text);
      i += 2;
      const rows: string[][] = [];
      while (i < lines.length && lines[i].text.includes("|") && lines[i].text.trim()) {
        rows.push(splitRow(lines[i].text));
        i++;
      }
      blocks.push({ type: "table", header, rows });
      continue;
    }

    const li = LIST_RE.exec(text);
    if (li) {
      const [items, next] = parseList(lines, i);
      blocks.push({ type: "list", ordered: /\d/.test(li[2]), items });
      i = next;
      continue;
    }

    // paragraph: consecutive non-blank lines that start nothing else
    const para: string[] = [text.trim()];
    i++;
    while (i < lines.length) {
      const t = lines[i].text;
      if (!t.trim() || t.startsWith(">") || HEADING_RE.test(t) || LIST_RE.test(t) || HR_RE.test(t)) break;
      para.push(t.trim());
      i++;
    }
    blocks.push({ type: "para", text: para.join("\n") });
  }
  return blocks;
}

function splitRow(line: string): string[] {
  return line
    .trim()
    .replace(/^\|/, "")
    .replace(/\|$/, "")
    .split("|")
    .map((c) => c.trim());
}

/** Parse a (possibly nested) list starting at `start`; returns items and the next index. */
function parseList(lines: { text: string; fold: boolean }[], start: number): [ListItem[], number] {
  type Frame = { indent: number; items: ListItem[] };
  const root: ListItem[] = [];
  const stack: Frame[] = [];
  let i = start;
  let baseIndent: number | null = null;

  while (i < lines.length) {
    const text = lines[i].text;
    if (!text.trim()) {
      // a blank line ends the list unless another item follows directly
      const nxt = lines[i + 1]?.text ?? "";
      if (LIST_RE.test(nxt) && indentWidth(/^[ \t]*/.exec(nxt)![0]) >= (baseIndent ?? 0)) {
        i++;
        continue;
      }
      break;
    }
    const m = LIST_RE.exec(text);
    if (!m) {
      // continuation line of the previous item (indented text)
      if (/^[ \t]+\S/.test(text) && stack.length) {
        const frame = stack[stack.length - 1];
        const last = frame.items[frame.items.length - 1];
        last.text += `\n${text.trim()}`;
        i++;
        continue;
      }
      break;
    }
    const indent = indentWidth(m[1]);
    if (baseIndent === null) baseIndent = indent;
    if (indent < baseIndent) break;

    let body = m[3];
    let task: boolean | null = null;
    const tm = /^\[([ xX])\]\s+(.*)$/.exec(body);
    if (tm) {
      task = tm[1] !== " ";
      body = tm[2];
    }
    const item: ListItem = { text: body, task, children: [] };

    while (stack.length && indent < stack[stack.length - 1].indent) stack.pop();
    if (!stack.length) {
      stack.push({ indent, items: root });
    } else if (indent > stack[stack.length - 1].indent) {
      const parent = stack[stack.length - 1].items;
      const last = parent[parent.length - 1];
      const nested: ListItem[] = [];
      last.children.push({ type: "list", ordered: /\d/.test(m[2]), items: nested });
      stack.push({ indent, items: nested });
    }
    stack[stack.length - 1].items.push(item);
    i++;
  }
  return [root, i];
}

/** Group top-level blocks into sections by `##` headings (level 2 only; the H1 is the note title). */
export type Section = { heading: Extract<Block, { type: "heading" }> | null; blocks: Block[] };

export function splitSections(blocks: Block[]): Section[] {
  const out: Section[] = [];
  let cur: Section = { heading: null, blocks: [] };
  for (const b of blocks) {
    if (b.type === "heading" && b.level === 2) {
      if (cur.heading || cur.blocks.length) out.push(cur);
      cur = { heading: b, blocks: [] };
    } else {
      cur.blocks.push(b);
    }
  }
  if (cur.heading || cur.blocks.length) out.push(cur);
  return out;
}
