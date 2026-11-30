import { forceCollide, forceLink, forceManyBody, forceSimulation, forceX, forceY, type SimulationLinkDatum, type SimulationNodeDatum } from "d3-force";
import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Button } from "@/components/Button";
import { Working } from "@/components/Working";
import { EmptyState } from "@/components/EmptyState";
import { NumberInput } from "@/components/Form";
import { ViewControls, ViewField, ViewSearch, ViewSwitch } from "@/components/ViewControls";
import { type GraphNode, type GraphNote, type GraphResponse, useTagGraph } from "@/lib/tags";
import { formatDayShort, plural } from "@/lib/format";
import { PaperTitle } from "@/components/PaperTitle";
import { cn } from "@/lib/utils";
import { PapersFrame } from "@/pages/Papers";

/**
 * The Graph view of the Papers page (layout the user can tune): the tags the note writer uses, drawn as a
 * co-occurrence graph. A circle is a tag (size = notes), a line joins two tags
 * that sit on the same notes (width = how many). A link pulls by its overlap,
 * the share of the two tags' notes they have in common; a link below the
 * chosen overlap is drawn faint and pulls nothing. Groups come from a label
 * propagation over the strong links, run in the browser; the eight largest
 * are coloured. Click a tag for what it shares notes with and its notes,
 * click a line for the notes that carry both tags, click a group for its
 * tags. Labels from a chosen note count. The layout is d3-force, run to rest
 * before drawing, so it is the same every time for the same data and
 * settings; the settings live in the address.
 */
type SimNode = SimulationNodeDatum & GraphNode & { group: number };
type SimLink = SimulationLinkDatum<SimNode> & { shared: number; overlap: number; weak: boolean };
type Group = { id: number; tags: string[]; notes: number; colour: number | null };
type Selected = { kind: "tag"; tag: string } | { kind: "pair"; a: string; b: string } | { kind: "group"; group: number } | null;

type Knobs = { notes: number; shared: number; weak: number; spread: number; pull: number; labels: number; groups: boolean };
const DEFAULTS: Knobs = { notes: 3, shared: 2, weak: 0.1, spread: 5, pull: 5, labels: 6, groups: true };
const COLOURS = 8; // --group-1 … --group-8 in index.css, validated for both themes

/** The settings come from the address, so a drawing can be shared or bookmarked; only values off the defaults are written. */
function readKnobs(p: URLSearchParams): Knobs {
  const num = (k: keyof Knobs, lo: number, hi: number) => {
    const raw = p.get(k);
    const v = Number(raw);
    return raw != null && raw !== "" && Number.isFinite(v) ? Math.min(hi, Math.max(lo, v)) : (DEFAULTS[k] as number);
  };
  return {
    notes: num("notes", 1, 999),
    shared: num("shared", 1, 999),
    weak: num("weak", 0, 1),
    spread: num("spread", 1, 10),
    pull: num("pull", 1, 10),
    labels: num("labels", 1, 999),
    groups: p.get("groups") !== "off",
  };
}

