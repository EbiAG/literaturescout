import { X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Button } from "@/components/Button";
import { EmptyState } from "@/components/EmptyState";
import { Segmented } from "@/components/Form";
import { Working } from "@/components/Working";
import { PoolList, ResultFilter } from "@/components/pool/PoolList";
import { type Fate, useFeedPapers } from "@/lib/pool";
import { plural } from "@/lib/format";
import { RESULT } from "@/lib/outcomes";

const DAYS = [7, 30, 90] as const;

/**
 * What one feed delivered: its papers from the pool over
 * the last N days, newest first, with their results. Same drawer as History.
 */
export function FeedPapersDrawer({ url, name, onClose }: { url: string | null; name: string; onClose: () => void }) {
  const [days, setDays] = useState<(typeof DAYS)[number]>(30);
  const [fate, setFate] = useState<Fate | "">("");
  const q = useFeedPapers(url, days);

  useEffect(() => {
    if (!url) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [url, onClose]);

  const papers = useMemo(() => (q.data ? q.data.papers.filter((p) => !fate || p.fate === fate) : []), [q.data, fate]);
  const fitMax = useMemo(() => Math.max(0, ...(q.data?.papers.map((p) => p.embed_score ?? 0) ?? [0])), [q.data]);
  if (!url) return null;
  const counts = q.data?.counts ?? {};
  const fates = (Object.keys(counts) as Fate[]).filter((f) => counts[f]);

  return (
    <div className="fixed inset-0 z-40" role="presentation">
      <div className="absolute inset-0 bg-scrim" onClick={onClose} aria-hidden />
      <aside role="dialog" aria-modal="true" aria-label={`Papers from ${name}`} className="absolute inset-y-0 right-0 w-full sm:w-[560px] bg-surface border-l border-border flex flex-col">
        <header className="flex items-center justify-between gap-3 px-5 h-header border-b border-border shrink-0">
          <h2 className="text-section-title font-semibold text-ink truncate" title={name}>
            {name}
          </h2>
          <Button variant="icon" aria-label="Close" title="Close" onClick={onClose}>
            <X className="size-4" aria-hidden />
          </Button>
        </header>
        <div className="px-5 py-3 border-b border-rule flex flex-wrap items-center gap-x-4 gap-y-2 text-label">
          <Segmented size="sm" value={String(days)} onChange={(v) => setDays(Number(v) as (typeof DAYS)[number])} label="Days" options={DAYS.map((d) => ({ value: String(d), label: `${d} days` }))} />
          {q.data ? (
            <span className="text-muted-foreground tabular">
              {plural(q.data.papers.length, "paper")} in {plural(q.data.runs, "run")}
            </span>
          ) : null}
          {fates.length > 1 ? (
            <ResultFilter value={fate} onChange={setFate} fates={fates} counts={counts} total={q.data?.papers.length ?? 0} label={RESULT} />
          ) : null}
        </div>
        <div className="flex-1 overflow-y-auto">
          {q.isPending ? (
            <Working className="p-5">Loading</Working>
          ) : q.isError ? (
            <div className="p-5">
              <EmptyState title="Could not load the papers">{(q.error as Error).message}</EmptyState>
            </div>
          ) : q.data.papers.length === 0 ? (
            <p className="p-5 text-muted-foreground max-w-[52ch]">
              Nothing from this feed in the last {days} days.
            </p>
          ) : papers.length === 0 ? (
            <p className="p-5 text-muted-foreground">No paper with that result in this window.</p>
          ) : (
            <PoolList papers={papers} showDate fitMax={fitMax} dense />
          )}
        </div>
      </aside>
    </div>
  );
}
