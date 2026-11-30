import { useState } from "react";
import { CollapsibleButton } from "@/components/Collapsible";
import { Inline, type InlineContext } from "@/components/notes/Inline";
import { categoryFromName, categoryVar, splitSymbol, stripEmoji } from "@/lib/categories";
import type { Block, ListItem } from "@/lib/markdown";
import { cn } from "@/lib/utils";

/**
 * Generic renderer for note blocks (everything outside the Highlights
 * section): headings with a solid category swatch, bullets with their
 * leading symbol stripped, callouts as collapsibles, tables, paragraphs.
 */
export function Blocks({ blocks, ctx, className }: { blocks: Block[]; ctx: InlineContext; className?: string }) {
  return (
    <div className={cn("space-y-3", className)}>
      {blocks.map((b, i) => (
        <BlockView key={i} block={b} ctx={ctx} />
      ))}
    </div>
  );
}

export function BlockView({ block, ctx }: { block: Block; ctx: InlineContext }) {
  switch (block.type) {
    case "heading":
      return <Heading level={block.level} text={block.text} id={block.id} />;
    case "para": {
      // "[[Concept]]: sentence" lines (Keywords section) read better as a definition list
      return (
        <p className="text-reading text-ink max-w-[72ch]">
          <Inline text={block.text} ctx={ctx} />
        </p>
      );
    }
    case "list":
      return <List items={block.items} ordered={block.ordered} ctx={ctx} />;
    case "callout":
      return <Callout kind={block.kind} title={block.title} open={block.open} body={block.body} ctx={ctx} />;
    case "table":
      return (
        <div className="overflow-x-auto">
          <table className="text-body border-collapse">
            <thead>
              <tr>
                {block.header.map((h, i) => (
                  <th key={i} className="text-left font-medium text-ink-2 border-b border-border px-2 py-1.5">
                    <Inline text={h} ctx={ctx} />
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {block.rows.map((r, i) => (
                <tr key={i} className="border-b border-rule">
                  {r.map((c, j) => (
                    <td key={j} className="px-2 py-1.5 align-top text-ink">
                      <Inline text={c} ctx={ctx} />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
    case "hr":
      return <hr className="border-rule" />;
  }
}

export function Heading({ level, text, id }: { level: number; text: string; id: string }) {
  const cat = categoryFromName(text);
  const label = stripEmoji(text) || text;
  const cls = level <= 2 ? "text-section-title" : level === 3 ? "text-card-title" : "text-row-title";
  return (
    <h3 id={id} className={cn(cls, "font-semibold text-ink flex items-center gap-2 scroll-mt-4 pt-1")}>
      {cat ? <Swatch category={cat} /> : null}
      <span>{label}</span>
    </h3>
  );
}

export function Swatch({ category, className }: { category: Parameters<typeof categoryVar>[0]; className?: string }) {
  return <span aria-hidden className={cn("inline-block size-3 rounded-sm shrink-0", className)} style={{ backgroundColor: categoryVar(category) }} />;
}

function List({ items, ordered, ctx, nested }: { items: ListItem[]; ordered: boolean; ctx: InlineContext; nested?: boolean }) {
  const Tag = ordered ? "ol" : "ul";
  return (
    <Tag className={cn("space-y-1.5 pl-5 max-w-[72ch]", ordered ? "list-decimal" : "list-disc", "marker:text-faint", nested && "mt-1.5")}>
      {items.map((it, i) => {
        const { rest } = splitSymbol(it.text);
        const text = rest.trim();
        return (
          <li key={i} className="text-reading text-ink">
            {it.task !== null ? (
              <input type="checkbox" checked={it.task} readOnly className="mr-1.5 align-middle accent-[var(--accent)]" aria-label={it.task ? "done" : "to do"} />
            ) : null}
            {text ? <Inline text={text} ctx={ctx} /> : <span className="text-muted-foreground italic">empty</span>}
            {it.children.map((c, j) => (c.type === "list" ? <List key={j} items={c.items} ordered={c.ordered} ctx={ctx} nested /> : <BlockView key={j} block={c} ctx={ctx} />))}
          </li>
        );
      })}
    </Tag>
  );
}

const CALLOUT_LABEL: Record<string, string> = { info: "Info", abstract: "Abstract", note: "Note", quote: "Quote", cite: "Image", tip: "Tip", warning: "Warning" };

export function Callout({ kind, title, open: initialOpen, body, ctx }: { kind: string; title: string; open: boolean; body: Block[]; ctx: InlineContext }) {
  const [open, setOpen] = useState(initialOpen);
  const label = title || CALLOUT_LABEL[kind] || kind;
  return (
    <div className="rounded-md border border-rule bg-surface max-w-[72ch]">
      <div className="px-3.5 py-2">
        <CollapsibleButton open={open} onToggle={() => setOpen((o) => !o)} className="text-ink">
          <span className="font-medium">
            <Inline text={label} ctx={ctx} />
          </span>
        </CollapsibleButton>
      </div>
      {open && body.length ? (
        <div className="px-3.5 pb-3">
          <Blocks blocks={body} ctx={ctx} />
        </div>
      ) : null}
    </div>
  );
}
