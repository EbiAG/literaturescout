import { ChevronDown } from "lucide-react";
import { Link } from "react-router-dom";
import { Swatch } from "@/components/notes/Blocks";
import { Inline, type InlineContext } from "@/components/notes/Inline";
import { type Category, categoryFromName, splitSymbol, stripEmoji } from "@/lib/categories";
import type { Block, ListItem } from "@/lib/markdown";
import { cn } from "@/lib/utils";

/**
 * The Highlights section: one group per Zotero colour (a `> [!quote]-`
 * callout in the note), each highlight as an optional comment, the quote in
 * a tinted box, then the page link into the PDF and its tags
 * (DESIGN.md "Note reader").
 */
export type Highlight = {
  comment: string | null;
  todo: boolean | null;
  quote: string;
  category: Category | null;
  pageLabel: string | null;
  pageUrl: string | null;
  tags: string[];
};

export type HighlightGroup = { id: string; name: string; category: Category | null; count: number; items: Highlight[]; images: HighlightImage[] };
export type HighlightImage = { id: string; file: string; pageLabel: string | null; pageUrl: string | null; title: string; comment: string | null };

export type HighlightsModel = { groups: HighlightGroup[]; images: HighlightImage[]; rest: Block[]; total: number; empty: boolean };

const GROUP_TITLE_RE = /^(.*?)\s*\((\d+)\)\s*$/;
const PAGE_LINK_RE = /\s*\[\(?(p\.\s*[^\]]*?)\)?\]\((zotero:\/\/[^)]+)\)\s*/i;
const TAG_RE = /(?:^|\s)#([\p{L}\p{N}][\p{L}\p{N}_/-]*)/gu;
const EMBED_RE = /!\[\[([^\]|]+)/;

export function buildHighlights(blocks: Block[]): HighlightsModel {
  const groups: HighlightGroup[] = [];
  const images: HighlightImage[] = [];
  const rest: Block[] = [];
  let empty = false;
  for (const b of blocks) {
    if (b.type === "callout" && b.kind === "quote") {
      const m = GROUP_TITLE_RE.exec(b.title);
      const rawName = (m ? m[1] : b.title).trim();
      const name = stripEmoji(rawName) || rawName;
      const items = b.body.flatMap((inner) => (inner.type === "list" ? inner.items.flatMap(itemToHighlights) : []));
      // image highlights sit inside the colour box as nested [!cite] callouts
      const groupImages = b.body.flatMap((inner, i) => (inner.type === "callout" && inner.kind === "cite" ? [citeToImage(inner, `${slug(name)}-${i}`)] : [])).filter((x): x is HighlightImage => x !== null);
      groups.push({
        id: `hl-${slug(name)}`,
        name,
        category: categoryFromName(rawName),
        count: m ? Number(m[2]) : items.length + groupImages.length,
        items,
        images: groupImages,
      });
    } else if (b.type === "callout" && b.kind === "cite") {
      const img = citeToImage(b, String(images.length + 1));
      if (img) images.push(img);
      else rest.push(b);
    } else if (b.type === "para" && /^\*?No highlights yet\.?\*?$/i.test(b.text.trim())) {
      empty = true;
    } else {
      rest.push(b);
    }
  }
  const total = groups.reduce((n, g) => n + g.count, 0);
  return { groups, images, rest, total, empty: empty || (groups.length === 0 && images.length === 0) };
}

/** A `> [!cite]+ Image [(p. N)](zotero://…)` callout with an `![[file]]` embed -> image entry (null without an embed). */
function citeToImage(b: Extract<Block, { type: "callout" }>, id: string): HighlightImage | null {
  const text = b.body.map((x) => (x.type === "para" ? x.text : "")).join(" ");
  const em = EMBED_RE.exec(text);
  if (!em) return null;
  const { label, url, rest: title } = extractPageLink(b.title);
  const comment = b.body
    .filter((x) => x.type === "para" && !EMBED_RE.test(x.text))
    .map((x) => (x.type === "para" ? x.text.trim() : ""))
    .filter(Boolean)
    .join(" ");
  // embeds may carry a vault path ("02-Papers/attachments/x.png"); the server serves files by name
  const file = em[1].trim().split("/").pop() ?? em[1].trim();
  return { id: `img-${id}`, file, pageLabel: label, pageUrl: url, title: title || "Image", comment: comment || null };
}

function slug(s: string): string {
  return s.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/(^-|-$)/g, "");
}

/** A top-level list item is either a quote, or a comment whose children are quotes. */
function itemToHighlights(item: ListItem): Highlight[] {
  const { symbol } = splitSymbol(item.text);
  const nestedQuotes = item.children.flatMap((c) => (c.type === "list" ? c.items : []));
  if (symbol === null && nestedQuotes.length) {
    const comment = item.text.replace(/:\s*$/, "").trim();
    return nestedQuotes.map((q) => ({ ...parseQuote(q.text), comment: stripWrap(comment).replace(/^\s*🤖\s*/u, ""), todo: item.task }));
  }
  return [{ ...parseQuote(item.text), comment: null, todo: item.task }];
}

