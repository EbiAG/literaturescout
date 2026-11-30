import { useMemo } from "react";
import { Working } from "@/components/Working";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { Badge } from "@/components/Badge";
import { Button } from "@/components/Button";
import { useStaleLine } from "@/components/digests/StatusBadges";
import { EmptyState } from "@/components/EmptyState";
import { NoteReader } from "@/components/notes/NoteReader";
import { PageHeader } from "@/components/PageHeader";
import { TabStrip } from "@/components/TabStrip";
import { formatDayLong, plural } from "@/lib/format";
import { exportNotesUrl, MAX_PICKS, useCandidates, useNote, usePapers, type PaperRow, type PapersResponse, type WriteState } from "@/lib/papers";
import { NothingMatches, RowWriteNote, useWritePicks, WriteAction, ZoteroList } from "@/components/papers/WriteNotes";
import { useRenameNotes } from "@/components/papers/RenameNotes";
import { inputClass, Segmented, Select, selectClass } from "@/components/Form";
import { FilterBar, FilterField } from "@/components/layout/FilterBar";
import { useState } from "react";
import { cn } from "@/lib/utils";
import { PaperTitle } from "@/components/PaperTitle";

type Show = "all" | "note" | "queued" | "failed" | "in_progress" | "nonote";
type Filters = { show: Show; type: "" | "summary" | "none"; tag: string; coll: string; year: string; stars: string; q: string; sort: "date" | "year" | "title" };
const DEFAULTS: Filters = { show: "all", type: "", tag: "", coll: "", year: "", stars: "", q: "", sort: "date" };

export default function PapersPage() {
  const { stem } = useParams<{ stem: string }>();
  if (stem) return <NoteView stem={stem} />;
  return <PapersList />;
}

function readFilters(sp: URLSearchParams): Filters {
  const g = (k: keyof Filters) => sp.get(k) ?? "";
  const show = g("show");
  const type = g("type");
  const sort = g("sort");
  return {
    show: (["note", "queued", "failed", "in_progress", "nonote"].includes(show) ? show : "all") as Show,
    type: (type === "summary" || type === "none" ? type : "") as Filters["type"],
    tag: g("tag"),
    coll: g("coll"),
    year: g("year"),
    stars: g("stars"),
    q: g("q"),
    sort: (sort === "year" || sort === "title" ? sort : "date") as Filters["sort"],
  };
}

