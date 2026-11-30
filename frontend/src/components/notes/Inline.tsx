import { Fragment, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { Badge } from "@/components/Badge";

/**
 * Inline markdown for note text: bold, italic, code, links, wikilinks,
 * image embeds, `#tags`, `==marks==`. Wikilinks resolve through `links`
 * (target -> note stem or null); unresolved ones render as plain text with a
 * dotted underline and a "no note" tooltip.
 */
export type InlineContext = {
  links: Record<string, string | null>;
  attachmentsBase: string;
  tagHref?: (tag: string) => string;
};

const TOKEN_RE = new RegExp(
  [
    String.raw`!\[\[([^\]]+?)\]\]`, // 1 embed
    String.raw`\[\[([^\]|#]+)(?:#([^\]|]*))?(?:\|([^\]]*))?\]\]`, // 2 target, 3 heading, 4 alias
    String.raw`\[([^\]]+?)\]\(([^)\s]+)\)`, // 5 text, 6 url
    String.raw`\*\*(.+?)\*\*`, // 7 bold
    String.raw`__(.+?)__`, // 8 bold
    String.raw`(?<![\p{L}\p{N}])\*(?!\s)(.+?)(?<!\s)\*(?![\p{L}\p{N}])`, // 9 italic
    String.raw`(?<![\p{L}\p{N}])_(?!\s)([^_\n]+?)(?<!\s)_(?![\p{L}\p{N}])`, // 10 italic
    "`([^`]+)`", // 11 code
    String.raw`==(.+?)==`, // 12 mark
    String.raw`(?<![\w/&])#([\p{L}\p{N}][\p{L}\p{N}_/-]*)`, // 13 tag
    String.raw`(https?://[^\s<>)\]]+)`, // 14 bare url
  ].join("|"),
  "gu",
);

export function renderInline(text: string, ctx: InlineContext, keyPrefix = "i"): ReactNode[] {
  const out: ReactNode[] = [];
  let last = 0;
  let k = 0;
  TOKEN_RE.lastIndex = 0;
  for (const m of text.matchAll(TOKEN_RE)) {
    const start = m.index ?? 0;
    if (start > last) out.push(withBreaks(text.slice(last, start), `${keyPrefix}-${k++}`));
    last = start + m[0].length;
    const key = `${keyPrefix}-${k++}`;
    if (m[1] !== undefined) {
      const file = m[1].split("|")[0].trim();
      out.push(
        <img
          key={key}
          src={`${ctx.attachmentsBase}${encodeURIComponent(file)}`}
          alt={file}
          loading="lazy"
          className="my-2 max-w-full rounded-md border border-rule"
        />,
      );
    } else if (m[2] !== undefined) {
      const target = m[2].trim();
      const alias = (m[4] ?? (m[3] ? `${target} › ${m[3]}` : target)).trim();
      const stem = ctx.links[target];
      out.push(
        stem ? (
          <Link key={key} to={`/papers/${encodeURIComponent(stem)}`} className="text-link no-underline hover:underline">
            {alias}
          </Link>
        ) : (
          <span key={key} className="underline decoration-dotted decoration-faint underline-offset-2" title="No note for this link">
            {alias}
          </span>
        ),
      );
    } else if (m[5] !== undefined) {
      const url = m[6];
      const external = /^https?:/i.test(url);
      const scheme = /^(zotero|obsidian):/i.test(url);
      out.push(
        <a
          key={key}
          href={url}
          target={external ? "_blank" : undefined}
          rel={external ? "noreferrer" : undefined}
          className={scheme ? "font-mono text-mono-small text-link no-underline hover:underline whitespace-nowrap" : undefined}
        >
          {renderInline(m[5], ctx, key)}
        </a>,
      );
    } else if (m[7] !== undefined || m[8] !== undefined) {
      const inner = (m[7] ?? m[8]) as string;
      if (/^\[not correctable\]$/i.test(inner.trim())) {
        out.push(
          <Badge key={key} kind="failed" className="align-middle">
            Not correctable
          </Badge>,
        );
      } else if (/^\[correctable\]$/i.test(inner.trim())) {
        out.push(
          <Badge key={key} kind="correctable" className="align-middle">
            Correctable
          </Badge>,
        );
      } else {
        out.push(<strong key={key}>{renderInline(inner, ctx, key)}</strong>);
      }
    } else if (m[9] !== undefined || m[10] !== undefined) {
      out.push(<em key={key}>{renderInline((m[9] ?? m[10]) as string, ctx, key)}</em>);
    } else if (m[11] !== undefined) {
      out.push(
        <code key={key} className="font-mono text-mono-small bg-bg rounded-xs px-1">
          {m[11]}
        </code>,
      );
    } else if (m[12] !== undefined) {
      out.push(
        <mark key={key} className="bg-accent-soft text-ink rounded-xs px-0.5">
          {renderInline(m[12], ctx, key)}
        </mark>,
      );
    } else if (m[13] !== undefined) {
      const tag = m[13];
      out.push(
        ctx.tagHref ? (
          <Link key={key} to={ctx.tagHref(tag)} className="font-mono text-mono-small text-muted-foreground no-underline hover:text-link hover:underline">
            #{tag}
          </Link>
        ) : (
          <span key={key} className="font-mono text-mono-small text-muted-foreground">
            #{tag}
          </span>
        ),
      );
    } else if (m[14] !== undefined) {
      out.push(
        <a key={key} href={m[14]} target="_blank" rel="noreferrer" className="break-all">
          {m[14]}
        </a>,
      );
    }
  }
  if (last < text.length) out.push(withBreaks(text.slice(last), `${keyPrefix}-${k++}`));
  return out;
}

function withBreaks(s: string, key: string): ReactNode {
  const parts = s.split("\n");
  if (parts.length === 1) return <Fragment key={key}>{s}</Fragment>;
  return (
    <Fragment key={key}>
      {parts.map((p, i) => (
        <Fragment key={i}>
          {i > 0 ? <br /> : null}
          {p}
        </Fragment>
      ))}
    </Fragment>
  );
}

export function Inline({ text, ctx }: { text: string; ctx: InlineContext }) {
  return <>{renderInline(text, ctx)}</>;
}
