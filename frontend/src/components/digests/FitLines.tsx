import { useState } from "react";
import { Link } from "react-router-dom";
import { CollapsibleButton } from "@/components/Collapsible";
import type { Group, RangeDay, RangeMapResponse } from "@/lib/digests";
import { dayDiff, formatDayLong, formatDayShort, plural } from "@/lib/format";
import { cn } from "@/lib/utils";
import { OUTCOME } from "@/lib/outcomes";

/**
 * The lines under the Ranking map: per day, the median
 * of each paper's best fit for the kept, maybe, dropped and cut papers, so
 * the ranking and the model can be seen to keep agreeing over time. The
 * kept and maybe lines share the accent and differ by dash; dropped and cut
 * are deliberately faint. A table sits under the chart.
 */
const SERIES: { key: Group; label: string; className: string; fill: string; dash?: string }[] = [
  { key: "keep", label: "Kept", className: "stroke-link", fill: "fill-link" },
  { key: "maybe", label: "Maybe", className: "stroke-link", fill: "fill-surface", dash: "6 4" },
  { key: "drop", label: "Dropped", className: "stroke-faint", fill: "fill-faint" },
  { key: "cut", label: OUTCOME.cut.label, className: "stroke-faint", fill: "fill-surface", dash: "6 4" },
];

function countOf(dd: RangeDay, key: Group): number {
  const c = dd.counts;
  if (key === "keep") return (c.keep ?? 0) + (c.kept ?? 0);
  if (key === "maybe") return c.maybe ?? 0;
  if (key === "drop") return c.drop ?? 0;
  if (key === "cut") return c.cut ?? 0;
  return 0;
}

const W = 720;
const H = 240;
const L = 46;
const RM = 86;
const T = 14;
const B = 30;

