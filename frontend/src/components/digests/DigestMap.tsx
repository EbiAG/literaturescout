import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Badge } from "@/components/Badge";
import { Button } from "@/components/Button";
import { Working } from "@/components/Working";
import { VoteButtons } from "@/components/VoteButtons";
import { EmptyState } from "@/components/EmptyState";
import { SettingsLine } from "@/components/SettingsLine";
import { NumberInput, Segmented } from "@/components/Form";
import { ViewControls, ViewField, ViewSearch, ViewSwitch } from "@/components/ViewControls";
import { DATE_RE, DaysFields, daysTracks, readRange } from "@/components/digests/DaysRange";
import { FitLines } from "@/components/digests/FitLines";
import { DEFAULT_K, Dot, type Layout, ORDER, PAD, R, STYLE, runLayout, wrapLabel } from "@/components/digests/mapLayout";
import { type MapPaper, type MapTheme, type RangeMapResponse, useDigestMap, useEmbedRange, useRangeMap, useStartEmbed } from "@/lib/digests";
import { formatDayLong, formatDayShort, formatStamp, plural, shiftDay } from "@/lib/format";
import type { Fate } from "@/lib/pool";
import { cn } from "@/lib/utils";
import { PaperTitle, plainTitle } from "@/components/PaperTitle";
import { OUTCOME, SPOT_CHECK, outcomeCount } from "@/lib/outcomes";

/**
 * The Ranking map: the pooled papers
 * of one day, or of a range ending on it, on a polygon of the Interests
 * themes. The themes are the vertices; a paper sits at the weighted mean of
 * the vertices, its fits sharpened so a paper that fits one interest sits by
 * that vertex, one that fits several sits between them and a flat profile
 * sits in the centre. Fill is the fate, opacity the best fit. A selected
 * paper or interest shows in the side panel; the lines per day sit below.
 * The range is the Days control shared with Export (DaysRange). The controls are laid out as the Graph view's
 * (ViewControls): the fields (Days, From, To, Papers, Pull to interests), then Skipped papers, Search and Reset view.
 */
type Sel = { kind: "paper"; key: string } | { kind: "theme"; index: number } | null;
type Show = "all" | "both" | "keep" | "maybe";
type Paper = MapPaper & { day: string; key: string };
type Data = {
  themes: MapTheme[];
  papers: Paper[];
  /** every paper of the mapped days by fate, whatever Papers is set to */
  totals: Partial<Record<Fate, number>>;
  /** mapped days */
  days: number;
  model: string | null;
  embedded_at: string | null;
  refit_at: string | null;
};

const SHOWS: { value: Show; label: string }[] = [
  { value: "all", label: "All" },
  { value: "both", label: "Kept and Maybe" },
  { value: "keep", label: "Kept" },
  { value: "maybe", label: "Maybe" },
];
// a ranked digest has no Maybe: "both" (kept and maybe) is its kept papers
const SHOWS_RANKED: { value: Show; label: string }[] = [
  { value: "all", label: "All" },
  { value: "both", label: "Kept" },
];

/** Days ranked without a model: their papers are `kept`, none kept, marked Maybe or dropped by a model. */
function rankedOnly(t: Partial<Record<Fate, number>>): boolean {
  return Boolean(t.kept) && !t.keep && !t.maybe && !t.drop && !t.unscored;
}

function sumCounts(list: Partial<Record<Fate, number>>[]): Partial<Record<Fate, number>> {
  const totals: Partial<Record<Fate, number>> = {};
  for (const c of list) for (const [f, n] of Object.entries(c)) totals[f as Fate] = (totals[f as Fate] ?? 0) + (n ?? 0);
  return totals;
}
const FATES: Record<Show, string> = { all: "all", both: "keep,kept,maybe", keep: "keep,kept", maybe: "maybe" };
const LINES_DAYS = 30;

function inShow(show: Show, fate: Fate): boolean {
  if (show === "all") return true;
  if (show === "maybe") return fate === "maybe";
  const kept = fate === "keep" || fate === "kept";
  return show === "keep" ? kept : kept || fate === "maybe";
}