function PapersList() {
  const papers = usePapers();
  const [sp, setSp] = useSearchParams();
  const f = readFilters(sp);
  const set = (patch: Partial<Filters>) => {
    const next = { ...f, ...patch };
    const out = new URLSearchParams();
    (Object.keys(DEFAULTS) as (keyof Filters)[]).forEach((k) => {
      if (next[k] !== DEFAULTS[k]) out.set(k, next[k]);
    });
    setSp(out, { replace: true });
  };
  const data = papers.data;
  const rows = useMemo(() => (data ? applyFilters(data.rows, f) : []), [data, f]);
  // the Show counts follow every other filter, so "Has note 1" means one note matches the year, stars, tag...
  const base = useMemo(() => (data ? applyFilters(data.rows, { ...f, show: "all" }) : []), [data, f]);
  const [selected, setSelected] = useState<Set<string>>(() => new Set());
  const [selecting, setSelecting] = useState(false);
  const toggleSelected = (id: string) =>
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  const selectedRows = rows.filter((r) => selected.has(r.id));
  // Write notes: Show No note lists the papers of the Zotero library that are not on the list
  const write = data?.write ?? null;
  const writeOn = Boolean(write?.available);
  const noNote = writeOn && f.show === "nonote";
  const candidates = useCandidates({ q: f.q, coll: f.coll, year: f.year, sort: f.sort }, writeOn);
  const picks = useWritePicks();
  const zotero = candidates.data;
  const rename = useRenameNotes(); // notes named after a citekey their paper no longer has (after a Zotero clean-up)
  const stale = useStaleLine(papers.data?.zotero_state === "stale");

  if (!data) {
    return (
      <Frame>
        {papers.isError ? <EmptyState title="Could not load the papers">{(papers.error as Error).message}</EmptyState> : <Working>Loading</Working>}
      </Frame>
    );
  }
  const t = data.totals;
  const all = data.rows.length;
  const n = {
    notes: base.filter((r) => r.kind === "note").length,
    queued: base.filter((r) => r.queued).length,
    in_progress: base.filter((r) => r.in_progress).length,
    failed: base.filter((r) => r.failed).length,
  };
  const segments: [Show, string, number | null][] = [
    ["all", "All", base.length],
    ["note", "Has note", n.notes],
    ["queued", "Queued", n.queued],
    ...(t.in_progress || n.in_progress ? ([["in_progress", "In progress", n.in_progress]] as [Show, string, number | null][]) : []),
    ["failed", "Failed", n.failed],
    ...(writeOn ? ([["nonote", "No note", zotero?.total ?? null]] as [Show, string, number | null][]) : []),
  ];
  const isFiltered = sp.toString() !== "";
  const clearFilters = () => {
    picks.clear();
    setSp(new URLSearchParams(), { replace: true });
  };

  return (
    <Frame
      actions={
        <ExportNotes rows={noNote ? [] : selectedRows.length ? selectedRows : rows} selection={selectedRows.length > 0} selecting={selecting} />
      }
      bar={
        <FilterBar flush>
          <FilterField label="Show" group>
            <Segmented
              label="Show"
              value={f.show}
              onChange={(v) => {
                if (v !== "nonote") picks.clear(); // the picks belong to No note
                set({ show: v });
              }}
              options={segments.map(([v, label, n]) => ({ value: v, label: n == null ? label : `${label} ${n}` }))} />
          </FilterField>
          <FilterField label="Summary" width="11rem">
            <select className={cn(selectClass, "disabled:opacity-50", f.type && "text-link font-semibold")} disabled={noNote} value={f.type} onChange={(e) => set({ type: e.target.value as Filters["type"] })} aria-label="Summary">
              <option value="">Any</option>
              <option value="summary">Has summary</option>
              <option value="none">No summary</option>
            </select>
          </FilterField>
          <FilterField label="Tag" width="10rem">
            <select className={cn(selectClass, "disabled:opacity-50", f.tag && "text-link font-semibold")} disabled={noNote} value={f.tag} onChange={(e) => set({ tag: e.target.value })} aria-label="Tag">
              <option value="">All tags</option>
              {data.facets.tags.map((x) => (
                <option key={x} value={x}>
                  #{x}
                </option>
              ))}
            </select>
          </FilterField>
          <FilterField label="Collection" width="11rem">
            <select className={selectClass} value={f.coll} onChange={(e) => set({ coll: e.target.value })} aria-label="Collection">
              <option value="">All collections</option>
              {(noNote ? (zotero?.collections ?? []) : data.facets.collections).map((x) => (
                <option key={x} value={x}>
                  {x}
                </option>
              ))}
            </select>
          </FilterField>
          <FilterField label="Year" width="6rem">
            <select className={selectClass} value={f.year} onChange={(e) => set({ year: e.target.value })} aria-label="Year">
              <option value="">Any</option>
              {(noNote ? (zotero?.years ?? []) : data.facets.years).map((x) => (
                <option key={x} value={x}>
                  {x}
                </option>
              ))}
            </select>
          </FilterField>
          {data.display.stars ? (
            <FilterField label="Stars" width="7rem">
              <select className={cn(selectClass, "disabled:opacity-50")} disabled={noNote} value={f.stars} onChange={(e) => set({ stars: e.target.value })} aria-label="Stars">
                <option value="">Any</option>
                <option value="1">⭐ and up</option>
                <option value="2">⭐⭐ and up</option>
                <option value="3">⭐⭐⭐</option>
              </select>
            </FilterField>
          ) : null}
          <FilterField label="Sort" width="8rem" className="md:ml-auto">
            <select className={selectClass} value={f.sort} onChange={(e) => set({ sort: e.target.value as Filters["sort"] })} aria-label="Sort">
              <option value="date">Newest</option>
              <option value="year">Year</option>
              <option value="title">Title</option>
            </select>
          </FilterField>
          {/* Search on a row of its own, with Write notes beside it (the button acts on what Show No note and Search find) */}
          <div className="basis-full h-0" aria-hidden />
          <FilterField label="Search" grow note={noNote && !write?.running ? `Select up to ${MAX_PICKS} papers below to have their notes written.` : undefined}>
            <input
              type="search"
              className={inputClass}
              placeholder={noNote ? "Title, author, citekey or DOI" : "Title, author, tag or citekey"}
              value={f.q}
              onChange={(e) => set({ q: e.target.value })}
              aria-label="Search papers"
            />
          </FilterField>
          <WriteAction write={write} picks={noNote ? picks.picks : []} onStarted={picks.clear} />
        </FilterBar>
      }
      subtitle={
        <>
          {t.notes} with a note, {t.queued} queued, {t.in_progress} in progress,{" "}
          <span className={cn(t.failed && "text-danger font-medium")}>{t.failed} failed</span>.
          {data.zotero_state !== "ok" ? (
            <span className="text-muted-foreground">
              {" "}
              {data.zotero_state === "unavailable" ? "Zotero unavailable: only notes are listed." : `${stale}.`}
            </span>
          ) : null}
        </>
      }
    >
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-label text-muted-foreground tabular">
        {noNote ? (
          <span>
            Showing {zotero?.items.length ?? 0} of {zotero?.total ?? 0} in your Zotero library
            {zotero && zotero.items.length < zotero.total ? ". Add words to narrow it down." : null}
          </span>
        ) : (
          <span>
            Showing {rows.length} of {all}
          </span>
        )}
        {!noNote && (selecting || rows.some((r) => r.stem)) ? (
          <button
            type="button"
            className="text-link hover:underline"
            onClick={() => {
              if (selecting) setSelected(new Set());
              setSelecting((v) => !v);
            }}
          >
            {selecting ? "Done selecting" : "Select papers"}
          </button>
        ) : null}
        {!noNote && selecting && rows.some((r) => r.stem) ? (
          <>
            <span className="text-ink-2">{selectedRows.length} selected</span>
            <button type="button" className="text-link hover:underline" onClick={() => setSelected(new Set(rows.filter((r) => r.stem).map((r) => r.id)))}>
              Select all shown
            </button>
            {selected.size ? (
              <button type="button" className="text-link hover:underline" onClick={() => setSelected(new Set())}>
                Clear
              </button>
            ) : null}
          </>
        ) : null}
        {isFiltered ? (
          <button type="button" className="text-link hover:underline" onClick={clearFilters}>
            Clear filters
          </button>
        ) : null}
        {!noNote ? rename.toggle : null}
      </div>
      {!noNote ? rename.panel : null}

      {noNote ? (
        !zotero ? (
          <Working>Loading</Working>
        ) : zotero.items.length || picks.picks.length ? (
          <ZoteroList items={zotero.items} picks={picks.picks} checks={picks.checks} running={Boolean(write?.running)} onToggle={picks.toggle} />
        ) : f.q || f.coll || f.year ? (
          <EmptyState title="No paper in your Zotero library matches.">
            <NothingMatches />
          </EmptyState>
        ) : (
          <EmptyState title="Every paper in your Zotero library has a note or is queued for one." />
        )
      ) : rows.length === 0 ? (
        <EmptyState title={all === 0 ? "No papers yet" : "No papers match"}>
          {all === 0 ? (
            "Papers with a note and papers you tag in Zotero appear here."
          ) : (
            <Button variant="text" onClick={clearFilters}>
              Clear filters
            </Button>
          )}
        </EmptyState>
      ) : (
        <div className="rounded-lg border border-border bg-surface divide-y divide-rule">
          {rows.map((r) => (
            <PaperRowItem key={r.id} row={r} write={write} zoteroState={data.zotero_state} tagsMode={data.display.tags} tagHref={(tag) => `/papers?tag=${encodeURIComponent(tag)}`} selected={selected.has(r.id)} onSelect={selecting && r.stem ? () => toggleSelected(r.id) : undefined} />
          ))}
        </div>
      )}
    </Frame>
  );
}

