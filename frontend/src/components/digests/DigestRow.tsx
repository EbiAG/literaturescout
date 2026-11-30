import { useId, useState } from "react";
import { Link } from "react-router-dom";
import { Badge } from "@/components/Badge";
import { CollapsibleButton } from "@/components/Collapsible";
import { StatusBadges } from "@/components/digests/StatusBadges";
import { VoteButtons } from "@/components/VoteButtons";
import type { DigestPaper, ZoteroBadges } from "@/lib/api";
import { cn } from "@/lib/utils";
import { PaperTitle } from "@/components/PaperTitle";
import { SourceLine } from "@/components/SourceLine";
import { sourceLine } from "@/lib/source";

/**
 * One digest paper (DESIGN.md "Digest card"): 60 px bucket column, then
 * title (links to the DOI, else the feed link), status badges, meta line,
 * relevance text, Abstract toggle. Title-only papers get an italic note.
 * A ranked digest drops the bucket column and shows the closest interest in
 * place of the tags (its tags are only that interest, written by the ranking).
 */
export function DigestRow({
  paper,
  date,
  tagHref,
  showDate = true,
  displayName,
  zotero,
  noteStem,
  zoteroState = "unavailable",
  fitMax,
  rankedOnly = false,
}: {
  paper: DigestPaper;
  date: string;
  /** builds the link for a tag chip */
  tagHref: (tag: string) => string;
  showDate?: boolean;
  /** user display name for the feed (DESIGN.md "Journal vs feed"), shown as "name · via feed" */
  displayName?: string;
  zotero?: ZoteroBadges;
  noteStem?: string;
  zoteroState?: "ok" | "stale" | "unavailable";
  /** the day's highest embed score, so fit bars are relative within the day (sidecar only) */
  fitMax?: number;
  /** a ranked digest: no outcome column (every paper is kept), the closest interest instead of tags */
  rankedOnly?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [copied, setCopied] = useState(false);
  const abstractId = useId();
  const href = paper.doi ? `https://doi.org/${paper.doi}` : paper.link || undefined;

  const copyDoi = async () => {
    if (!paper.doi) return;
    try {
      await navigator.clipboard.writeText(paper.doi);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      /* clipboard blocked: nothing to do */
    }
  };

  return (
    <article className={cn(PAPER_ROW, rankedOnly ? "grid-cols-1" : PAPER_ROW_BADGES)}>
      {rankedOnly ? null : (
        <div className="pt-0.5">
          <Badge kind={paper.bucket} />
        </div>
      )}
      <div className="min-w-0">
        <div className="flex items-start gap-x-3">
          {/* title and status badges; the badges go under the title before the title gets narrower than 20rem */}
          <div className="flex-1 min-w-0 flex flex-wrap items-start gap-x-3 gap-y-1">
            <h3 className="text-row-title font-semibold text-ink flex-[1_1_20rem] min-w-0">
              {href ? (
                <a
                  href={href}
                  target="_blank"
                  rel="noreferrer"
                  className="text-ink no-underline hover:text-link hover:underline"
                >
                  <PaperTitle title={paper.title} />
                </a>
              ) : (
                paper.title
              )}
            </h3>
            <StatusBadges zotero={zotero} noteStem={noteStem} state={zoteroState} titleOnly={paper.title_only} />
          </div>
          {paper.score != null || paper.embed_score != null ? <FitMarks score={paper.score} fit={paper.embed_score} fitMax={fitMax} theme={paper.best_theme} /> : null}
        </div>

        <div className="mt-1 flex flex-wrap items-baseline gap-x-3 gap-y-0.5 text-label">
          <SourceLine {...sourceLine(paper.journal, displayName, paper.journal_is_feed)} />
          {showDate ? <span className="font-mono text-mono-small text-muted-foreground tabular">{date}</span> : null}
          {rankedOnly ? (
            paper.best_theme ? <span className="text-muted-foreground">{paper.best_theme}</span> : null
          ) : paper.tags.map((t) => (
            <Link
              key={t}
              to={tagHref(t)}
              className="font-mono text-mono-small text-muted-foreground no-underline hover:text-link hover:underline"
            >
              #{t}
            </Link>
          ))}
        </div>

        {paper.relevance ? (
          <p className="mt-2 text-relevance text-ink-2 max-w-[75ch]">{paper.relevance}</p>
        ) : null}

        <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1">
          {paper.title_only ? (
            <p className="text-label italic text-muted-foreground">
              Judged by the title only: the feed had no abstract.
            </p>
          ) : paper.abstract ? (
            <CollapsibleButton open={open} onToggle={() => setOpen((o) => !o)} controls={abstractId}>
              Abstract
            </CollapsibleButton>
          ) : (
            <span className="text-label italic text-muted-foreground">The feed had no abstract.</span>
          )}
          {paper.doi ? (
            <button
              type="button"
              onClick={copyDoi}
              className={cn(
                "text-button font-medium rounded-sm hover:underline",
                copied ? "text-success" : "text-muted-foreground hover:text-link",
              )}
              aria-live="polite"
            >
              {copied ? "Copied" : "Copy DOI"}
            </button>
          ) : null}
          {paper.doi && paper.link && !paper.link.includes("doi.org/") ? (
            <a
              href={paper.link}
              target="_blank"
              rel="noreferrer"
              className="text-button font-medium text-muted-foreground no-underline hover:text-link hover:underline"
              title="The feed's page for this paper, in case the DOI link does not work yet"
            >
              {sourceLabel(paper.link)}
            </a>
          ) : null}
          <VoteButtons className="ml-auto -my-1" paper={{ title: paper.title, doi: paper.doi, journal: paper.journal, link: paper.link, day: date }} />
        </div>

        {open && paper.abstract ? (
          <div
            id={abstractId}
            className="mt-2.5 rounded-md bg-bg px-3.5 py-3 text-reading text-ink max-w-[72ch]"
          >
            {paper.abstract}
          </div>
        ) : null}
      </div>
    </article>
  );
}

/** "PubMed", "nature.com": the host of the feed entry, as a label for the source link. */
function sourceLabel(url: string): string {
  try {
    const host = new URL(url).hostname.replace(/^www\./, "");
    if (host.includes("pubmed") || host.endsWith("ncbi.nlm.nih.gov")) return "PubMed";
    if (host.includes("biorxiv")) return "bioRxiv";
    if (host.endsWith("arxiv.org")) return "arXiv";
    return host;
  } catch {
    return "Source";
  }
}

/**
 * The bones of a paper row (DESIGN.md Layout, rule 8), shared by DigestRow and the
 * Feeds rows (PoolList): padding, and the 60 px badge column when the list has one.
 */
export const PAPER_ROW = "long-row grid gap-x-2 px-4 py-3.5";
export const PAPER_ROW_BADGES = "grid-cols-[60px_minmax(0,1fr)]";

/**
 * The fixed right column of the title line: the model's score out of 10 and a small
 * bar for the prefilter's fit, relative to the day's best, with the closest interest
 * as the tooltip. A fixed width, so it never wraps under the title and lines up from
 * row to row. Absent for digests without a sidecar.
 */
export function FitMarks({ score, fit: raw, fitMax, theme }: { score?: number | null; fit?: number | null; fitMax?: number; theme?: string | null }) {
  const fit = raw != null && fitMax ? Math.max(0, Math.min(1, raw / fitMax)) : null;
  return (
    <span className="shrink-0 w-[92px] h-[1.35em] inline-flex items-center justify-end gap-2 text-row-title text-muted-foreground">
      {score != null ? (
        <span className="font-mono text-mono-small tabular" title="The language model's score, 1 to 10">
          {score}/10
        </span>
      ) : null}
      {fit != null ? (
        <span
          className="inline-block h-1.5 w-12 rounded-xs bg-control overflow-hidden"
          role="img"
          aria-label={`Fit ${raw?.toFixed(2)}${theme ? `, closest interest ${theme}` : ""}`}
          title={`Fit ${raw?.toFixed(2)}${theme ? `, closest interest ${theme}` : ""}`}
        >
          <span className="block h-full bg-link" style={{ width: `${Math.round(fit * 100)}%` }} />
        </span>
      ) : null}
    </span>
  );
}