export function DigestMap({ date, rankedOnly: rankedDay }: { date: string; /** the page's digest is ranked only (until the map's own counts say) */ rankedOnly?: boolean }) {
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  // the range: this day, a window of N days ending on it, or two dates (To is the page's day)
  const rangeSel = readRange(params, date);
  const { start, from: fromParam } = rangeSel;
  const single = start === date;
  const showParam = params.get("show") as Show | null;
  const rawShow: Show = showParam && SHOWS.some((s) => s.value === showParam) ? showParam : single ? "all" : "both";
  const set = (patch: Record<string, string | null>) => {
    const out = new URLSearchParams(params);
    for (const [k, v] of Object.entries(patch)) {
      if (v == null) out.delete(k);
      else out.set(k, v);
    }
    setParams(out, { replace: true });
  };
  // To is the page's day: typing one goes there with the range settings, as the calendar does
  const goTo = (to: string) => {
    if (!DATE_RE.test(to) || to === date) return;
    const out = new URLSearchParams(params);
    out.delete("paper");
    out.delete("interest");
    if (fromParam && fromParam > to) out.set("from", to);
    const qs = out.toString();
    navigate(`/digests/${to}/map${qs ? `?${qs}` : ""}`);
  };

  const day = useDigestMap(date, single);
  // ranked only (no Maybe to show): from the day's counts, or the range's counts whatever Papers is set to
  const rangeCounts = useRangeMap(start, date, "all", false, !single);
  const ranked = single
    ? day.data?.status === "ready" ? rankedOnly(day.data.counts) : Boolean(rankedDay)
    : rangeCounts.data ? rankedOnly(sumCounts(rangeCounts.data.days.map((x) => x.counts))) : false;
  const show: Show = ranked && rawShow !== "all" ? "both" : rawShow;
  const range = useRangeMap(start, date, FATES[show], true, !single);
  const lines = useRangeMap(shiftDay(date, -(LINES_DAYS - 1)), date, "keep", false, single);
  const { mutate: startEmbed, isPending: starting } = useStartEmbed();
  const embedRange = useEmbedRange();
  const [k, setK] = useState(DEFAULT_K);
  const [showCut, setShowCut] = useState(false);
  const [q, setQ] = useState("");
  const [selected, setSelected] = useState<Sel>(() => readSel(params));

  // the selection has an address, like the Graph view's: &paper=12 (or &paper=2026-11-03:12 in a range) or &interest=3
  useEffect(() => {
    const want = selected?.kind === "paper" ? { paper: selected.key } : selected?.kind === "theme" ? { interest: String(selected.index) } : {};
    const have = { paper: params.get("paper") ?? undefined, interest: params.get("interest") ?? undefined };
    if ((have.paper ?? null) === ((want as { paper?: string }).paper ?? null) && (have.interest ?? null) === ((want as { interest?: string }).interest ?? null)) return;
    const out = new URLSearchParams(params);
    out.delete("paper");
    out.delete("interest");
    for (const [key, v] of Object.entries(want)) out.set(key, v);
    setParams(out, { replace: true });
  }, [selected, params, setParams]);

  // opening a day's map is the trigger: a day that is not embedded, or stale, is started once
  const started = useRef<string | null>(null);
  useEffect(() => {
    const st = day.data?.status;
    const key = `${date}:${st}`;
    if (single && (st === "none" || st === "stale") && started.current !== key && !starting) {
      started.current = key;
      startEmbed(date);
    }
  }, [single, day.data?.status, date, starting, startEmbed]);

  const scope = `${date}:${start}`;
  const firstScope = useRef(scope);
  useEffect(() => {
    if (firstScope.current === scope) return;
    firstScope.current = scope;
    setSelected(null);
    setQ("");
  }, [scope]);

  // one shape for a day and for a range
  const data: Data | null = useMemo(() => {
    if (single) {
      const d = day.data;
      if (!d || d.status !== "ready") return null;
      return { themes: d.themes, papers: d.papers.map((p) => ({ ...p, day: date, key: String(p.index) })), totals: d.counts, days: 1, model: d.model, embedded_at: d.embedded_at, refit_at: d.refit_at };
    }
    const r = range.data;
    if (!r || r.status !== "ready") return null;
    const ready = r.days.filter((x) => x.status === "ready");
    const totals = sumCounts(ready.map((x) => x.counts));
    const papers: Paper[] = r.papers.map((p) => ({ ...p, embed_score: null, key: `${p.day}:${p.index}` }));
    return { themes: r.themes, papers, totals, days: ready.length, model: r.model, embedded_at: null, refit_at: null };
  }, [single, day.data, range.data, date]);
  const shown = useMemo(() => (data ? data.papers.filter((p) => inShow(show, p.fate) && (showCut || p.fate !== "cut")) : []), [data, show, showCut]);
  const layout = useMemo(() => (data ? runLayout(data.themes, shown, k, { rScale: single ? 1 : 0.85, collide: shown.length <= 2500 }) : null), [data, shown, k, single]);
  const matches = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return needle && data ? new Set(data.papers.filter((p) => p.title.toLowerCase().includes(needle)).map((p) => p.key)) : null;
  }, [data, q]);
  const linesData: RangeMapResponse | undefined = single ? lines.data : range.data;

  const controls = (
    <ViewControls
      columns={daysTracks(rangeSel) + 3}
      toggle={show === "all" ? <ViewSwitch label={`${OUTCOME.cut.label} papers`} on={showCut} onChange={setShowCut} /> : null}
      search={
        <ViewSearch
          value={q}
          onChange={setQ}
          placeholder="Title"
          title="Find a paper on the map"
          onEnter={() => {
            if (!matches?.size || !layout) return;
            const first = layout.nodes.find((n) => matches.has(n.paper.key));
            if (first) setSelected({ kind: "paper", key: first.paper.key });
          }}
        />
      }
      onReset={() => {
        setK(DEFAULT_K);
        setShowCut(false);
        setQ("");
        setSelected(null);
      }}
    >
      <DaysFields
        date={date}
        range={rangeSel}
        // back to one day: Papers back to its one-day default too
        onRange={(p) => set({ ...p, paper: null, interest: null, ...(p.days === null && p.from === null ? { show: null } : {}) })}
        onTo={goTo}
      />
      <ViewField label="Papers" wide group>
        <Segmented value={show} onChange={(v) => set({ show: v === (single ? "all" : "both") ? null : v })} options={ranked ? SHOWS_RANKED : SHOWS} label="Papers" />
      </ViewField>
      <ViewField label="Pull to interests">
        <NumberInput value={k} onChange={setK} min={1} max={10} className="max-w-none" title="How strongly a paper is pulled to its closest interest" />
      </ViewField>
    </ViewControls>
  );

  const body = single ? <DayState d={day} date={date} startEmbed={startEmbed} starting={starting} /> : <RangeState r={range} onEmbed={() => embedRange.mutate({ start, end: date })} busy={embedRange.isPending} />;

  return (
    <div className="space-y-4">
      {controls}
      {body}
      {data && layout ? (
        <div className="grid gap-x-column-gap gap-y-4 lg:grid-cols-[minmax(0,1fr)_var(--spacing-side)] items-start">
          <MapCanvas data={data} layout={layout} selected={selected} matches={matches} onSelect={setSelected} single={single} />
          <SidePanel data={data} layout={layout} selected={selected} onSelect={setSelected} single={single} start={start} end={date} ranked={ranked} />
        </div>
      ) : null}
      {linesData && linesData.status === "ready" && linesData.days.length ? (
        <section className="space-y-2">
          <h3 className="text-row-title font-semibold text-ink">Fit per day</h3>
          <FitLines d={linesData} mark={single ? date : undefined} />
        </section>
      ) : null}
    </div>
  );
}

