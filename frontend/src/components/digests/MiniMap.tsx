import { useMemo } from "react";
import { DEFAULT_K, Outline, type PlacedPaper, R, STYLE, labelAt, runLayout, wrapLabel } from "@/components/digests/mapLayout";
import { cn } from "@/lib/utils";

/**
 * The compact map: the polygon of the interests with the
 * papers given, no controls, no selection. Home draws the day's kept papers
 * and maybes with it and makes the whole thing a link to the day's map. The
 * labels and marks are drawn large in map units so they read at a third of
 * the full map's size.
 */
export function MiniMap({ themes, papers, className, label }: { themes: { name: string }[]; papers: PlacedPaper[]; className?: string; label: string }) {
  const layout = useMemo(() => runLayout(themes, papers, DEFAULT_K, { rScale: 1.9 }), [themes, papers]);
  const order = { cut: 0, fetched: 1, audit: 1, unscored: 1, drop: 1, maybe: 2, kept: 3, keep: 3 } as Record<string, number>;
  const nodes = [...layout.nodes].sort((a, b) => (order[a.paper.fate] ?? 1) - (order[b.paper.fate] ?? 1));
  // the labels are large in map units, so the margin around the polygon is wider than the full map's
  const pad = R + 200;
  return (
    <svg viewBox={`${-pad} ${-pad} ${2 * pad} ${2 * pad}`} className={cn("w-full h-auto block", className)} role="img" aria-label={label}>
      <Outline verts={layout.vertices} strokeWidth={2} />
      {nodes.map((n) => {
        const style = STYLE[n.paper.fate] ?? STYLE.drop;
        return <circle key={n.paper.index} cx={n.x} cy={n.y} r={n.r} className={style.className} strokeWidth={2} strokeDasharray={n.paper.title_only ? "4 3" : undefined} opacity={n.opacity} />;
      })}
      {layout.vertices.map((v) => {
        const lines = wrapLabel(v.name, 14, 3);
        const at = labelAt(v, lines.length, 27, 18);
        return (
          <g key={v.name}>
            <rect x={v.x - 8} y={v.y - 8} width={16} height={16} transform={`rotate(45 ${v.x} ${v.y})`} className="fill-surface stroke-ink" strokeWidth={2.5} />
            <text x={at.x} y={at.y} textAnchor={at.anchor} fontSize={24} className="fill-ink-2 stroke-surface [paint-order:stroke] [stroke-linejoin:round]" strokeWidth={5}>
              {lines.map((line, j) => (
                <tspan key={j} x={at.x} dy={j === 0 ? 0 : 27}>
                  {line}
                </tspan>
              ))}
            </text>
          </g>
        );
      })}
    </svg>
  );
}
