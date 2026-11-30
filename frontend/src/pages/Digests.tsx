import { Working } from "@/components/Working";
import { Button } from "@/components/Button";
import { useMemo } from "react";
import { Link, Navigate, useParams, useSearchParams } from "react-router-dom";
import { EmptyState } from "@/components/EmptyState";
import { DayHeader, PageHeader } from "@/components/PageHeader";
import { TabStrip } from "@/components/TabStrip";
import { ShowingLine } from "@/components/layout/FilterBar";
import { TwoColumn } from "@/components/layout/TwoColumn";
import { Calendar } from "@/components/digests/Calendar";
import { DigestExport } from "@/components/digests/DigestExport";
import { DigestMap } from "@/components/digests/DigestMap";
import { DigestRow } from "@/components/digests/DigestRow";
import { DEFAULT_FILTERS, FilterBar, type DigestFilters, type Show, type Sort } from "@/components/digests/FilterBar";
import { usePoolDay } from "@/lib/pool";
import type { Digest, DigestPaper } from "@/lib/api";
import { ApiError } from "@/lib/api";
import { useDigest, useDigestIndex } from "@/lib/digests";
import { formatDayLong, plural, todayIso } from "@/lib/format";

const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;

/** The views are addresses: /digests/<date>, /digests/<date>/map, /digests/<date>/export, /digests/across. */
export type DigestView = "list" | "map" | "export" | "across";

export default function DigestsPage({ view = "list" }: { view?: DigestView }) {
  const { date } = useParams<{ date: string }>();
  const index = useDigestIndex();
  const [sp] = useSearchParams();

  // the across-days page of 2026-11-16 folded into the map the same day: the range is a setting of the map
  if (view === "across") {
    if (index.isPending) return <PageFrame><Working>Loading</Working></PageFrame>;
    return <Navigate to={`/digests/${index.data?.latest ?? todayIso()}/map?days=14`} replace />;
  }

  // /digests -> today (a day without a digest says so; the calendar shows where the digests are)
  if (!date) {
    if (index.isPending) return <PageFrame><Working>Loading</Working></PageFrame>;
    if (index.isError) return <PageFrame><BackendError error={index.error} /></PageFrame>;
    if (!index.data.latest) {
      return (
        <PageFrame>
          <EmptyState title="No digest yet">The digest has not run yet.</EmptyState>
        </PageFrame>
      );
    }
    return <Navigate to={`/digests/${todayIso()}`} replace />;
  }

  if (!DATE_RE.test(date)) return <Navigate to="/digests" replace />;
  // the map's earlier address, ?view=map, still works
  if (view === "list" && sp.get("view") === "map") {
    const out = new URLSearchParams(sp);
    out.delete("view");
    const qs = out.toString();
    return <Navigate to={`/digests/${date}/map${qs ? `?${qs}` : ""}`} replace />;
  }
  return <DigestDay date={date} view={view} />;
}

/** The page header shared with Feeds and Papers (PageHeader): title, one line on the digests, the actions. */
function PageFrame({ actions, children }: { actions?: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="space-y-5">
      <PageHeader title="Digests" status={<IndexLine />} actions={actions} />
      {children}
    </div>
  );
}

function IndexLine() {
  const index = useDigestIndex();
  const d = index.data;
  if (!d) return null;
  const digests = d.days.filter((x) => !x.pool_only);
  if (!digests.length) return <>No digest yet.</>;
  const latest = digests[0];
  return (
    <>
      {plural(digests.length, "digest")} since {formatDayLong(digests[digests.length - 1].date).replace(/^\w+ /, "")}. Latest: {formatDayLong(latest.date)}, {latest.ranked_only ? plural(latest.keep, "paper") : `${latest.keep} kept, ${latest.maybe} maybe`}.
    </>
  );
}

function BackendError({ error }: { error: unknown }) {
  const msg = error instanceof Error ? error.message : String(error);
  return <EmptyState title="Could not load the digests">{msg}</EmptyState>;
}

/** List | Ranking map | Export under the day header; a tab keeps its own settings, and the range travels between Map and Export. */
function ViewStrip({ date, view, viewQs, rangeQs }: { date: string; view: DigestView; viewQs: string; rangeQs: string }) {
  return (
    <TabStrip
      label="Digest views"
      tabs={[
        { to: `/digests/${date}`, label: "List", active: view === "list" },
        { to: `/digests/${date}/map${view === "map" ? viewQs : rangeQs}`, label: "Ranking map", active: view === "map" },
        { to: `/digests/${date}/export${view === "export" ? viewQs : rangeQs}`, label: "Export", active: view === "export" },
      ]}
    />
  );
}

function pickQs(sp: URLSearchParams, keys: string[]): string {
  const out = new URLSearchParams();
  for (const key of keys) {
    const v = sp.get(key);
    if (v) out.set(key, v);
  }
  const s = out.toString();
  return s ? `?${s}` : "";
}