/** An interest's weight as its priority (review I10, D29): High about 1.15, Low about 0.85, the nearest one; Normal says nothing. */
function priority(weight: number): string | null {
  if (weight >= 1.075) return "High priority";
  if (weight <= 0.925) return "Low priority";
  return null;
}

function readSel(params: URLSearchParams): Sel {
  const paper = params.get("paper");
  if (paper) return { kind: "paper", key: paper };
  const theme = Number(params.get("interest"));
  if (params.has("interest") && Number.isInteger(theme) && theme >= 0) return { kind: "theme", index: theme };
  return null;
}

// ---- what a day or a range says before the picture -------------------------------

function DayState({ d, date, startEmbed, starting }: { d: ReturnType<typeof useDigestMap>; date: string; startEmbed: (date: string) => void; starting: boolean }) {
  if (d.isPending) return <Working>Loading</Working>;
  if (d.isError) return <EmptyState title="Could not load the map">{(d.error as Error).message}</EmptyState>;
  const m = d.data;
  if (!m || m.status === "ready") return null;
  if (m.status === "off") return <NotSetUp message={m.message} />;
  if (m.status === "no_pool") return <EmptyState title="Nothing to map">{m.message}</EmptyState>;
  if (m.status === "error") {
    return (
      <EmptyState title="Mapping this day failed">
        <p>{m.message}</p>
        <Button variant="secondary" className="mt-3" onClick={() => startEmbed(date)} busy={starting}>
          Try again
        </Button>
      </EmptyState>
    );
  }
  const pct = m.total ? Math.round((100 * m.done) / m.total) : 0;
  return (
    <div className="rounded-lg border border-border bg-surface p-4 space-y-2" role="status" aria-live="polite">
      <p className="text-body text-ink">
        {m.status === "stale" && m.message ? `${m.message} ` : null}
        <Working inline className="text-inherit">{m.status === "embedding" ? `Mapping, ${m.done} of ${plural(m.total, "paper")}` : `Mapping ${plural(m.total, "paper")}`}</Working>
      </p>
      <div className="h-1.5 w-full rounded bg-neutral-soft overflow-hidden" aria-hidden>
        <div className="h-full bg-link transition-[width] motion-reduce:transition-none" style={{ width: `${pct}%` }} />
      </div>
      <p className="text-label text-muted-foreground">Mapping a day takes a minute or two.</p>
    </div>
  );
}