export default function PapersGraphPage() {
  const [params, setParams] = useSearchParams();
  const knobs = useMemo(() => readKnobs(params), [params]);
  const [q, setQ] = useState("");
  const [layoutOpen, setLayoutOpen] = useState(false); // the six layout numbers, closed at first (review P38)
  const [selected, setSelected] = useState<Selected>(() => (params.get("tag") ? { kind: "tag", tag: params.get("tag")! } : null));
  const graph = useTagGraph(knobs.notes, knobs.shared);
  const d = graph.data;

  const set = (patch: Partial<Knobs>) => {
    const out = new URLSearchParams(params);
    for (const [k, v] of Object.entries(patch) as [keyof Knobs, Knobs[keyof Knobs]][]) {
      if (v === DEFAULTS[k]) out.delete(k);
      else out.set(k, k === "groups" ? "off" : String(v));
    }
    setParams(out, { replace: true });
  };

  // the selection is shareable: /papers/graph?tag=social-immunity
  useEffect(() => {
    const tag = selected?.kind === "tag" ? selected.tag : null;
    if ((params.get("tag") ?? null) === tag) return;
    const out = new URLSearchParams(params);
    if (tag) out.set("tag", tag);
    else out.delete("tag");
    setParams(out, { replace: true });
  }, [selected, params, setParams]);

  const layout = useMemo(() => (d ? runLayout(d, knobs) : null), [d, knobs]);
  const nodeByTag = useMemo(() => new Map((layout?.nodes ?? []).map((n) => [n.tag, n])), [layout]);
  const neighbours = useMemo(() => {
    const out = new Map<string, { tag: string; shared: number; overlap: number }[]>();
    for (const l of layout?.links ?? []) {
      const a = (l.source as SimNode).tag;
      const b = (l.target as SimNode).tag;
      (out.get(a) ?? out.set(a, []).get(a)!).push({ tag: b, shared: l.shared, overlap: l.overlap });
      (out.get(b) ?? out.set(b, []).get(b)!).push({ tag: a, shared: l.shared, overlap: l.overlap });
    }
    for (const list of out.values()) list.sort((x, y) => y.shared - x.shared || y.overlap - x.overlap || x.tag.localeCompare(y.tag));
    return out;
  }, [layout]);

  // a selection that the current settings no longer draw is dropped
  useEffect(() => {
    if (!layout || !selected) return;
    const has = (t: string) => nodeByTag.has(t);
    if ((selected.kind === "tag" && !has(selected.tag)) || (selected.kind === "pair" && !(has(selected.a) && has(selected.b))) || (selected.kind === "group" && !layout.groups[selected.group])) setSelected(null);
  }, [layout, nodeByTag, selected]);

  const matches = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return needle ? new Set((d?.nodes ?? []).filter((n) => n.tag.includes(needle)).map((n) => n.tag)) : null;
  }, [d, q]);

  const status =
    d && layout ? (
      // follows the two numbers that decide it: Minimum notes and Minimum shared notes
      <>
        {plural(d.totals.topics, "tag")}: {d.totals.drawn} drawn in {plural(layout.groups.filter((g) => g.tags.length > 1).length, "group")}. Not drawn: {d.totals.below} used on fewer
        than {plural(d.min_notes, "note")}, and {d.totals.unlinked} that share fewer than {plural(d.min_shared, "note")} with any other tag.
      </>
    ) : undefined;

  return (
    <PapersFrame
      view="graph"
      subtitle={status}
      bar={
        <ViewControls
          fields={{ label: "Layout", open: layoutOpen, onToggle: () => setLayoutOpen((o) => !o) }}
          toggle={<ViewSwitch label="Colour groups" on={knobs.groups} onChange={(on) => set({ groups: on })} />}
          search={
            <ViewSearch
              value={q}
              onChange={setQ}
              mono
              placeholder="Tag"
              title="Find a tag in the graph"
              onEnter={() => {
                if (!matches?.size) return;
                const first = (d?.nodes ?? []).find((n) => matches.has(n.tag));
                if (first) setSelected({ kind: "tag", tag: first.tag });
              }}
            />
          }
          onReset={() => {
            setQ("");
            setSelected(null);
            setParams({}, { replace: true });
          }}
        >
          <ViewField label="Minimum notes">
            <NumberInput value={knobs.notes} onChange={(v) => set({ notes: v })} min={1} max={999} className="max-w-none" title="A tag is drawn when it is on at least this many notes" />
          </ViewField>
          <ViewField label="Minimum shared notes">
            <NumberInput value={knobs.shared} onChange={(v) => set({ shared: v })} min={1} max={999} className="max-w-none" title="Two tags are linked when they share at least this many notes" />
          </ViewField>
          <ViewField label="Minimum overlap">
            <NumberInput value={knobs.weak} onChange={(v) => set({ weak: v })} min={0} max={1} step={0.05} className="max-w-none" title="A link with less overlap than this is drawn faint and does not pull" />
          </ViewField>
          <ViewField label="Label threshold">
            <NumberInput value={knobs.labels} onChange={(v) => set({ labels: v })} min={1} max={999} className="max-w-none" title="A tag is labelled when it is on at least this many notes; 1 labels every tag" />
          </ViewField>
          <ViewField label="Spread">
            <NumberInput value={knobs.spread} onChange={(v) => set({ spread: v })} min={1} max={10} className="max-w-none" title="How strongly the tags push apart" />
          </ViewField>
          <ViewField label="Pull between tags">
            <NumberInput value={knobs.pull} onChange={(v) => set({ pull: v })} min={1} max={10} className="max-w-none" title="How strongly linked tags pull together" />
          </ViewField>
        </ViewControls>
      }
    >
      {graph.isPending ? (
        <Working>Loading</Working>
      ) : graph.isError ? (
        <EmptyState title="Could not load the graph">{(graph.error as Error).message}</EmptyState>
      ) : d && layout && layout.nodes.length === 0 ? (
        <EmptyState title="Nothing to draw at these settings">
          {d.totals.topics === 0
            ? "No notes share tags yet."
            : `No two tags used on ${d.min_notes} or more notes share ${d.min_shared} or more notes. Lower one of the two numbers.`}
        </EmptyState>
      ) : d && layout ? (
        <div className="grid gap-x-column-gap gap-y-4 lg:grid-cols-[minmax(0,1fr)_var(--spacing-side)] items-start">
          <GraphCanvas layout={layout} selected={selected} matches={matches} neighbours={neighbours} colour={knobs.groups} onSelect={setSelected} />
          <SidePanel data={d} layout={layout} selected={selected} neighbours={neighbours} nodeByTag={nodeByTag} colour={knobs.groups} onSelect={setSelected} />
        </div>
      ) : null}
    </PapersFrame>
  );
}