// ---- one day ---------------------------------------------------------------

function readFilters(sp: URLSearchParams): DigestFilters {
  const show = sp.get("show");
  const sort = sp.get("sort");
  return {
    show: show === "keep" || show === "maybe" ? (show as Show) : "all",
    source: sp.get("source") ?? "",
    tag: sp.get("tag") ?? "",
    closest: sp.get("closest") ?? "",
    q: sp.get("q") ?? "",
    sort: sort === "journal" || sort === "title" ? (sort as Sort) : "digest",
  };
}

function DigestDay({ date, view }: { date: string; view: DigestView }) {
  const index = useDigestIndex();
  const digest = useDigest(date);

  const [sp, setSp] = useSearchParams();
  const filters = readFilters(sp);
  const setFilters = (patch: Partial<DigestFilters>) => {
    const next = { ...filters, ...patch };
    const out = new URLSearchParams();
    (Object.keys(DEFAULT_FILTERS) as (keyof DigestFilters)[]).forEach((k) => {
      if (next[k] !== DEFAULT_FILTERS[k]) out.set(k, next[k]);
    });
    setSp(out, { replace: true });
  };
  const isFiltered = [...sp.keys()].some((k) => !["paper", "interest"].includes(k));
  // a view's settings travel with the day: the map's range and papers shown (not the selection), Export's range and format
  const viewQs = view === "map" ? pickQs(sp, ["days", "from", "show"]) : view === "export" ? pickQs(sp, ["days", "from", "format"]) : "";
  const rangeQs = view === "list" ? "" : pickQs(sp, ["days", "from"]);
  const viewSuffix = view === "list" ? "" : `/${view}${viewQs}`;
  // the day's pool lives on the Feeds tab; here only its size, for the link.
  const noDigest = digest.isError && digest.error instanceof ApiError && digest.error.status === 404;
  const pool = usePoolDay(date, noDigest);
  const poolCount = digest.data?.pool?.counts.fetched ?? pool.data?.counts.fetched ?? null;
  const tagHref = (tag: string) => {
    const out = new URLSearchParams(sp);
    out.set("tag", tag);
    return `/digests/${date}?${out.toString()}`;
  };

  // a ranked digest: every paper kept, its tags only the closest interest, so no Show and no Tag filter
  const ranked = Boolean(digest.data?.ranked_only);
  const interests = useMemo(
    () => (ranked && digest.data ? [...new Set(digest.data.papers.map((p) => p.best_theme).filter((t): t is string => Boolean(t)))].sort((a, b) => a.localeCompare(b)) : undefined),
    [ranked, digest.data],
  );
  const visible = useMemo(
    () => (digest.data ? applyFilters(digest.data.papers, ranked ? { ...filters, show: "all", tag: "" } : { ...filters, closest: "" }) : []),
    [digest.data, filters, ranked],
  );
  const fitMax = useMemo(() => Math.max(0, ...(digest.data?.papers.map((p) => p.embed_score ?? 0) ?? [0])), [digest.data]);
  // days with a digest only: a day Fetch feeds alone wrote is no digest (no linked 0 in the calendar, review D3 and D7)
  const digestDays = useMemo(() => (index.data?.days ?? []).filter((d) => !d.pool_only), [index.data]);
  const latest = digestDays[0]?.date ?? null;
  // the arrows work from a day without a digest too (today before the run): neighbours from the index
  const sorted = useMemo(() => digestDays.map((d) => d.date).sort(), [digestDays]);
  const prev = digest.data?.prev ?? [...sorted].reverse().find((d) => d < date) ?? null;
  const next = digest.data?.next ?? sorted.find((d) => d > date) ?? null;
  const isToday = date === todayIso();

  return (
    <PageFrame>
      {/* side column: calendar (navigation, so it stacks above and collapses on phones) */}
      <TwoColumn
        side={index.data ? <Calendar days={digestDays} selected={date} first={sorted[0] ?? null} suffix={viewSuffix} /> : <div className="h-[280px]" />}
        sideLabel="Digest calendar"
        collapsibleOnPhone="Calendar"
        mainClassName="space-y-4"
      >
        <DigestDayHeader date={date} digest={digest.data} poolCount={poolCount} prev={prev} next={next} suffix={viewSuffix} />
        {/* the strip's rule is the top rule of the bar under it: no gap, no second rule */}
        <div>
          <ViewStrip date={date} view={view} viewQs={viewQs} rangeQs={rangeQs} />
          {view === "map" ? (
            <DigestMap date={date} rankedOnly={digest.data?.ranked_only} />
          ) : view === "export" ? (
            <DigestExport date={date} days={index.data?.days} />
          ) : digest.isPending ? (
            <Working className="pt-4">Loading</Working>
          ) : digest.isError ? (
            <div className="pt-4">
            {digest.error instanceof ApiError && digest.error.status === 404 ? (
              <EmptyState title={isToday && poolCount == null ? "No digest yet today" : `No digest for ${formatDayLong(date)}`}>
                {poolCount != null ? (
                  <>
                    {plural(poolCount, "paper")} {poolCount === 1 ? "was" : "were"} fetched {isToday ? "today" : "that day"}, but the digest is off or has not run.{" "}
                    <Link to={`/feeds/${date}`}>Everything fetched for this day</Link>
                  </>
                ) : (
                  <>
                    {isToday ? "The digest has not run yet today." : "The digest did not run that day."}{" "}
                    {latest && latest !== date ? <Link to={`/digests/${latest}`}>Latest digest: {formatDayLong(latest)}</Link> : null}
                  </>
                )}
              </EmptyState>
            ) : (
              <BackendError error={digest.error} />
            )}
            </div>
          ) : (
            <div className="space-y-4">
              <FilterBar
                filters={filters}
                onChange={setFilters}
                counts={{ all: digest.data.papers.length, keep: digest.data.keep, maybe: digest.data.maybe }}
                journals={digest.data.journals}
                journalLabels={digest.data.feed_names}
                tags={digest.data.tags}
                interests={interests}
              />
              <ShowingLine shown={visible.length} total={digest.data.papers.length} onClear={isFiltered ? () => setSp(new URLSearchParams(), { replace: true }) : undefined} />
              {visible.length === 0 ? (
                <EmptyState title="No papers match">
                  <Button variant="text" onClick={() => setSp(new URLSearchParams(), { replace: true })}>
                    Clear filters
                  </Button>
                </EmptyState>
              ) : (
                <div className="rounded-lg border border-border bg-surface divide-y divide-rule">
                  {visible.map((p, i) => (
                    <DigestRow
                      key={`${p.doi ?? p.title}-${i}`}
                      paper={p}
                      date={date}
                      tagHref={tagHref}
                      showDate={false}
                      displayName={p.feed_name ?? digest.data.feed_names[p.journal]}
                      zotero={p.doi ? digest.data.zotero[p.doi] : undefined}
                      noteStem={p.doi ? digest.data.notes[p.doi] : undefined}
                      zoteroState={digest.data.zotero_state}
                      fitMax={fitMax}
                      rankedOnly={ranked}
                    />
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      </TwoColumn>
    </PageFrame>
  );
}

function DigestDayHeader({
  date,
  digest,
  poolCount,
  prev,
  next,
  suffix,
}: {
  date: string;
  digest: Digest | undefined;
  /** papers fetched that day (the pool), when known */
  poolCount: number | null;
  prev: string | null;
  next: string | null;
  /** what follows the date in the arrows' links: the map with its range, or nothing */
  suffix: string;
}) {
  const summary = digest
    ? (digest.ranked_only ? [plural(digest.papers.length, "paper"), "best fit first"] : [plural(digest.keep, "kept", "kept"), plural(digest.maybe, "maybe", "maybe")])
        .concat(digest.title_only ? [plural(digest.title_only, "title-only", "title-only")] : [])
        .join(", ")
    : null;
  const model = digest?.model ? (
    <>
      {digest.ranked_only ? `Ranked by ${digest.model}, not screened` : `Screened by ${digest.model}`}
      {digest.prefilter?.pool != null && digest.prefilter.kept != null ? ` · ${digest.prefilter.kept} of ${plural(digest.prefilter.pool, "new paper")} ranked high enough` : ""}
      {digest.prefilter?.misses ? ` · ${digest.prefilter.misses} found by spot checks` : ""}
    </>
  ) : null;
  return (
    <DayHeader
      date={formatDayLong(date)}
      summary={summary}
      prev={{ to: prev ? `/digests/${prev}${suffix}` : null, label: "Previous digest" }}
      next={{ to: next ? `/digests/${next}${suffix}` : null, label: "Next digest" }}
      link={
        poolCount != null ? (
          <Link to={`/feeds/${date}`} className="text-link no-underline hover:underline">
            Everything fetched for this day
          </Link>
        ) : null
      }
      below={model}
    />
  );
}

// ---- filtering -------------------------------------------------------------

function applyFilters(papers: DigestPaper[], f: DigestFilters): DigestPaper[] {
  const q = f.q.trim().toLowerCase();
  const tag = f.tag.toLowerCase();
  let out = papers.filter((p) => {
    if (f.show !== "all" && p.bucket !== f.show) return false;
    if (f.source && p.journal !== f.source) return false;
    if (tag && !p.tags.some((t) => t.toLowerCase() === tag)) return false;
    if (f.closest && p.best_theme !== f.closest) return false;
    if (q) {
      const hay = `${p.title}\n${p.relevance}\n${p.abstract ?? ""}\n${p.journal}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
  if (f.sort === "journal") {
    out = [...out].sort((a, b) => a.journal.localeCompare(b.journal) || a.title.localeCompare(b.title));
  } else if (f.sort === "title") {
    out = [...out].sort((a, b) => a.title.localeCompare(b.title));
  }
  return out;
}