/**
 * The ranking model or the interests are missing (review D19): one line each, its last word
 * the link to the Settings tab that fixes it (the server's lines end "in Settings → Ranking." / "in Settings → Interests.").
 */
function NotSetUp({ message }: { message?: string | null }) {
  return (
    <EmptyState title="Nothing to map yet">
      <SettingsLine text={message ?? ""} />
    </EmptyState>
  );
}

function RangeState({ r, onEmbed, busy }: { r: ReturnType<typeof useRangeMap>; onEmbed: () => void; busy: boolean }) {
  if (r.isPending) return <Working>Loading</Working>;
  if (r.isError) return <EmptyState title="Could not load the days">{(r.error as Error).message}</EmptyState>;
  const d = r.data;
  if (!d) return null;
  if (d.status === "off") return <NotSetUp message={d.message} />;
  if (!d.days.length) return <EmptyState title="No papers fetched between these days" />;
  const ready = d.days.filter((x) => x.status === "ready").length;
  const mapping = d.days.filter((x) => x.status === "embedding").length;
  return (
    <p className="text-label text-muted-foreground tabular">
      {ready} of {plural(d.days.length, "day")} mapped, {formatDayLong(d.start)} to {formatDayLong(d.end)}
      {d.model ? `, with ${d.model}` : ""}.{" "}
      {mapping ? (
        <Working inline>Mapping {plural(mapping, "day")}</Working>
      ) : d.unmapped ? (
        <Button variant="text" onClick={onEmbed} busy={busy}>
          Map {plural(d.unmapped, "more day")}
        </Button>
      ) : null}
    </p>
  );
}

// ---- the drawing -------------------------------------------------------------