export function FitLines({ d, mark }: { d: RangeMapResponse; mark?: string }) {
  const [hover, setHover] = useState<number | null>(null);
  const [table, setTable] = useState(false);
  const days = d.days.filter((x) => x.status === "ready");
  const vals = days.flatMap((x) => Object.values(x.median_best).filter((v): v is number => v != null));
  const series = SERIES.filter((s) => days.some((dd) => dd.median_best[s.key] != null));
  if (days.length < 2 || !vals.length) {
    return (
      <p className="text-label text-muted-foreground tabular">
        The lines need two mapped days: {days.length} of {plural(d.days.length, "day")} {days.length === 1 ? "is" : "are"} mapped.
      </p>
    );
  }
  const span = Math.max(1, dayDiff(d.start, d.end));
  const x = (day: string) => L + ((W - L - RM) * dayDiff(d.start, day)) / span;
  const lo = Math.min(...vals);
  const hi = Math.max(...vals);
  const pad = (hi - lo || 0.1) * 0.15;
  const y0 = lo - pad;
  const y1 = hi + pad;
  const y = (v: number) => T + ((H - T - B) * (y1 - v)) / (y1 - y0);
  const ticks = [0, 1, 2, 3, 4].map((i) => y0 + (i * (y1 - y0)) / 4);
  // direct labels at the right end, pushed apart when they would overlap
  const ends = series
    .map((s) => {
      const last = [...days].reverse().find((dd) => dd.median_best[s.key] != null)!;
      return { s, y: y(last.median_best[s.key]!) };
    })
    .sort((a, b) => a.y - b.y);
  for (let i = 1; i < ends.length; i++) if (ends[i].y - ends[i - 1].y < 12) ends[i].y = ends[i - 1].y + 12;
  const onMove = (e: React.MouseEvent<SVGSVGElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const px = ((e.clientX - rect.left) / rect.width) * W;
    let best = 0;
    let bd = Infinity;
    days.forEach((dd, i) => {
      const dx = Math.abs(x(dd.day) - px);
      if (dx < bd) {
        bd = dx;
        best = i;
      }
    });
    setHover(best);
  };
  const h = hover != null ? days[hover] : null;
  const marked = mark && d.days.some((dd) => dd.day === mark) ? mark : null;
  return (
    <div className="rounded-lg border border-border bg-surface">
      <div className="relative">
        <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-auto block" role="img" aria-label={`Median best fit per day: ${series.map((s) => s.label).join(", ")}`} onMouseMove={onMove} onMouseLeave={() => setHover(null)}>
          {ticks.map((v) => (
            <g key={v}>
              <line x1={L} x2={W - RM} y1={y(v)} y2={y(v)} className="stroke-rule" strokeWidth={1} />
              <text x={L - 8} y={y(v) + 4} textAnchor="end" fontSize={11} className="fill-muted-foreground tabular">
                {v.toFixed(2)}
              </text>
            </g>
          ))}
          <text x={L} y={H - 10} fontSize={11} className="fill-muted-foreground tabular">
            {formatDayShort(d.start, d.start.slice(0, 4) !== d.end.slice(0, 4))}
          </text>
          <text x={W - RM} y={H - 10} fontSize={11} textAnchor="end" className="fill-muted-foreground tabular">
            {formatDayShort(d.end, d.start.slice(0, 4) !== d.end.slice(0, 4))}
          </text>
          {marked ? <line x1={x(marked)} x2={x(marked)} y1={T} y2={H - B} className="stroke-faint" strokeWidth={1} /> : null}
          {h ? <line x1={x(h.day)} x2={x(h.day)} y1={T} y2={H - B} className="stroke-ink-2" strokeWidth={1} strokeDasharray="3 3" /> : null}
          {series.map((s) => (
            <polyline
              key={s.key}
              points={days
                .filter((dd) => dd.median_best[s.key] != null)
                .map((dd) => `${x(dd.day)},${y(dd.median_best[s.key]!)}`)
                .join(" ")}
              className={cn("fill-none", s.className)}
              strokeWidth={2}
              strokeDasharray={s.dash}
              strokeLinejoin="round"
              strokeLinecap="round"
            />
          ))}
          {series.map((s) =>
            days
              .filter((dd) => dd.median_best[s.key] != null)
              .map((dd) => (
                <circle key={`${s.key}:${dd.day}`} cx={x(dd.day)} cy={y(dd.median_best[s.key]!)} r={h?.day === dd.day || dd.day === marked ? 5 : 3.5} className={cn(s.className, s.fill)} strokeWidth={2} />
              )),
          )}
          {ends.map((e) => (
            <text key={e.s.key} x={W - RM + 8} y={e.y + 4} fontSize={11} className="fill-ink-2">
              {e.s.label}
            </text>
          ))}
        </svg>
        {h ? (
          <div
            className="pointer-events-none absolute top-2 rounded-md border border-border bg-surface px-3 py-2 text-label shadow-sm"
            style={{ left: `${(100 * x(h.day)) / W}%`, transform: x(h.day) > W / 2 ? "translateX(calc(-100% - 8px))" : "translateX(8px)" }}
          >
            <div className="text-ink font-medium">{formatDayLong(h.day)}</div>
            {series.map((s) => (
              <div key={s.key} className="tabular text-ink-2">
                {s.label}: {h.median_best[s.key]?.toFixed(3) ?? "none"} <span className="text-muted-foreground">({countOf(h, s.key)})</span>
              </div>
            ))}
          </div>
        ) : null}
      </div>
      <div className="flex flex-wrap gap-x-4 gap-y-1 px-4 py-2 border-t border-rule text-label text-muted-foreground">
        {series.map((s) => (
          <span key={s.key} className="inline-flex items-center gap-1.5">
            <svg width="22" height="10" viewBox="0 0 22 10" aria-hidden>
              <line x1={1} x2={21} y1={5} y2={5} className={s.className} strokeWidth={2} strokeDasharray={s.dash} strokeLinecap="round" />
            </svg>
            {s.label}
          </span>
        ))}
        <span>For each day, the median of the papers' best fit. Paper counts are in brackets.{marked ? " The thin line marks this day." : ""}</span>
      </div>
      <div className="px-4 pb-3">
        <CollapsibleButton open={table} onToggle={() => setTable((o) => !o)}>
          Table
        </CollapsibleButton>
        {table ? (
          <table className="mt-2 w-full text-label tabular">
            <thead>
              <tr className="text-muted-foreground">
                <th className="text-left font-normal py-1">Day</th>
                {series.map((s) => (
                  <th key={s.key} className="text-right font-normal">
                    {s.label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {days.map((dd) => (
                <tr key={dd.day} className="border-t border-rule">
                  <td className="py-1 text-ink-2">
                    <Link to={`/digests/${dd.day}/map`} className="text-ink-2 no-underline hover:text-link hover:underline">
                      {formatDayShort(dd.day, dd.day.slice(0, 4) !== d.end.slice(0, 4))}
                    </Link>
                  </td>
                  {series.map((s) => (
                    <td key={s.key} className="text-right text-ink-2">
                      {dd.median_best[s.key]?.toFixed(3) ?? "none"} <span className="text-muted-foreground">({countOf(dd, s.key)})</span>
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        ) : null}
      </div>
    </div>
  );
}