// ---- layout -------------------------------------------------------------------

const W = 900;
const H = 620;
const radius = (n: GraphNode) => 4 + 2.2 * Math.sqrt(n.notes);
/** Overlap of two tags: the share of the notes carrying either that carry both (Jaccard). */
const overlapOf = (a: GraphNode, b: GraphNode, shared: number) => shared / Math.max(1, a.notes + b.notes - shared);

type Layout = { nodes: SimNode[]; links: SimLink[]; groups: Group[]; viewBox: string; labelAll: boolean; labelFrom: number };

/** d3-force run to rest (400 ticks) before drawing: no animation, the same picture for the same data and settings. */
function runLayout(d: GraphResponse, k: Knobs): Layout {
  const nodes: SimNode[] = d.nodes.map((n) => ({ ...n, group: 0 }));
  const byTag = new Map(nodes.map((n) => [n.tag, n]));
  const links: SimLink[] = d.links.map((l) => {
    const a = byTag.get(l.a)!;
    const b = byTag.get(l.b)!;
    const overlap = overlapOf(a, b, l.shared);
    return { source: a, target: b, shared: l.shared, overlap, weak: overlap < k.weak };
  });
  const strong = links.filter((l) => !l.weak);
  const groups = communities(nodes, strong);
  const labelAll = k.labels <= 1 || nodes.length <= 40;
  const labelled = (n: SimNode) => labelAll || n.notes >= k.labels;
  const pull = k.pull / DEFAULTS.pull;
  const spread = k.spread / DEFAULTS.spread;
  const tight = (l: SimLink) => Math.min(1, l.overlap / 0.5); // 0 … 1, saturating at an overlap of a half
  forceSimulation(nodes)
    .force(
      "link",
      forceLink<SimNode, SimLink>(strong)
        .id((n) => n.tag)
        .distance((l) => 40 + 50 * (1 - tight(l)))
        .strength((l) => Math.min(1, pull * (0.15 + 0.85 * tight(l)))),
    )
    .force("charge", forceManyBody().strength(-230 * spread))
    .force("collide", forceCollide<SimNode>((n) => radius(n) + (labelled(n) ? 16 : 6)))
    .force("x", forceX(W / 2).strength(0.06))
    .force("y", forceY(H / 2).strength(0.08))
    .force("cohesion", cohesion(nodes, 0.08 * pull))
    .stop()
    .tick(400);
  // fit the drawing: the view box takes in every circle and every label, on whichever side
  // it is drawn (labelSide); a small graph keeps a minimum box, so it is not magnified
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const n of nodes) {
    const x = n.x ?? 0, y = n.y ?? 0, r = radius(n);
    let left = x - r, right = x + r, bottom = y + r;
    if (labelled(n)) {
      const w = n.tag.length * 6.3 + r + 3;
      const side = labelSide(n, nodes);
      if (side === "right") right = x + w;
      else if (side === "left") left = x - w;
      else {
        left = Math.min(left, x - w / 2);
        right = Math.max(right, x + w / 2);
        bottom = y + r + 14;
      }
    }
    x0 = Math.min(x0, left);
    x1 = Math.max(x1, right);
    y0 = Math.min(y0, y - r);
    y1 = Math.max(y1, bottom);
  }
  const pad = 16;
  const MIN_W = 760, MIN_H = 460; // about the drawing's natural size: fewer tags draw smaller, not larger
  const w = Math.max(x1 - x0 + 2 * pad, MIN_W);
  const h = Math.max(y1 - y0 + 2 * pad, MIN_H);
  const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
  return { nodes, links, groups, viewBox: `${cx - w / 2} ${cy - h / 2} ${w} ${h}`, labelAll, labelFrom: k.labels };
}