function MapCanvas({ data, layout, selected, matches, onSelect, single }: { data: Data; layout: Layout<Paper>; selected: Sel; matches: Set<string> | null; onSelect: (s: Sel) => void; single: boolean }) {
  const selKey = selected?.kind === "paper" ? selected.key : null;
  const themeIndex = selected?.kind === "theme" ? selected.index : null;
  const nodes = [...layout.nodes].sort((a, b) => (ORDER[a.paper.fate] ?? 1) - (ORDER[b.paper.fate] ?? 1) || Number(a.paper.key === selKey) - Number(b.paper.key === selKey));
  const drawn: Partial<Record<Fate, number>> = {};
  for (const n of layout.nodes) drawn[n.paper.fate] = (drawn[n.paper.fate] ?? 0) + 1;
  const fatesPresent = (Object.keys(STYLE) as Fate[]).filter((f) => drawn[f]);
  const poly = layout.vertices.map((v) => `${v.x},${v.y}`).join(" ");
  // an interest selected: every paper's opacity becomes its fit to that interest, within the range drawn
  const allSims = themeIndex != null ? layout.nodes.map((n) => n.paper.fits[themeIndex] ?? 0) : [];
  const simLo = allSims.length ? Math.min(...allSims) : 0;
  const simHi = allSims.length ? Math.max(...allSims) : 1;
  const byInterest = (p: Paper) => (themeIndex == null ? null : simHi > simLo ? 0.12 + 0.88 * ((p.fits[themeIndex] ?? 0) - simLo) / (simHi - simLo) : 1);

  return (
    <div className="rounded-lg border border-border bg-surface">
      <svg viewBox={layout.viewBox} className="w-full h-auto block" role="img" aria-label={single ? "The day's papers placed between the interests they fit" : "The papers of the range placed between the interests they fit"}>
        <rect x={-(R + PAD)} y={-(R + PAD)} width={2 * (R + PAD)} height={2 * (R + PAD)} fill="transparent" onClick={() => onSelect(null)} />
        {layout.vertices.length > 2 ? <polygon points={poly} className="fill-none stroke-rule" strokeWidth={1} strokeDasharray="4 4" /> : null}
        {layout.vertices.length === 2 ? <line x1={layout.vertices[0].x} y1={layout.vertices[0].y} x2={layout.vertices[1].x} y2={layout.vertices[1].y} className="stroke-rule" strokeDasharray="4 4" /> : null}
        {nodes.length === 0 ? (
          <text x={0} y={0} textAnchor="middle" fontSize={14} className="fill-muted-foreground">
            No papers of this kind
          </text>
        ) : null}
        {nodes.map((n) => {
          const p = n.paper;
          const isSel = p.key === selKey;
          const hit = matches?.has(p.key) ?? false;
          const forInterest = byInterest(p);
          const style = STYLE[p.fate] ?? STYLE.drop;
          return (
            <g
              key={p.key}
              className="cursor-pointer outline-none"
              role="button"
              tabIndex={0}
              aria-label={`${plainTitle(p.title)}, ${style.label}`}
              onClick={() => onSelect(isSel ? null : { kind: "paper", key: p.key })}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  onSelect({ kind: "paper", key: p.key });
                }
              }}
            >
              <title>
                <PaperTitle title={p.title} />
                {single ? "" : ` · ${formatDayLong(p.day)}`}
                {p.best_theme ? ` · ${p.best_theme}` : ""}
              </title>
              <circle cx={n.x} cy={n.y} r={n.r + 4} fill="transparent" />
              {hit ? <circle cx={n.x} cy={n.y} r={n.r + 4} className="fill-none stroke-link" strokeWidth={1.5} strokeDasharray="3 2" /> : null}
              <circle
                cx={n.x}
                cy={n.y}
                r={n.r}
                className={cn(style.className, isSel && "stroke-ink")}
                strokeWidth={isSel ? 2.5 : 1}
                strokeDasharray={p.title_only ? "2 1.5" : undefined}
                opacity={isSel ? 1 : forInterest ?? n.opacity}
              />
            </g>
          );
        })}
        {/* the interests last, so their labels sit over everything */}
        {layout.vertices.map((v, i) => {
          const isSel = themeIndex === i;
          const lines = wrapLabel(v.name, 22);
          const cos = Math.cos(v.angle);
          const sin = Math.sin(v.angle);
          const anchor = cos > 0.25 ? "start" : cos < -0.25 ? "end" : "middle";
          const lx = v.x + 14 * cos;
          const ly = v.y + 14 * sin + (sin > 0.25 ? 10 : sin < -0.25 ? -(lines.length - 1) * 13 - 2 : -((lines.length - 1) * 13) / 2 + 4);
          return (
            <g
              key={v.name}
              className="cursor-pointer outline-none"
              role="button"
              tabIndex={0}
              aria-label={`Interest ${v.name}`}
              onClick={() => onSelect(isSel ? null : { kind: "theme", index: i })}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  onSelect({ kind: "theme", index: i });
                }
              }}
            >
              <title>{v.name}</title>
              <rect x={v.x - 5} y={v.y - 5} width={10} height={10} transform={`rotate(45 ${v.x} ${v.y})`} className={cn(isSel ? "fill-ink stroke-ink" : "fill-surface stroke-ink")} strokeWidth={1.5} />
              <text x={lx} y={ly} textAnchor={anchor} fontSize={12} className={cn("stroke-surface [paint-order:stroke] [stroke-linejoin:round]", isSel ? "fill-ink font-semibold" : "fill-ink-2")} strokeWidth={3}>
                {lines.map((line, j) => (
                  <tspan key={j} x={lx} dy={j === 0 ? 0 : 13}>
                    {line}
                  </tspan>
                ))}
              </text>
            </g>
          );
        })}
      </svg>
      <div className="flex flex-wrap gap-x-4 gap-y-1 px-4 py-2 border-t border-rule text-label text-muted-foreground">
        {fatesPresent.map((f) => (
          <span key={f}>
            <Dot className={STYLE[f].className} /> {STYLE[f].label} ({drawn[f]})
          </span>
        ))}
        <span>{themeIndex != null ? `Fainter: a lower fit to ${data.themes[themeIndex]?.name}` : "Fainter: a lower fit to the closest interest"} · Dashed: title-only</span>
      </div>
      <div className="px-4 pb-2 text-label text-muted-foreground">
        Mapped with {data.model ?? "the ranking model"}
        {data.embedded_at ? ` on ${formatStamp(data.embedded_at)}` : ""}
        {data.refit_at ? `; fits updated for the current interests on ${formatStamp(data.refit_at)}` : ""}.
      </div>
    </div>
  );
}