/** "**comment**" / "*comment*" -> comment (keep inner markdown). */
function stripWrap(s: string): string {
  const m = /^(\*\*|\*|__|_)(.+)\1$/s.exec(s);
  return m ? m[2] : s;
}

function parseQuote(text: string): Omit<Highlight, "comment" | "todo"> {
  const { category, rest } = splitSymbol(text);
  const { label, url, rest: afterLink } = extractPageLink(rest);
  const tags: string[] = [];
  const quote = afterLink
    .replace(TAG_RE, (_m, t: string) => {
      tags.push(t);
      return "";
    })
    .replace(/^\s*🤖\s*/, "")
    .trim();
  return { quote, category, pageLabel: label, pageUrl: url, tags };
}

function extractPageLink(text: string): { label: string | null; url: string | null; rest: string } {
  const m = PAGE_LINK_RE.exec(text);
  if (!m) return { label: null, url: null, rest: text };
  return { label: m[1].replace(/\s+/g, " "), url: m[2], rest: (text.slice(0, m.index) + " " + text.slice(m.index + m[0].length)).trim() };
}

// ---- views ---------------------------------------------------------------

export function HighlightGroupView({
  group,
  open,
  onToggle,
  ctx,
}: {
  group: HighlightGroup;
  open: boolean;
  onToggle: () => void;
  ctx: InlineContext;
}) {
  return (
    <section id={group.id} className="scroll-mt-4">
      <button
        type="button"
        onClick={onToggle}
        aria-expanded={open}
        aria-controls={`${group.id}-body`}
        className="flex items-center gap-2 min-h-touch text-row-title font-semibold text-ink hover:text-link rounded-sm"
      >
        {group.category ? <Swatch category={group.category} /> : <span className="inline-block size-3 rounded-sm bg-control" aria-hidden />}
        <span>{group.name}</span>
        <span className="text-muted-foreground font-normal tabular">{group.count}</span>
        <ChevronDown aria-hidden className={cn("size-4 text-muted-foreground transition-transform motion-reduce:transition-none", !open && "-rotate-90")} />
      </button>
      {open ? (
        <div id={`${group.id}-body`} className="space-y-4 pb-2 pl-5">
          {group.items.length === 0 && group.images.length === 0 ? <p className="text-muted-foreground">No entries in this group.</p> : null}
          {group.items.map((h, i) => (
            <HighlightView key={i} h={h} fallback={group.category} ctx={ctx} />
          ))}
          {group.images.map((img) => (
            <HighlightImageView key={img.id} img={img} ctx={ctx} />
          ))}
        </div>
      ) : null}
    </section>
  );
}

export function HighlightView({ h, fallback, ctx }: { h: Highlight; fallback: Category | null; ctx: InlineContext }) {
  const cat = h.category ?? fallback;
  return (
    <article className="space-y-1.5 max-w-[72ch]">
      {h.comment ? (
        <p className="text-body font-medium text-ink">
          {h.todo !== null ? <input type="checkbox" checked={h.todo} readOnly className="mr-1.5 align-middle" aria-label={h.todo ? "done" : "to do"} /> : null}
          <Inline text={h.comment} ctx={ctx} />
        </p>
      ) : null}
      <blockquote
        className={cn("rounded-md px-3.5 py-2.5 text-reading text-ink", cat ? "hl-tint" : "bg-bg")}
        style={cat ? ({ "--hl": `var(--hl-${cat})` } as React.CSSProperties) : undefined}
      >
        <Inline text={h.quote} ctx={ctx} />
      </blockquote>
      {h.pageUrl || h.tags.length ? (
        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5">
          {h.pageUrl ? (
            <a href={h.pageUrl} className="font-mono text-mono-small text-link no-underline hover:underline" title="Open the PDF at this highlight in Zotero">
              {h.pageLabel ?? "PDF"}
            </a>
          ) : null}
          {h.tags.map((t) =>
            ctx.tagHref ? (
              <Link key={t} to={ctx.tagHref(t)} className="font-mono text-mono-small text-muted-foreground no-underline hover:text-link hover:underline">
                #{t}
              </Link>
            ) : (
              <span key={t} className="font-mono text-mono-small text-muted-foreground">
                #{t}
              </span>
            ),
          )}
        </div>
      ) : null}
    </article>
  );
}

export function HighlightImageView({ img, ctx }: { img: HighlightImage; ctx: InlineContext }) {
  return (
    <figure id={img.id} className="space-y-1.5 max-w-[72ch] scroll-mt-4">
      <img src={`${ctx.attachmentsBase}${encodeURIComponent(img.file)}`} alt={img.title} loading="lazy" className="max-w-full rounded-md border border-rule" />
      {img.comment ? (
        <p className="text-body font-medium text-ink">
          <Inline text={img.comment} ctx={ctx} />
        </p>
      ) : null}
      <figcaption className="flex flex-wrap items-baseline gap-x-3 text-label text-muted-foreground">
        <span>{img.title}</span>
        {img.pageUrl ? (
          <a href={img.pageUrl} className="font-mono text-mono-small text-link no-underline hover:underline">
            {img.pageLabel ?? "PDF"}
          </a>
        ) : null}
      </figcaption>
    </figure>
  );
}