/** Each tag drifts towards the centre of its group, so the groups sit apart on the page. */
function cohesion(nodes: SimNode[], strength: number) {
  return (alpha: number) => {
    const centres = new Map<number, { x: number; y: number; n: number }>();
    for (const n of nodes) {
      const c = centres.get(n.group) ?? { x: 0, y: 0, n: 0 };
      c.x += n.x ?? 0;
      c.y += n.y ?? 0;
      c.n += 1;
      centres.set(n.group, c);
    }
    for (const n of nodes) {
      const c = centres.get(n.group)!;
      if (c.n < 2) continue;
      n.vx = (n.vx ?? 0) + (c.x / c.n - (n.x ?? 0)) * strength * alpha;
      n.vy = (n.vy ?? 0) + (c.y / c.n - (n.y ?? 0)) * strength * alpha;
    }
  };
}

/**
 * Groups by label propagation over the strong links, weighted by overlap: every
 * tag starts as its own label and takes the label its neighbours carry most,
 * until nothing moves (or 30 rounds). Tags are visited most-linked first and
 * ties go to the oldest label, so the result is the same every time. Groups
 * are numbered largest first; the eight largest with more than one tag get a
 * colour. Writes `group` on every node.
 */
function communities(nodes: SimNode[], strong: SimLink[]): Group[] {
  const adj = new Map<string, { tag: string; w: number }[]>();
  for (const l of strong) {
    const a = (l.source as SimNode).tag;
    const b = (l.target as SimNode).tag;
    (adj.get(a) ?? adj.set(a, []).get(a)!).push({ tag: b, w: l.overlap });
    (adj.get(b) ?? adj.set(b, []).get(b)!).push({ tag: a, w: l.overlap });
  }
  const order = [...nodes].sort((x, y) => (adj.get(y.tag)?.length ?? 0) - (adj.get(x.tag)?.length ?? 0) || x.tag.localeCompare(y.tag));
  const label = new Map(order.map((n, i) => [n.tag, i]));
  for (let round = 0; round < 30; round++) {
    let moved = 0;
    for (const n of order) {
      const near = adj.get(n.tag);
      if (!near?.length) continue;
      const weight = new Map<number, number>();
      for (const x of near) {
        const l = label.get(x.tag)!;
        weight.set(l, (weight.get(l) ?? 0) + x.w);
      }
      const top = Math.max(...weight.values());
      const own = label.get(n.tag)!;
      if ((weight.get(own) ?? 0) >= top - 1e-9) continue; // its own label is among the strongest: stay
      const best = Math.min(...[...weight.entries()].filter(([, w]) => w >= top - 1e-9).map(([l]) => l));
      label.set(n.tag, best);
      moved += 1;
    }
    if (!moved) break;
  }
  const members = new Map<number, SimNode[]>();
  for (const n of nodes) {
    const l = label.get(n.tag)!;
    (members.get(l) ?? members.set(l, []).get(l)!).push(n);
  }
  const groups = [...members.values()]
    .map((ns) => ({ ns: ns.sort((x, y) => y.notes - x.notes || x.tag.localeCompare(y.tag)), notes: ns.reduce((s, n) => s + n.notes, 0) }))
    .sort((x, y) => y.ns.length - x.ns.length || y.notes - x.notes || x.ns[0].tag.localeCompare(y.ns[0].tag))
    .map((g, i): Group => ({ id: i, tags: g.ns.map((n) => n.tag), notes: g.notes, colour: i < COLOURS && g.ns.length > 1 ? i : null }));
  for (const g of groups) for (const t of g.tags) byTag(nodes, t).group = g.id;
  return groups;
}

function byTag(nodes: SimNode[], tag: string): SimNode {
  return nodes.find((n) => n.tag === tag)!;
}

const groupColour = (slot: number) => `var(--group-${slot + 1})`;

// ---- the drawing --------------------------------------------------------------