// ---- the side panel ------------------------------------------------------------

function SidePanel({ data, layout, selected, onSelect, single, start, end, ranked }: { data: Data; layout: Layout<Paper>; selected: Sel; onSelect: (s: Sel) => void; single: boolean; start: string; end: string; ranked: boolean }) {
  const simMax = Math.max(0.0001, ...data.papers.flatMap((p) => p.fits));
  const simMin = Math.min(1, ...data.papers.flatMap((p) => p.fits));
  const bar = (s: number) => (simMax > simMin ? Math.max(0.03, (s - simMin) / (simMax - simMin)) : 1);
  // "Show N more" on an interest's list: remembered for that interest only
  const [allRowsFor, setAllRowsFor] = useState<number | null>(null);

  // a selected paper that is not among the papers drawn (another range, or filtered out) falls back to the overview
  const p = selected?.kind === "paper" ? data.papers.find((x) => x.key === selected.key) : undefined;
  if (p) {
    const style = STYLE[p.fate] ?? STYLE.drop;
    const href = p.doi ? `https://doi.org/${p.doi}` : p.link;
    return (
      <aside className="rounded-lg border border-border bg-surface p-4 space-y-3">
        <div className="space-y-1">
          <h2 className="text-row-title font-semibold text-ink leading-snug">
            {href ? (
              <a href={href} target="_blank" rel="noreferrer" className="text-ink no-underline hover:text-link hover:underline">
                <PaperTitle title={p.title} />
              </a>
            ) : (
              p.title
            )}
          </h2>
          <p className="text-label text-muted-foreground flex flex-wrap items-center gap-x-2 gap-y-1">
            {p.fate === "keep" || p.fate === "maybe" ? <Badge kind={p.fate} /> : <span>{style.label}</span>}
            {p.score != null ? <span className="font-mono text-mono-small tabular">{p.score}/10</span> : null}
            {p.spot_check ? <span title={SPOT_CHECK.meaning}>{SPOT_CHECK.label}</span> : null}
            {p.title_only ? <Badge kind="title-only" /> : null}
            <span>{p.feed_name ?? p.journal ?? ""}</span>
          </p>
          {!single ? (
            <p className="text-label text-muted-foreground">
              <Link to={`/digests/${p.day}`} className="text-link no-underline hover:underline">
                {formatDayLong(p.day)}
              </Link>
            </p>
          ) : null}
          <VoteButtons className="-ml-1.5" paper={{ title: p.title, doi: p.doi, journal: p.journal, link: p.link, day: p.day }} />
        </div>
        <section>
          <h3 className="text-label font-medium text-muted-foreground mb-1">Fit per interest</h3>
          <ul className="space-y-1">
            {data.themes.map((t, i) => {
              const s = p.fits[i] ?? 0;
              const best = t.name === p.best_theme;
              return (
                <li key={t.name} className="grid grid-cols-[minmax(0,1fr)_3.5rem] items-center gap-2">
                  <div className="min-w-0">
                    <button type="button" className={cn("text-body text-left truncate block max-w-full hover:text-link hover:underline", best ? "text-ink font-medium" : "text-ink-2")} onClick={() => onSelect({ kind: "theme", index: i })} title={t.name}>
                      {t.name}
                    </button>
                    <div className="h-1 rounded bg-neutral-soft overflow-hidden" aria-hidden>
                      <span className={cn("block h-full", best ? "bg-link" : "bg-faint")} style={{ width: `${Math.round(100 * bar(s))}%` }} />
                    </div>
                  </div>
                  <span className="font-mono text-mono-small tabular text-muted-foreground text-right">{s.toFixed(3)}</span>
                </li>
              );
            })}
          </ul>
        </section>
        {p.relevance ? (
          <section>
            <h3 className="text-label font-medium text-muted-foreground mb-1">The language model's reason</h3>
            <p className="text-body text-ink-2">{p.relevance}</p>
          </section>
        ) : null}
        {/* a ranked digest's only tag is the closest interest: plain text, not a tag */}
        {p.tags.length && ranked ? <p className="text-label text-muted-foreground break-words">{p.tags.join(", ")}</p> : null}
        {p.tags.length && !ranked ? (
          <p className="flex flex-wrap gap-x-3 gap-y-0.5 break-words">
            {p.tags.map((t) => (
              <Link key={t} to={`/digests/${p.day}?tag=${encodeURIComponent(t)}`} className="font-mono text-mono-small text-muted-foreground no-underline hover:text-link hover:underline">
                #{t}
              </Link>
            ))}
          </p>
        ) : null}
        <p className="text-label text-muted-foreground">
          <Link to={`/feeds/${p.day}`} className="text-link no-underline hover:underline">
            Everything fetched for this day
          </Link>
        </p>
      </aside>
    );
  }
  if (selected?.kind === "theme" && data.themes[selected.index]) {
    const t = data.themes[selected.index];
    const onMap = new Set(layout.nodes.map((n) => n.paper.key));
    const rows = data.papers.filter((p) => p.fits.length > selected.index && onMap.has(p.key)).sort((a, b) => b.fits[selected.index] - a.fits[selected.index]);
    const closest = rows.filter((p) => p.best_theme === t.name).length;
    const allRows = allRowsFor === selected.index;
    const setAllRows = (on: boolean) => setAllRowsFor(on ? selected.index : null);
    return (
      <aside className="rounded-lg border border-border bg-surface p-4 space-y-3">
        <div>
          <h2 className="text-row-title font-semibold text-ink">{t.name}</h2>
          <p className="text-label text-muted-foreground">
            Closest interest of {plural(closest, "paper")} on the map{priority(t.weight) ? ` · ${priority(t.weight)}` : ""}
          </p>
        </div>
        <section>
          <h3 className="text-label font-medium text-muted-foreground mb-1">Best fit first</h3>
          <ul className="divide-y divide-rule">
            {rows.slice(0, allRows ? undefined : 15).map((p) => (
              <li key={p.key} className="py-1.5 flex items-start gap-2">
                <span className="mt-1 shrink-0">
                  <Dot className={(STYLE[p.fate] ?? STYLE.drop).className} />
                </span>
                {/* selects the paper on the map: a text button, not the title style of a DOI link */}
                <button type="button" className="text-body text-link text-left hover:underline min-w-0 flex-1" onClick={() => onSelect({ kind: "paper", key: p.key })}>
                  <PaperTitle title={p.title} />
                  {!single ? <span className="block font-mono text-mono-small text-muted-foreground">{formatDayShort(p.day)}</span> : null}
                </button>
                <span className="font-mono text-mono-small tabular text-muted-foreground shrink-0">{p.fits[selected.index].toFixed(3)}</span>
              </li>
            ))}
          </ul>
          {rows.length > 15 && !allRows ? (
            <Button variant="text" className="mt-1" onClick={() => setAllRows(true)}>
              Show {rows.length - 15} more
            </Button>
          ) : null}
        </section>
      </aside>
    );
  }
  const t = data.totals;
  const total = Object.values(t).reduce((a, b) => a + (b ?? 0), 0);
  const parts = [
    outcomeCount((t.keep ?? 0) + (t.kept ?? 0), "keep"),
    ...(ranked ? [] : [outcomeCount(t.maybe ?? 0, "maybe"), outcomeCount(t.drop ?? 0, "drop")]),
    outcomeCount(t.cut ?? 0, "cut"),
    ...(t.unscored ? [outcomeCount(t.unscored, "unscored")] : []),
    ...(t.fetched ? [outcomeCount(t.fetched, "fetched")] : []),
  ];
  return (
    <aside className="rounded-lg border border-border bg-surface p-4 space-y-3">
      <p className="text-body text-muted-foreground">
        Click a paper to see how well it fits each interest, or click an interest to see the papers closest to it.
      </p>
      <p className="text-label text-muted-foreground tabular">
        {single ? `${plural(total, "paper")}: ` : `${formatDayLong(start)} to ${formatDayLong(end)}, ${plural(data.days, "day")}, ${plural(total, "paper")}: `}
        {parts.join(" · ")}. {layout.nodes.length} on the map.
      </p>
    </aside>
  );
}
