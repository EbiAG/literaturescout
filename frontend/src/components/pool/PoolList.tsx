import { useId, useState } from "react";
import { Link } from "react-router-dom";
import { CollapsibleButton } from "@/components/Collapsible";
import { FitMarks, PAPER_ROW, PAPER_ROW_BADGES } from "@/components/digests/DigestRow";
import type { Fate, PoolPaper } from "@/lib/pool";
import { cn } from "@/lib/utils";
import { PaperTitle } from "@/components/PaperTitle";
import { SourceLine } from "@/components/SourceLine";
import { sourceLine } from "@/lib/source";
import { OUTCOME, SPOT_CHECK } from "@/lib/outcomes";
import { VoteButtons } from "@/components/VoteButtons";
import { Badge } from "@/components/Badge";

/**
 * A chip for what happened to a fetched paper, in the words of lib/outcomes.
 * Kept uses the accent like the Kept badge; Dropped and Skipped stay quiet.
 */
export function FateChip({ fate, className }: { fate: Fate; className?: string }) {
  const look: Record<Fate, string> = {
    fetched: "border border-faint text-ink-2",
    kept: "bg-accent-soft text-accent-ink",
    keep: "bg-accent-soft text-accent-ink",
    maybe: "bg-neutral-soft text-ink-2",
    audit: "border border-dashed border-control text-ink-2",
    cut: "text-muted-foreground border border-faint",
    drop: "text-muted-foreground border border-faint",
    unscored: "border border-dashed border-faint text-muted-foreground",
  };
  return (
    <span
      className={cn("inline-flex items-center h-5 px-1.5 rounded-sm text-badge font-medium whitespace-nowrap", look[fate], className)}
      title={OUTCOME[fate].meaning}
    >
      {OUTCOME[fate].label}
    </span>
  );
}

/**
 * The Result filter: "All" plus the coloured outcome chips, one single choice
 * (role radiogroup), the same box as `Segmented` (h-control, options fill it).
 */
type ResultFilterProps = {
  value: Fate | "";
  onChange: (f: Fate | "") => void;
  fates: Fate[];
  counts: Partial<Record<Fate, number>>;
  total: number;
  label: string;
};

export function ResultFilter({ value, onChange, fates, counts, total, label }: ResultFilterProps) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex items-stretch gap-0.5 h-control rounded-md border border-control bg-surface p-0.5 max-w-full overflow-x-auto [scrollbar-width:none]">
      <button
        type="button"
        role="radio"
        aria-checked={value === ""}
        onClick={() => onChange("")}
        className={cn("inline-flex shrink-0 items-center px-3 rounded-[3px] text-button font-medium tabular whitespace-nowrap", value === "" ? "bg-primary text-primary-foreground" : "text-ink hover:bg-neutral-soft")}
      >
        All {total}
      </button>
      {fates.map((f) => (
        <button
          key={f}
          type="button"
          role="radio"
          aria-checked={value === f}
          onClick={() => onChange(f)}
          title={OUTCOME[f].meaning}
          className={cn("inline-flex shrink-0 items-center gap-1 px-1.5 rounded-[3px] whitespace-nowrap", value === f ? "bg-neutral-soft ring-2 ring-inset ring-link" : "hover:bg-neutral-soft")}
        >
          <FateChip fate={f} />
          <span className="font-mono text-mono-small text-muted-foreground tabular">{counts[f] ?? 0}</span>
        </button>
      ))}
    </div>
  );
}

/**
 * Pool rows: fate column, then title (DOI link, else the feed link), the
 * feed, score or fit, tags, and an abstract toggle. Same bones as the
 * digest card, less decoration: this is the whole day, not the digest.
 */
export function PoolList({ papers, showDate = false, fitMax, dense = false }: { papers: PoolPaper[]; showDate?: boolean; fitMax?: number; dense?: boolean }) {
  // with the digest off every paper is New: no column for it
  const showResult = papers.some((p) => p.fate !== "fetched");
  return (
    <div className={cn("divide-y divide-rule", !dense && "rounded-lg border border-border bg-surface")}>
      {papers.map((p, i) => (
        <PoolRow key={`${p.date}-${p.doi ?? p.title}-${i}`} paper={p} showDate={showDate} fitMax={fitMax} dense={dense} showResult={showResult} />
      ))}
    </div>
  );
}