function Frame(props: { subtitle?: React.ReactNode; actions?: React.ReactNode; bar?: React.ReactNode; children: React.ReactNode }) {
  return <PapersFrame view="list" {...props} />;
}

/** The Papers page frame shared by its views: header, then the List | Tags | Graph strip, then
 *  `bar` (the view's filter bar or controls) flush under the strip. The header's actions stay on
 *  the title row, so the strip sits at the same y on every view. */
export function PapersFrame({
  view,
  subtitle,
  actions,
  bar,
  children,
}: {
  view: "list" | "tags" | "graph";
  subtitle?: React.ReactNode;
  actions?: React.ReactNode;
  bar?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <div className="space-y-5">
      <div>
        <PageHeader title="Papers" status={subtitle} actions={actions} />
        <TabStrip
          className="mt-2"
          label="Papers views"
          tabs={[
            { to: "/papers", label: "List", active: view === "list" },
            { to: "/papers/tags", label: "Tags", active: view === "tags" },
            { to: "/papers/graph", label: "Graph", active: view === "graph" },
          ]}
        />
        {bar}
      </div>
      {children}
    </div>
  );
}

/** Export the listed notes: a zip of markdown as on disk,
 * plain markdown (callouts flattened, wikilinks as text) or simple HTML.
 * In the page header, so the label sits beside the select (the header keeps one row). */