function GraphCanvas({
  layout,
  selected,
  matches,
  neighbours,
  colour,
  onSelect,
}: {
  layout: Layout;
  selected: Selected;
  matches: Set<string> | null;
  neighbours: Map<string, { tag: string; shared: number }[]>;
  colour: boolean;
  onSelect: (s: Selected) => void;
}) {
  const lit = new Set<string>();
  if (selected?.kind === "tag") {
    lit.add(selected.tag);
    for (const n of neighbours.get(selected.tag) ?? []) lit.add(n.tag);
  } else if (selected?.kind === "pair") {
    lit.add(selected.a);
    lit.add(selected.b);
  } else if (selected?.kind === "group") {
    for (const t of layout.groups[selected.group]?.tags ?? []) lit.add(t);
  }
  const linkOn = (l: SimLink) => {
    const a = (l.source as SimNode).tag;
    const b = (l.target as SimNode).tag;
    if (selected?.kind === "tag") return a === selected.tag || b === selected.tag;
    if (selected?.kind === "pair") return (a === selected.a && b === selected.b) || (a === selected.b && b === selected.a);
    if (selected?.kind === "group") return lit.has(a) && lit.has(b);
    return false;
  };
  const sortedLinks = [...layout.links].sort((x, y) => Number(!x.weak) - Number(!y.weak) || Number(linkOn(x)) - Number(linkOn(y)));
  const labelled = (n: SimNode) => layout.labelAll || n.notes >= layout.labelFrom || lit.has(n.tag) || (matches?.has(n.tag) ?? false);
  const slotOf = (n: SimNode) => (colour ? layout.groups[n.group]?.colour : null) ?? null;
  const coloured = layout.groups.filter((g) => g.colour != null).length;

  return (
    <div className="rounded-lg border border-border bg-surface">
      <svg viewBox={layout.viewBox} className="w-full h-auto block" role="img" aria-label="Tags that share notes, drawn as a graph">
        <rect x="-10000" y="-10000" width="20000" height="20000" fill="transparent" onClick={() => onSelect(null)} />
        {sortedLinks.map((l) => {
          const s = l.source as SimNode;
          const t = l.target as SimNode;
          const on = linkOn(l);
          const key = `${s.tag}|${t.tag}`;
          const base = l.weak ? 0.22 : 0.6;
          return (
            <g key={key} className="cursor-pointer" onClick={() => onSelect({ kind: "pair", a: s.tag, b: t.tag })}>
              <title>
                {s.tag} and {t.tag}: {l.shared} shared {l.shared === 1 ? "note" : "notes"}, overlap {l.overlap.toFixed(2)}
              </title>
              <line x1={s.x} y1={s.y} x2={t.x} y2={t.y} stroke="transparent" strokeWidth={10} />
              <line
                x1={s.x}
                y1={s.y}
                x2={t.x}
                y2={t.y}
                className={on ? "stroke-link" : "stroke-control"}
                strokeOpacity={on ? 0.95 : selected ? base * 0.4 : base}
                strokeWidth={l.weak && !on ? 0.8 : 0.8 + 0.7 * Math.min(l.shared, 6)}
              />
            </g>
          );
        })}
        {layout.nodes.map((n) => {
          const isSel = selected?.kind === "tag" && selected.tag === n.tag;
          const on = lit.has(n.tag);
          const hit = matches?.has(n.tag) ?? false;
          const slot = slotOf(n);
          return (
            <g
              key={n.tag}
              className="cursor-pointer outline-none"
              role="button"
              tabIndex={0}
              aria-label={`${n.tag}, ${n.notes} notes`}
              opacity={selected && !on ? 0.35 : 1}
              onClick={() => onSelect(isSel ? null : { kind: "tag", tag: n.tag })}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  onSelect({ kind: "tag", tag: n.tag });
                }
              }}
            >
              <title>
                {n.tag}: {n.notes} {n.notes === 1 ? "note" : "notes"}
              </title>
              <circle cx={n.x} cy={n.y} r={radius(n) + 5} fill="transparent" />
              {hit ? <circle cx={n.x} cy={n.y} r={radius(n) + 4} className="fill-none stroke-link" strokeWidth={1.5} strokeDasharray="3 2" /> : null}
              {isSel ? <circle cx={n.x} cy={n.y} r={radius(n) + 3.5} className="fill-none stroke-ink" strokeWidth={2} /> : null}
              {slot != null ? (
                <circle cx={n.x} cy={n.y} r={radius(n)} style={{ fill: groupColour(slot) }} className="stroke-surface" strokeWidth={1.5} />
              ) : (
                <circle cx={n.x} cy={n.y} r={radius(n)} className={cn(!colour && (isSel || on) ? "fill-cal-3 stroke-link" : "fill-neutral-soft stroke-faint")} strokeWidth={1.2} />
              )}
            </g>
          );
        })}
        {/* labels last, so no circle covers one; lit labels on top of the rest */}
        {layout.nodes
          .filter(labelled)
          .sort((x, y) => Number(lit.has(x.tag)) - Number(lit.has(y.tag)))
          .map((n) => {
            const isSel = selected?.kind === "tag" && selected.tag === n.tag;
            const on = lit.has(n.tag) || (matches?.has(n.tag) ?? false);
            const side = labelSide(n, layout.nodes);
            return (
              <text
                key={n.tag}
                x={(n.x ?? 0) + (side === "left" ? -1 : side === "right" ? 1 : 0) * (radius(n) + 3)}
                y={(n.y ?? 0) + (side === "below" ? radius(n) + 12 : 4)}
                textAnchor={side === "left" ? "end" : side === "right" ? "start" : "middle"}
                fontSize={11}
                opacity={selected && !on ? 0.45 : 1}
                className={cn("pointer-events-none stroke-surface [paint-order:stroke] [stroke-linejoin:round]", on ? "fill-ink" : "fill-muted-foreground", isSel && "font-semibold")}
                strokeWidth={2.5}
              >
                {n.tag}
              </text>
            );
          })}
      </svg>
      <div className="flex flex-wrap gap-x-4 gap-y-1 px-4 py-2 border-t border-rule text-label text-muted-foreground">
        {colour && coloured ? (
          <span>
            <GroupDot slot={0} /> Colour: group (the {coloured} largest) · <Dot className="fill-neutral-soft stroke-faint" /> Smaller groups
          </span>
        ) : (
          <span>
            <Dot className="fill-cal-3 stroke-link" /> Shares notes with the selected tag
          </span>
        )}
        <span>
          <Ring /> Selected · Size: notes
        </span>
        <span>Line width: notes shared · Faint line: overlap below the threshold</span>
      </div>
    </div>
  );
}

