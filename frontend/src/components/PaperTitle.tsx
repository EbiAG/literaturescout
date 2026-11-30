import { Fragment, type ReactNode } from "react";

/**
 * Paper titles from Zotero, Crossref and some feeds carry a little markup
 * (`<i>Polistes fuscatus</i>`, `CO<sub>2</sub>`). Italic, bold, sub- and
 * superscript are rendered; any other tag is dropped. Never HTML injection:
 * the text goes through React as text.
 */
const TAG = /<\s*(\/?)\s*(i|em|b|strong|sub|sup|[a-z][a-z0-9]*)\b[^>]*>/gi;
const KEPT: Record<string, "i" | "b" | "sub" | "sup"> = { i: "i", em: "i", b: "b", strong: "b", sub: "sub", sup: "sup" };

export function plainTitle(title: string): string {
  return title.replace(TAG, "").replace(/\s+/g, " ").trim();
}

export function PaperTitle({ title }: { title: string }) {
  if (!title.includes("<")) return <>{title}</>;
  const out: ReactNode[] = [];
  let open: "i" | "b" | "sub" | "sup" | null = null;
  let buf = "";
  let last = 0;
  const flush = () => {
    if (!buf) return;
    const k = out.length;
    out.push(open ? wrap(open, buf, k) : <Fragment key={k}>{buf}</Fragment>);
    buf = "";
  };
  for (const m of title.matchAll(TAG)) {
    buf += title.slice(last, m.index);
    last = (m.index ?? 0) + m[0].length;
    const kind = KEPT[m[2].toLowerCase()];
    if (!kind) continue; // an unknown tag: dropped, its text kept
    flush();
    open = m[1] ? null : kind;
  }
  buf += title.slice(last);
  flush();
  return <>{out}</>;
}

function wrap(kind: "i" | "b" | "sub" | "sup", text: string, key: number) {
  if (kind === "i") return <i key={key}>{text}</i>;
  if (kind === "b") return <b key={key}>{text}</b>;
  if (kind === "sub") return <sub key={key}>{text}</sub>;
  return <sup key={key}>{text}</sup>;
}