function ExportNotes({ rows, selection, selecting }: { rows: PaperRow[]; selection?: boolean; selecting?: boolean }) {
  const [flavour, setFlavour] = useState<"obsidian" | "plain" | "html" | "keys">("obsidian");
  const stems = rows.map((r) => r.stem).filter((s): s is string => Boolean(s));
  if (!stems.length && !selecting) return null;
  const papers = stems.length;
  const label = `${selection ? "Download selected: " : "Download "}${plural(papers, "paper")}`;
  return (
    <div className="flex flex-wrap md:flex-nowrap items-center gap-2">
      <label className="flex items-center gap-2">
        <span className="text-label text-muted-foreground">Export</span>
        <Select
          value={flavour}
          onChange={setFlavour}
          options={[
            { value: "obsidian", label: "Markdown, as in the folder" },
            { value: "plain", label: "Plain Markdown" },
            { value: "html", label: "HTML pages" },
            { value: "keys", label: "Zotero item keys, CSV" },
          ]}
          className="w-auto"
        />
      </label>
      {stems.length ? (
        <a href={exportNotesUrl(stems, flavour)} download className="inline-flex items-center h-control px-3.5 rounded-md border border-control bg-surface text-button font-medium text-ink no-underline hover:bg-neutral-soft whitespace-nowrap">
          {label}
        </a>
      ) : (
        <span className="inline-flex items-center h-control text-label text-muted-foreground">Select papers below</span>
      )}
    </div>
  );
}