/** A label goes to the right of its circle unless another circle sits in that strip; then the left strip if free, else below. */
function labelSide(n: SimNode, nodes: SimNode[]): "right" | "left" | "below" {
  const width = n.tag.length * 6.3;
  const x = n.x ?? 0;
  const y = n.y ?? 0;
  const crowded = (x0: number, x1: number) => nodes.some((o) => o !== n && Math.abs((o.y ?? 0) - y) < 11 + radius(o) && (o.x ?? 0) + radius(o) > x0 && (o.x ?? 0) - radius(o) < x1);
  if (!crowded(x + radius(n), x + radius(n) + width)) return "right";
  return crowded(x - radius(n) - width, x - radius(n)) ? "below" : "left";
}

function Dot({ className }: { className: string }) {
  return (
    <svg width="10" height="10" viewBox="0 0 10 10" className="inline-block align-[-1px] mr-1">
      <circle cx="5" cy="5" r="4" strokeWidth="1" className={className} />
    </svg>
  );
}

function GroupDot({ slot }: { slot: number | null }) {
  if (slot == null) return <Dot className="fill-neutral-soft stroke-faint" />;
  return (
    <svg width="10" height="10" viewBox="0 0 10 10" className="inline-block align-[-1px] mr-1">
      <circle cx="5" cy="5" r="4" style={{ fill: groupColour(slot) }} className="stroke-surface" strokeWidth="1" />
    </svg>
  );
}

function Ring() {
  return (
    <svg width="10" height="10" viewBox="0 0 10 10" className="inline-block align-[-1px] mr-1">
      <circle cx="5" cy="5" r="3.5" className="fill-none stroke-ink" strokeWidth="1.5" />
    </svg>
  );
}

// ---- the side panel -----------------------------------------------------------