function PoolRow({ paper: p, showDate, fitMax, dense, showResult }: { paper: PoolPaper; showDate: boolean; fitMax?: number; dense: boolean; showResult: boolean }) {
  const [open, setOpen] = useState(false);
  const [copied, setCopied] = useState(false);
  const id = useId();
  const href = p.doi ? `https://doi.org/${p.doi}` : p.link || undefined;
  const fit = p.embed_score != null && fitMax ? Math.max(0, Math.min(1, p.embed_score / fitMax)) : null;
  const copyDoi = async () => {
    if (!p.doi) return;
    try {
      await navigator.clipboard.writeText(p.doi);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      /* clipboard blocked */
    }
  };
  return (
    <article className={cn(PAPER_ROW, showResult ? PAPER_ROW_BADGES : "grid-cols-1", dense && "px-5")}>
      {showResult ? (
        <div className="pt-0.5">
          <FateChip fate={p.fate} />
          {p.spot_check ? (
            <span className="mt-1 block text-label text-muted-foreground" title={SPOT_CHECK.meaning}>
              {SPOT_CHECK.label}
            </span>
          ) : null}
        </div>
      ) : null}
      <div className="min-w-0">
        <div className="flex items-start gap-x-3">
          <h3 className="text-row-title font-semibold text-ink flex-1 min-w-0">
            {href ? (
              <a href={href} target="_blank" rel="noreferrer" className="text-ink no-underline hover:text-link hover:underline">
                <PaperTitle title={p.title} />
              </a>
            ) : (
              p.title
            )}
          </h3>
          {p.score != null || fit != null ? <FitMarks score={p.score} fit={p.embed_score} fitMax={fitMax} theme={p.best_theme} /> : null}
        </div>
        <div className="mt-1 flex flex-wrap items-baseline gap-x-3 gap-y-0.5 text-label">
          <SourceLine {...sourceLine(p.journal, p.feed_name, p.journal_is_feed)} />
          {showDate ? <span className="font-mono text-mono-small text-muted-foreground tabular">{p.date}</span> : null}
          {p.best_theme && p.score == null ? <span className="text-muted-foreground">{p.best_theme}</span> : null}
          {p.tags.map((t) => (
            <Link key={t} to={`/digests/${p.date}?tag=${encodeURIComponent(t)}`} className="font-mono text-mono-small text-muted-foreground no-underline hover:text-link hover:underline">
              #{t}
            </Link>
          ))}
          {p.title_only ? <Badge kind="title-only" /> : null}
        </div>
        {p.relevance ? <p className="mt-2 text-relevance text-ink-2 max-w-[75ch]">{p.relevance}</p> : null}
        <div className="mt-1.5 flex flex-wrap items-center gap-x-4 gap-y-1">
          {p.abstract && !p.title_only ? (
            <CollapsibleButton open={open} onToggle={() => setOpen((o) => !o)} controls={id}>
              Abstract
            </CollapsibleButton>
          ) : null}
          {p.doi ? (
            <button type="button" onClick={copyDoi} className={cn("text-button font-medium rounded-sm hover:underline", copied ? "text-success" : "text-muted-foreground hover:text-link")} aria-live="polite">
              {copied ? "Copied" : "Copy DOI"}
            </button>
          ) : null}
          {p.link && (!p.doi || !p.link.includes("doi.org/")) ? (
            <a href={p.link} target="_blank" rel="noreferrer" className="text-button font-medium text-muted-foreground no-underline hover:text-link hover:underline">
              Source
            </a>
          ) : null}
          <VoteButtons className="ml-auto -my-1" paper={{ title: p.title, doi: p.doi, journal: p.journal, link: p.link, day: p.date }} />
        </div>
        {open && p.abstract ? (
          <div id={id} className="mt-2 rounded-md bg-bg px-3.5 py-3 text-reading text-ink max-w-[72ch]">
            {p.abstract}
          </div>
        ) : null}
      </div>
    </article>
  );
}