/** One paper (DESIGN.md "Papers list" mockup): badges, title, meta, tags; date on the right. */
function PaperRowItem({
  row,
  write = null,
  zoteroState,
  tagHref,
  tagsMode = "both",
  selected = false,
  onSelect,
}: {
  row: PaperRow;
  /** Write notes: a Queued or Failed row gets Write note, a note without the summary Write summary */
  write?: WriteState | null;
  zoteroState: PapersResponse["zotero_state"];
  tagHref: (t: string) => string;
  tagsMode?: "topics" | "both";
  selected?: boolean;
  /** present when the row has a note that can be selected for export */
  onSelect?: () => void;
}) {
  const dim = zoteroState !== "ok";
  const href = row.stem ? `/papers/${encodeURIComponent(row.stem)}` : null;
  const ext = row.doi ? `https://doi.org/${row.doi}` : row.zotero_key ? `zotero://select/library/items/${row.zotero_key}` : null;
  const meta = [row.authors_short, row.publisher, row.year ? String(row.year) : row.year_raw]
    .filter(Boolean)
    .join(" · ");
  const dateText = row.date ? `${row.date_label} ${formatDayLong(row.date).replace(/^\w+ /, "")} ${row.date.slice(0, 4)}` : row.date_label;
  return (
    <article className={cn("long-row px-4 py-3.5 grid grid-cols-1 md:grid-cols-[1fr_auto] gap-x-6 gap-y-1", row.failed && "bg-danger-soft", selected && "bg-accent-soft/40")}>
      <div className="min-w-0 space-y-1">
        <div className="flex items-start gap-2">
          {onSelect ? (
            <input type="checkbox" checked={selected} onChange={onSelect} aria-label={`Select ${row.title} for export`} className="size-4 mt-1 shrink-0 accent-[var(--accent)]" />
          ) : null}
          {row.stars ? (
            <span className="text-badge mt-0.5 shrink-0 whitespace-nowrap" title={plural(row.stars, "star")}>
              {"⭐".repeat(row.stars)}
            </span>
          ) : null}
          <h2 className="text-card-title font-semibold text-ink min-w-0">
            {href ? (
              <Link to={href} className="text-ink no-underline hover:text-link hover:underline">
                <PaperTitle title={row.title} />
              </Link>
            ) : ext ? (
              <a href={ext} target={row.doi ? "_blank" : undefined} rel="noreferrer" className="text-ink no-underline hover:text-link hover:underline">
                <PaperTitle title={row.title} />
              </a>
            ) : (
              row.title
            )}
            {/* exception badges only, in line with the title */}
            {row.queued || row.in_progress || row.failed || (row.kind === "note" && !row.summary) || (row.kind === "note" && !row.in_zotero && zoteroState === "ok") ? (
              <span className="inline-flex flex-wrap items-center gap-1.5 ml-2 align-middle">
                {row.queued ? <Badge kind="queued" dim={dim} /> : null}
                {row.in_progress ? <Badge kind="in-progress" dim={dim} /> : null}
                {row.failed ? <Badge kind="failed" dim={dim}>{row.failures ? `Failed ×${row.failures}` : "Failed"}</Badge> : null}
                {row.kind === "note" && !row.summary ? (
                  <Badge kind="no-summary" title="A note with your highlights; the language model has not written the summary yet." />
                ) : null}
                {row.kind === "note" && !row.in_zotero && zoteroState === "ok" ? (
                  <Badge kind="in-zotero" dim title="No Zotero item matches this note's key or DOI">
                    Not in Zotero
                  </Badge>
                ) : null}
              </span>
            ) : null}
          </h2>
        </div>
        <div className="flex flex-wrap items-baseline gap-x-2 text-label text-muted-foreground">
          {meta ? <span className={cn(row.authors_short && "text-ink-2")}>{meta}</span> : null}
          {row.citekey ? <span className="font-mono text-mono-small">{row.citekey}</span> : null}
          {row.highlights_total ? <span className="tabular">· {plural(row.highlights_total, "highlight")}</span> : null}
          {row.takeaways ? <span className="tabular">· {plural(row.takeaways, "takeaway")}</span> : null}
          {row.in_zotero && row.zotero_key && row.kind === "note" ? (
            <a href={`zotero://select/library/items/${row.zotero_key}`} className="text-muted-foreground no-underline hover:text-link hover:underline" title="Open in Zotero">
              · Zotero
            </a>
          ) : null}
          <RowWriteNote row={row} write={write} />
        </div>
        {row.reason ? <p className="text-label text-danger">{row.reason}</p> : null}
        <TagRows zoteroTags={row.zotero_tags} topics={row.topics} tagHref={tagHref} mode={tagsMode} />
      </div>
      <div className={cn("font-mono text-mono-small tabular whitespace-nowrap md:text-right", row.failed ? "text-danger" : "text-muted-foreground")}>{dateText}</div>
    </article>
  );
}

/** Tag rows (papers.tags): with "both", the user's Zotero tags and the app's tags (the note's topics) as two
 * labelled rows; with "topics", the app's tags alone without a label. In the UI "tags" always means the app's. */