function SidePanel({
  data,
  layout,
  selected,
  neighbours,
  nodeByTag,
  colour,
  onSelect,
}: {
  data: GraphResponse;
  layout: Layout;
  selected: Selected;
  neighbours: Map<string, { tag: string; shared: number; overlap: number }[]>;
  nodeByTag: Map<string, SimNode>;
  colour: boolean;
  onSelect: (s: Selected) => void;
}) {
  const [allGroups, setAllGroups] = useState(false);
  const dot = (g: Group | undefined) => <GroupDot slot={colour ? (g?.colour ?? null) : null} />;
  if (selected?.kind === "pair") {
    const a = nodeByTag.get(selected.a);
    const b = nodeByTag.get(selected.b);
    const both = new Set(b?.stems ?? []);
    const stems = (a?.stems ?? []).filter((s) => both.has(s));
    return (
      <aside className="rounded-lg border border-border bg-surface p-4 space-y-3">
        <div>
          <h2 className="text-row-title font-semibold text-ink font-mono text-mono-small break-words">
            #{selected.a} <span className="font-sans text-muted-foreground font-normal">and</span> #{selected.b}
          </h2>
          <p className="text-label text-muted-foreground">
            {plural(stems.length, "note")} {stems.length === 1 ? "carries" : "carry"} both ·{" "}
            <button type="button" className="text-link hover:underline" onClick={() => onSelect({ kind: "tag", tag: selected.a })}>
              only #{selected.a}
            </button>
          </p>
        </div>
        <NoteList stems={stems} notes={data.notes} />
      </aside>
    );
  }
  if (selected?.kind === "group") {
    const g = layout.groups[selected.group];
    if (!g) return null;
    return (
      <aside className="rounded-lg border border-border bg-surface p-4 space-y-3">
        <div>
          <h2 className="text-row-title font-semibold text-ink font-mono text-mono-small break-words">
            {dot(g)}#{g.tags[0]}
            {g.tags.length > 1 ? <span className="font-sans text-muted-foreground font-normal"> and {g.tags.length - 1} more</span> : null}
          </h2>
          <p className="text-label text-muted-foreground">
            {plural(g.tags.length, "tag")} · {plural(g.notes, "note")} between them
          </p>
        </div>
        <ul className="divide-y divide-rule">
          {g.tags.map((t) => (
            <li key={t} className="flex items-start justify-between gap-2 py-1">
              <button type="button" className="font-mono text-mono-small text-ink hover:text-link hover:underline text-left break-words min-w-0" onClick={() => onSelect({ kind: "tag", tag: t })}>
                #{t}
              </button>
              <span className="text-label text-muted-foreground tabular whitespace-nowrap">{plural(nodeByTag.get(t)?.notes ?? 0, "note")}</span>
            </li>
          ))}
        </ul>
      </aside>
    );
  }
  if (selected?.kind === "tag") {
    const n = nodeByTag.get(selected.tag);
    if (!n) return null;
    const near = neighbours.get(n.tag) ?? [];
    const g = layout.groups[n.group];
    return (
      <aside className="rounded-lg border border-border bg-surface p-4 space-y-3">
        <div>
          <h2 className="text-row-title font-semibold text-ink font-mono text-mono-small break-words">#{n.tag}</h2>
          <p className="text-label text-muted-foreground">
            {plural(n.notes, "note")}
            {n.last_used ? <> · Last used {/^\d{4}-\d{2}-\d{2}$/.test(n.last_used) ? formatDayShort(n.last_used, true) : n.last_used}</> : null} ·{" "}
            <Link to={`/papers?tag=${encodeURIComponent(n.tag)}`} className="text-link no-underline hover:underline">
              Show in list
            </Link>
          </p>
          {g && g.tags.length > 1 ? (
            <p className="text-label text-muted-foreground">
              {dot(g)}
              <button type="button" className="text-link hover:underline" onClick={() => onSelect({ kind: "group", group: g.id })}>
                Group of {g.tags.length} with #{g.tags[0] === n.tag ? g.tags[1] : g.tags[0]}
              </button>
            </p>
          ) : null}
        </div>
        <section>
          <h3 className="text-label font-medium text-muted-foreground mb-1">Shares notes with</h3>
          <ul className="divide-y divide-rule">
            {near.map((x) => (
              <li key={x.tag} className="flex items-start justify-between gap-2 py-1">
                <button type="button" className="font-mono text-mono-small text-ink hover:text-link hover:underline text-left break-words min-w-0" onClick={() => onSelect({ kind: "tag", tag: x.tag })}>
                  #{x.tag}
                </button>
                <button type="button" className="text-label text-muted-foreground tabular whitespace-nowrap hover:text-link hover:underline" title={`The notes carrying both tags · overlap ${x.overlap.toFixed(2)}`} onClick={() => onSelect({ kind: "pair", a: n.tag, b: x.tag })}>
                  {x.shared} shared
                </button>
              </li>
            ))}
          </ul>
        </section>
        <section>
          <h3 className="text-label font-medium text-muted-foreground mb-1">Notes</h3>
          <NoteList stems={n.stems} notes={data.notes} />
        </section>
      </aside>
    );
  }
  const groups = layout.groups.filter((g) => g.tags.length > 1);
  const shownGroups = allGroups ? groups : groups.slice(0, COLOURS);
  const hubs = [...neighbours.entries()].map(([tag, list]) => ({ tag, links: list.length, notes: nodeByTag.get(tag)?.notes ?? 0 })).sort((x, y) => y.links - x.links || y.notes - x.notes || x.tag.localeCompare(y.tag));
  return (
    <aside className="rounded-lg border border-border bg-surface p-4 space-y-3">
      <p className="text-body text-muted-foreground">Click a tag to see which tags share notes with it. Click a line to see the notes that have both tags. Click a group to see its tags.</p>
      {groups.length ? (
        <section>
          <h3 className="text-label font-medium text-muted-foreground mb-1">Groups</h3>
          <ul className="divide-y divide-rule">
            {shownGroups.map((g) => (
              <li key={g.id} className="py-1">
                <button type="button" className="w-full flex items-start justify-between gap-2 text-left" onClick={() => onSelect({ kind: "group", group: g.id })}>
                  <span className="font-mono text-mono-small text-ink hover:text-link hover:underline break-words min-w-0">
                    {dot(g)}
                    {g.tags.slice(0, 3).map((t) => `#${t}`).join(" ")}
                    {g.tags.length > 3 ? <span className="font-sans text-muted-foreground"> +{g.tags.length - 3}</span> : null}
                  </span>
                  <span className="text-label text-muted-foreground tabular whitespace-nowrap">{plural(g.notes, "note")}</span>
                </button>
              </li>
            ))}
          </ul>
          {groups.length > shownGroups.length ? (
            <Button variant="text" className="mt-1" onClick={() => setAllGroups(true)}>
              Show {groups.length - shownGroups.length} more
            </Button>
          ) : null}
        </section>
      ) : null}
      <section>
        <h3 className="text-label font-medium text-muted-foreground mb-1">Most connected</h3>
        <ul className="divide-y divide-rule">
          {hubs.slice(0, 10).map((h) => (
            <li key={h.tag} className="flex items-start justify-between gap-2 py-1">
              <button type="button" className="font-mono text-mono-small text-ink hover:text-link hover:underline text-left break-words min-w-0" onClick={() => onSelect({ kind: "tag", tag: h.tag })}>
                #{h.tag}
              </button>
              <span className="text-label text-muted-foreground tabular whitespace-nowrap">
                {plural(h.links, "link")} · {plural(h.notes, "note")}
              </span>
            </li>
          ))}
        </ul>
      </section>
    </aside>
  );
}

function NoteList({ stems, notes }: { stems: string[]; notes: Record<string, GraphNote> }) {
  const [all, setAll] = useState(false);
  const rows = stems
    .map((s) => notes[s])
    .filter((n): n is GraphNote => Boolean(n))
    .sort((x, y) => (y.year ?? 0) - (x.year ?? 0) || x.authors_short.localeCompare(y.authors_short));
  const shown = all ? rows : rows.slice(0, 8);
  return (
    <>
      <ul className="divide-y divide-rule">
        {shown.map((n) => (
          <li key={n.stem} className="py-1.5">
            <Link to={`/papers/${encodeURIComponent(n.stem)}`} className="text-body text-ink no-underline hover:text-link hover:underline">
              <PaperTitle title={n.title ?? n.stem} />
            </Link>
            <div className="text-label text-muted-foreground">
              {n.authors_short}
              {n.year ? <> · {n.year}</> : null}
              {n.publisher ? <> · {n.publisher}</> : null}
            </div>
          </li>
        ))}
      </ul>
      {rows.length > shown.length ? (
        <Button variant="text" className="mt-1" onClick={() => setAll(true)}>
          Show {rows.length - shown.length} more
        </Button>
      ) : null}
    </>
  );
}
