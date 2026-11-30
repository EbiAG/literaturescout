import { useMemo, useState } from "react";
import { Working } from "@/components/Working";
import { Button } from "@/components/Button";
import { EmptyState } from "@/components/EmptyState";
import { inputClass, selectClass } from "@/components/Form";
import { FilterBar, FilterField, ShowingLine } from "@/components/layout/FilterBar";
import { PoolList, ResultFilter } from "@/components/pool/PoolList";
import { type Fate, type PoolDayDetail, usePoolDay } from "@/lib/pool";
import { plural } from "@/lib/format";
import { RESULT, outcomeCount } from "@/lib/outcomes";
import { useSearchParams } from "react-router-dom";

type Sort = "rank" | "feed" | "title";
// the digest first, then what the model or the ranking put below it
const FATE_RANK: Record<Fate, number> = { keep: 0, kept: 0, maybe: 1, audit: 2, unscored: 3, drop: 4, cut: 5, fetched: 6 };

/**
 * Everything Fetch feeds collected on one day: the pool with
 * fate chips and filters. The digest is a filter over this list; here the
 * cut and dropped papers are visible too.
 */
export function PoolDayView({ date }: { date: string }) {
  const pool = usePoolDay(date);
  const [fate, setFate] = useState<Fate | "">("");
  const [sp] = useSearchParams();
  const [feed, setFeed] = useState(sp.get("feed") ?? ""); // Home's per-feed counts link here with ?feed=
  const [q, setQ] = useState("");
  const [sort, setSort] = useState<Sort | null>(null);
  // ranked days open best first; a feeds-only day has no rank, so feed order
  const ranked = Boolean(pool.data && pool.data.mode !== "fetch");
  const effectiveSort: Sort = sort ?? (ranked ? "rank" : "feed");

  const papers = useMemo(() => {
    if (!pool.data) return [];
    const needle = q.trim().toLowerCase();
    const out = pool.data.papers.filter((p) => {
      if (fate && p.fate !== fate) return false;
      if (feed && (p.feed ?? "") !== feed) return false;
      if (needle && !`${p.title}\n${p.journal ?? ""}\n${p.abstract ?? ""}\n${p.relevance ?? ""}`.toLowerCase().includes(needle)) return false;
      return true;
    });
    if (effectiveSort === "rank") {
      return [...out].sort((a, b) => FATE_RANK[a.fate] - FATE_RANK[b.fate] || (b.score ?? -1) - (a.score ?? -1) || (b.embed_score ?? -1) - (a.embed_score ?? -1));
    }
    if (effectiveSort === "title") return [...out].sort((a, b) => a.title.localeCompare(b.title));
    return out;
  }, [pool.data, fate, feed, q, effectiveSort]);
  const fitMax = useMemo(() => Math.max(0, ...(pool.data?.papers.map((p) => p.embed_score ?? 0) ?? [0])), [pool.data]);

  if (pool.isPending) return <Working>Loading</Working>;
  if (pool.isError) return <EmptyState title="Could not load this day">{(pool.error as Error).message}</EmptyState>;
  const d = pool.data;
  const filtered = Boolean(fate || feed || q);
  const clear = () => {
    setFate("");
    setFeed("");
    setQ("");
  };

  return (
    <div className="space-y-4">
      <FilterBar>
        {d.fates.length > 1 ? (
          <FilterField label={RESULT} group>
            <ResultFilter label={RESULT} value={fate} onChange={setFate} fates={d.fates} counts={d.counts} total={d.counts.fetched} />
          </FilterField>
        ) : null}
        {d.feeds.length > 1 ? (
          <FilterField label="Feed" width="12rem">
            <select className={selectClass} value={feed} onChange={(e) => setFeed(e.target.value)}>
              <option value="">All feeds ({d.feeds.length})</option>
              {d.feeds.map((f) => (
                <option key={f.url ?? "?"} value={f.url ?? ""}>
                  {f.name ?? f.url ?? "Unknown feed"} ({f.count})
                </option>
              ))}
            </select>
          </FilterField>
        ) : null}
        <FilterField label="Search" grow>
          <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={ranked ? "Title, abstract or reason" : "Title or abstract"} aria-label="Search fetched papers" className={inputClass} />
        </FilterField>
        <FilterField label="Sort">
          <select className={selectClass} value={effectiveSort} onChange={(e) => setSort(e.target.value as Sort)}>
            {ranked ? <option value="rank">Best first</option> : null}
            <option value="feed">Feed order</option>
            <option value="title">Title</option>
          </select>
        </FilterField>
      </FilterBar>

      <ShowingLine shown={papers.length} total={d.papers.length} onClear={filtered ? clear : undefined} />

      {papers.length === 0 && filtered ? (
        <EmptyState title="No papers match">
          <Button variant="text" onClick={clear}>
            Clear filters
          </Button>
        </EmptyState>
      ) : papers.length === 0 ? (
        <EmptyState title="Nothing fetched that day" />
      ) : (
        <PoolList papers={papers} fitMax={fitMax} />
      )}
    </div>
  );
}

/** The day's model line, under the Feeds day header: who screened or ranked, the outcome counts, the runs. Null for a feeds-only day. */
export function poolModelLine(d: PoolDayDetail): string | null {
  if (d.mode === "fetch") return null;
  return [
    d.mode === "embeddings" ? `Ranked by ${d.embed_model ?? "the ranking model"}, not screened` : `Screened by ${d.model ?? "the language model"}${d.embed_model ? ` after ranking by ${d.embed_model}` : ""}`,
    [...d.fates.map((f) => outcomeCount(d.counts[f] ?? 0, f)), ...(d.counts.spot_check ? [outcomeCount(d.counts.spot_check, "audit")] : [])].join(", "),
    ...(d.files.length > 1 ? [`${plural(d.files.length, "run")} that day`] : []),
  ].join(" · ");
}