/** `after` goes at the end of the note's own Tags row (the note page's Edit tags), which then shows even when empty. */
export function TagRows({
  zoteroTags,
  topics,
  tagHref,
  mode = "both",
  after,
}: {
  zoteroTags: string[];
  topics: string[];
  tagHref: (t: string) => string;
  mode?: "topics" | "both";
  after?: React.ReactNode;
}) {
  // the label in its own column, so wrapped tags hang under the first tag, not under the label
  const Row = ({ label, tags, end }: { label: string | null; tags: string[]; end?: React.ReactNode }) => {
    if (!tags.length && !end) return null;
    const list = (
      <div className="min-w-0 flex flex-wrap items-baseline gap-x-3 gap-y-0.5">
        {tags.map((t) => (
          <Link key={t} to={tagHref(t)} className="font-mono text-mono-small text-muted-foreground no-underline hover:text-link hover:underline">
            #{t}
          </Link>
        ))}
        {end}
      </div>
    );
    return label ? (
      <div className="grid grid-cols-[5rem_minmax(0,1fr)] items-baseline gap-x-3">
        <span className="text-label text-muted-foreground">{label}</span>
        {list}
      </div>
    ) : (
      list
    );
  };
  if (mode === "topics") return <Row label={null} tags={topics} end={after} />;
  if (!zoteroTags.length && !topics.length && !after) return null;
  return (
    <div className="space-y-0.5">
      <Row label="Zotero tags" tags={zoteroTags} />
      <Row label="Tags" tags={topics} end={after} />
    </div>
  );
}

function applyFilters(rows: PaperRow[], f: Filters): PaperRow[] {
  const q = f.q.trim().toLowerCase();
  let out = rows.filter((r) => {
    if (f.show === "note" && r.kind !== "note") return false;
    if (f.show === "queued" && !r.queued) return false;
    if (f.show === "failed" && !r.failed) return false;
    if (f.show === "in_progress" && !r.in_progress) return false;
    if (f.show === "nonote") return false; // Show No note lists Zotero's papers instead (ZoteroList)
    if (f.type && (r.kind !== "note" || r.summary !== (f.type === "summary"))) return false;
    if (f.tag && !r.tags.some((t) => normTag(t) === normTag(f.tag)) && !r.topics.some((t) => normTag(t) === normTag(f.tag))) return false;
    if (f.coll && !r.collections.includes(f.coll)) return false;
    if (f.year && String(r.year) !== f.year) return false;
    if (f.stars && r.stars < Number(f.stars)) return false;
    if (q) {
      const hay = `${r.title}\n${r.authors_short}\n${r.citekey ?? ""}\n${r.doi ?? ""}\n${r.publisher ?? ""}\n${r.tags.join(" ")}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
  if (f.sort === "year") out = [...out].sort((a, b) => (b.year ?? 0) - (a.year ?? 0) || a.title.localeCompare(b.title));
  else if (f.sort === "title") out = [...out].sort((a, b) => a.title.localeCompare(b.title));
  return out;
}

/** DESIGN.md: tags match ignoring case, spaces, hyphens and underscores. */
function normTag(t: string): string {
  return t.toLowerCase().replace(/[\s_-]+/g, "");
}

// ---- reader -----------------------------------------------------------------

/** The title says it; the server's line shows only when it adds something (review P19). */
function NoNote({ message }: { message: string }) {
  const same = /^no (such )?note\b/i.test(message.trim());
  return <EmptyState title="No such note">{same ? null : message}</EmptyState>;
}

function NoteView({ stem }: { stem: string }) {
  const note = useNote(stem);
  if (note.isPending) return <Working>Loading</Working>;
  if (note.isError) {
    return (
      <div className="space-y-5">
        <Link to="/papers" className="text-button font-medium no-underline hover:underline">
          ← All papers
        </Link>
        <NoNote message={(note.error as Error).message} />
      </div>
    );
  }
  return <NoteReader note={note.data} stem={stem} />;
}
