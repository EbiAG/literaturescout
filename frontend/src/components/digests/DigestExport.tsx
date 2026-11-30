import { useNavigate, useSearchParams } from "react-router-dom";
import { Segmented } from "@/components/Form";
import { ViewField, controlGrid } from "@/components/ViewControls";
import { DaysFields, daysTracks, readRange } from "@/components/digests/DaysRange";
import type { DigestSummary } from "@/lib/api";
import { formatDayShort, plural } from "@/lib/format";
import { exportDigestsUrl } from "@/lib/papers";
import { cn } from "@/lib/utils";

/**
 * The Export tab: the digests of a range ending on the page's day, as CSV or
 * Markdown. Days is the map's control; the settings live in the address
 * (`?days=`, `?from=`, `?format=md`), defaults left out. The count comes from
 * the digest index: days with a digest, not days the scout only fetched.
 */
type Format = "csv" | "md";
const FORMATS: { value: Format; label: string }[] = [
  { value: "csv", label: "CSV" },
  { value: "md", label: "Markdown" },
];

export function DigestExport({ date, days }: { date: string; /** the digest index, newest first */ days: DigestSummary[] | undefined }) {
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const range = readRange(params, date);
  const format: Format = params.get("format") === "md" ? "md" : "csv";
  const set = (patch: Record<string, string | null | undefined>) => {
    const out = new URLSearchParams(params);
    for (const [k, v] of Object.entries(patch)) {
      if (v === undefined) continue;
      if (v === null) out.delete(k);
      else out.set(k, v);
    }
    setParams(out, { replace: true });
  };
  // To is the page's day: a new one goes there with the settings, as the calendar does
  const goTo = (to: string) => {
    const out = new URLSearchParams(params);
    if (range.from && range.from > to) out.set("from", to);
    const qs = out.toString();
    navigate(`/digests/${to}/export${qs ? `?${qs}` : ""}`);
  };

  const count = days ? days.filter((d) => !d.pool_only && d.date >= range.start && d.date <= date).length : null;
  const years = range.start.slice(0, 4) !== date.slice(0, 4);
  const span = range.start === date ? formatDayShort(date) : `${formatDayShort(range.start, years)} to ${formatDayShort(date, years)}`;
  const empty = count === 0;

  // the map's tracks (Days, Papers as two, Pull to interests), so Days sits where it does on the map
  return (
    <div className="space-y-4">
      <div className="border-b border-border py-3 grid gap-x-4 gap-y-3 items-end" style={controlGrid(daysTracks(range) + 3)}>
        <DaysFields date={date} range={range} onRange={set} onTo={goTo} />
        <div className="col-span-2 min-w-0 flex flex-wrap items-end gap-x-4 gap-y-3">
          <ViewField label="Format" group className="flex-none">
            <Segmented value={format} onChange={(v) => set({ format: v === "csv" ? null : v })} options={FORMATS} label="Format" />
          </ViewField>
          <div className="flex h-control items-center">
            <a
              href={empty ? undefined : exportDigestsUrl(format, range.start, date)}
              download
              aria-disabled={empty}
              className={cn(
                "inline-flex items-center h-control px-3.5 rounded-md border border-control bg-surface text-button font-medium text-ink no-underline hover:bg-neutral-soft whitespace-nowrap",
                empty && "opacity-40 pointer-events-none",
              )}
            >
              Download
            </a>
          </div>
        </div>
      </div>
      {count !== null ? (
        <p className="text-label text-muted-foreground tabular">
          {count ? `${plural(count, "digest")}, ${span}` : range.start === date ? "No digest on this day" : "No digests between these days"}
        </p>
      ) : null}
    </div>
  );
}
