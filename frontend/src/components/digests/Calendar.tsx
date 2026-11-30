import { ChevronLeft, ChevronRight } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import type { DigestSummary } from "@/lib/api";
import { formatMonth, parseDay, toIso, todayIso } from "@/lib/format";
import { cn } from "@/lib/utils";

const WEEKDAYS = ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"];

/** Fill step by kept count: 0 / 1–2 / 3–4 / 5+ (DESIGN.md "Calendar"). */
function fillClass(keep: number): string {
  if (keep >= 5) return "bg-cal-3";
  if (keep >= 3) return "bg-cal-2";
  if (keep >= 1) return "bg-accent-soft";
  return "bg-surface";
}

export function Calendar({
  days,
  selected,
  first,
  basePath = "/digests",
  suffix = "",
  labelOf = (d) => `${d.date}, ${d.keep} kept, ${d.maybe} maybe`,
  missingLabel = "no digest",
  gridLabel = "Digest calendar",
}: {
  days: DigestSummary[];
  /** selected digest date, YYYY-MM-DD */
  selected: string;
  /** earliest digest date; days before it are just numbers */
  first: string | null;
  /** where a day links to (the Feeds page reuses the calendar for pool days, `keep` = fetched) */
  basePath?: string;
  /** appended after the date: the map and Export keep their settings ("/map?days=14") */
  suffix?: string;
  labelOf?: (d: DigestSummary) => string;
  missingLabel?: string;
  /** the grid's name for screen readers ("Fetched papers calendar" on the Feeds tab) */
  gridLabel?: string;
}) {
  const sel = parseDay(selected);
  const [view, setView] = useState({ y: sel.getFullYear(), m: sel.getMonth() });
  const today = todayIso();
  const byDate = useMemo(() => new Map(days.map((d) => [d.date, d])), [days]);

  // Keep the visible month on the selected date when it changes.
  const [lastSelected, setLastSelected] = useState(selected);
  if (lastSelected !== selected) {
    setLastSelected(selected);
    setView({ y: sel.getFullYear(), m: sel.getMonth() });
  }

  const firstOfMonth = new Date(view.y, view.m, 1);
  const lead = (firstOfMonth.getDay() + 6) % 7; // Monday first
  const daysInMonth = new Date(view.y, view.m + 1, 0).getDate();
  const cells: (string | null)[] = [
    ...Array<null>(lead).fill(null),
    ...Array.from({ length: daysInMonth }, (_, i) => toIso(new Date(view.y, view.m, i + 1))),
  ];
  while (cells.length % 7) cells.push(null);

  const shift = (delta: number) => {
    const d = new Date(view.y, view.m + delta, 1);
    setView({ y: d.getFullYear(), m: d.getMonth() });
  };

  return (
    <div>
      <div className="flex items-center justify-between mb-2">
        <h2 className="text-row-title font-semibold text-ink">{formatMonth(view.y, view.m)}</h2>
        {/* bordered like the previous/next day arrows */}
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => shift(-1)}
            aria-label="Previous month"
            title="Previous month"
            className="size-control inline-flex items-center justify-center rounded-md border border-control bg-surface text-ink hover:bg-neutral-soft"
          >
            <ChevronLeft className="size-4" aria-hidden />
          </button>
          <button
            type="button"
            onClick={() => shift(1)}
            aria-label="Next month"
            title="Next month"
            className="size-control inline-flex items-center justify-center rounded-md border border-control bg-surface text-ink hover:bg-neutral-soft"
          >
            <ChevronRight className="size-4" aria-hidden />
          </button>
        </div>
      </div>
      <div className="grid grid-cols-7 gap-1 text-center text-label text-muted-foreground mb-1">
        {WEEKDAYS.map((w) => (
          <div key={w}>{w}</div>
        ))}
      </div>
      <div role="grid" aria-label={gridLabel} className="grid grid-cols-7 gap-1">
        {cells.map((iso, i) => {
          if (!iso) return <div key={`pad-${i}`} aria-hidden />;
          const digest = byDate.get(iso);
          const dayNum = Number(iso.slice(8));
          const isToday = iso === today;
          const isSelected = iso === selected;
          const future = iso > today;
          const beforeFirst = first !== null && iso < first;
          const missing = !digest && !future && !beforeFirst && first !== null;

          const base = cn(
            "relative h-[50px] rounded-md text-left p-1 flex flex-col justify-between",
            isToday && "ring-2 ring-inset ring-ink",
            isSelected && "outline-2 outline-link outline-offset-1",
          );

          if (digest) {
            return (
              <Link
                key={iso}
                to={`${basePath}/${iso}${suffix}`}
                aria-current={isSelected ? "date" : undefined}
                aria-label={labelOf(digest)}
                className={cn(base, fillClass(digest.keep), "no-underline text-ink hover:brightness-95")}
              >
                <span className="text-[11px] leading-none text-ink-2 tabular">{dayNum}</span>
                <span className="text-[14px] leading-none font-semibold text-ink tabular self-end pr-0.5 pb-0.5">
                  {digest.keep}
                </span>
              </Link>
            );
          }
          return (
            <div
              key={iso}
              aria-label={missing ? `${iso}, ${missingLabel}` : iso}
              className={cn(
                base,
                missing && "border border-dashed border-danger",
                !missing && "bg-surface",
                future || beforeFirst ? "text-faint" : "text-ink-2",
              )}
            >
              <span className="text-[11px] leading-none tabular">{dayNum}</span>
            </div>
          );
        })}
      </div>
    </div>
  );
}
