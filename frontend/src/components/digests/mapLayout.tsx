import { forceCollide, forceSimulation, forceX, forceY, type SimulationNodeDatum } from "d3-force";
import type { Fate } from "@/lib/pool";
import { OUTCOME } from "@/lib/outcomes";

/**
 * The placement shared by the digest map, Home's compact map and the
 * across-days view: the themes are the vertices of a regular
 * polygon, a paper sits at the weighted mean of the vertices with the weights
 * sharpened from its fits, so a paper that fits one interest sits by that
 * vertex, one that fits several sits between them and a flat profile sits in
 * the centre. Opacity is the best fit within the set of papers drawn.
 */
export type PlacedPaper = {
  index: number;
  title: string;
  fate: Fate;
  /** unweighted cosine per theme, in theme order */
  fits: number[];
  title_only?: boolean;
  best_theme?: string | null;
};

export type Node<P extends PlacedPaper = PlacedPaper> = SimulationNodeDatum & {
  paper: P;
  tx: number;
  ty: number;
  r: number;
  opacity: number;
};

export type Vertex = { x: number; y: number; angle: number; name: string };

export type Layout<P extends PlacedPaper = PlacedPaper> = {
  vertices: Vertex[];
  nodes: Node<P>[];
  viewBox: string;
  simRange: [number, number];
};

export const R = 260;
export const PAD = 120;
export const DEFAULT_K = 4;

/** Drawing per outcome; the words come from lib/outcomes. */
export const STYLE: Record<Fate, { className: string; r: number; label: string }> = {
  keep: { className: "fill-link stroke-link", r: 6, label: OUTCOME.keep.label },
  kept: { className: "fill-link stroke-link", r: 6, label: OUTCOME.kept.label },
  maybe: { className: "fill-surface stroke-link", r: 5.5, label: OUTCOME.maybe.label },
  drop: { className: "fill-neutral-soft stroke-faint", r: 4, label: OUTCOME.drop.label },
  unscored: { className: "fill-neutral-soft stroke-faint", r: 4, label: OUTCOME.unscored.label },
  audit: { className: "fill-neutral-soft stroke-faint", r: 4, label: OUTCOME.audit.label },
  fetched: { className: "fill-neutral-soft stroke-faint", r: 4, label: OUTCOME.fetched.label },
  cut: { className: "fill-faint stroke-faint", r: 2.5, label: OUTCOME.cut.label },
};

/** Drawing order: faint fates behind, kept on top. */
export const ORDER: Record<Fate, number> = { cut: 0, fetched: 1, audit: 1, unscored: 1, drop: 1, maybe: 2, kept: 3, keep: 3 };

export function vertices(themes: { name: string }[]): Vertex[] {
  const n = themes.length;
  return themes.map((t, i) => {
    const angle = -Math.PI / 2 + (2 * Math.PI * i) / Math.max(n, 1);
    return { x: n > 1 ? R * Math.cos(angle) : 0, y: n > 1 ? R * Math.sin(angle) : 0, angle, name: t.name };
  });
}

export function runLayout<P extends PlacedPaper>(themes: { name: string }[], input: P[], k: number, opts: { rScale?: number; collide?: boolean } = {}): Layout<P> {
  const n = themes.length;
  const verts = vertices(themes);
  const papers = input.filter((p) => p.fits.length === n && n > 0);
  // the typical spread between a paper's best and weakest fit: the unit the sharpening works in,
  // so the picture calibrates itself to the model instead of to a fixed cosine
  const spreads = papers.map((p) => Math.max(...p.fits) - Math.min(...p.fits)).sort((a, b) => a - b);
  const spread = spreads.length ? spreads[Math.floor(spreads.length / 2)] || 1e-6 : 1;
  const bests = papers.map((p) => Math.max(...p.fits));
  const simRange: [number, number] = [Math.min(...bests, 1), Math.max(...bests, 0)];
  const rScale = opts.rScale ?? 1;
  const nodes: Node<P>[] = papers.map((p) => {
    const mx = Math.max(...p.fits);
    const w = p.fits.map((s) => Math.exp((Math.max(0.5, k) * (s - mx)) / spread));
    const sum = w.reduce((a, b) => a + b, 0) || 1;
    const tx = w.reduce((a, wi, i) => a + (wi * verts[i].x) / sum, 0);
    const ty = w.reduce((a, wi, i) => a + (wi * verts[i].y) / sum, 0);
    const t = simRange[1] > simRange[0] ? (mx - simRange[0]) / (simRange[1] - simRange[0]) : 1;
    return { paper: p, tx, ty, x: tx, y: ty, r: (STYLE[p.fate]?.r ?? 4) * rScale, opacity: 0.4 + 0.6 * t };
  });
  // a short collision pass so papers stacked on a vertex stay separate; no randomness, so the same every time
  if (opts.collide ?? true) {
    forceSimulation(nodes)
      .force("x", forceX<Node<P>>((d) => d.tx).strength(0.6))
      .force("y", forceY<Node<P>>((d) => d.ty).strength(0.6))
      .force("collide", forceCollide<Node<P>>((d) => d.r + 1.2).iterations(2))
      .stop()
      .tick(150);
  }
  const size = 2 * (R + PAD);
  return { vertices: verts, nodes, viewBox: `${-(R + PAD)} ${-(R + PAD)} ${size} ${size}`, simRange };
}

export function wrapLabel(name: string, width: number, maxLines = 3): string[] {
  const words = name.split(/\s+/);
  const lines: string[] = [];
  let cur = "";
  for (const w of words) {
    if (cur && (cur + " " + w).length > width) {
      lines.push(cur);
      cur = w;
    } else cur = cur ? `${cur} ${w}` : w;
  }
  if (cur) lines.push(cur);
  return lines.slice(0, maxLines);
}

/** Where a vertex label goes: outside the polygon, anchored away from the centre. */
export function labelAt(v: Vertex, lines: number, lineHeight: number, gap = 14): { x: number; y: number; anchor: "start" | "end" | "middle" } {
  const cos = Math.cos(v.angle);
  const sin = Math.sin(v.angle);
  const anchor = cos > 0.25 ? "start" : cos < -0.25 ? "end" : "middle";
  const x = v.x + gap * cos;
  const y = v.y + gap * sin + (sin > 0.25 ? lineHeight * 0.75 : sin < -0.25 ? -(lines - 1) * lineHeight - 2 : -((lines - 1) * lineHeight) / 2 + lineHeight * 0.3);
  return { x, y, anchor };
}

/** The polygon outline (a line for two interests, nothing for one). */
export function Outline({ verts, strokeWidth = 1 }: { verts: Vertex[]; strokeWidth?: number }) {
  if (verts.length > 2) return <polygon points={verts.map((v) => `${v.x},${v.y}`).join(" ")} className="fill-none stroke-rule" strokeWidth={strokeWidth} strokeDasharray="4 4" />;
  if (verts.length === 2) return <line x1={verts[0].x} y1={verts[0].y} x2={verts[1].x} y2={verts[1].y} className="stroke-rule" strokeWidth={strokeWidth} strokeDasharray="4 4" />;
  return null;
}

export function Dot({ className }: { className: string }) {
  return (
    <svg width="10" height="10" viewBox="0 0 10 10" className="inline-block align-[-1px] mr-1">
      <circle cx="5" cy="5" r="4" strokeWidth="1" className={className} />
    </svg>
  );
}
