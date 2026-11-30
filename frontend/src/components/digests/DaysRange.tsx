import { Select, TextInput } from "@/components/Form";
import { ViewField } from "@/components/ViewControls";
import { shiftDay } from "@/lib/format";

/**
 * The Days control shared by the Embedding map and Export: this day, a window
 * of N days ending on it, or two dates. The range lives in the address
 * (`?days=14`, `?from=<date>`); its last day is the page's day, so the
 * calendar, the arrows and the To field move the window by moving that day.
 */
export const RANGES = [
  { value: "1", label: "This day" },
  { value: "7", label: "7 days" },
  { value: "14", label: "14 days" },
  { value: "30", label: "30 days" },
  { value: "90", label: "90 days" },
  { value: "dates", label: "Dates" },
];
export const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;

export type DaysRange = { kind: string; start: string; from: string | null };

/** The range in the address, ending on `date`. */
export function readRange(params: URLSearchParams, date: string): DaysRange {
  const days = params.get("days");
  const from = params.get("from");
  const kind = from && DATE_RE.test(from) ? "dates" : days && ["7", "14", "30", "90"].includes(days) ? days : "1";
  const start = kind === "dates" ? (from! < date ? from! : date) : shiftDay(date, -(Number(kind) - 1));
  return { kind, start, from };
}

/** Grid tracks the Days fields take: Days, plus From and To for two dates. */
export function daysTracks(range: DaysRange): number {
  return range.kind === "dates" ? 3 : 1;
}

/**
 * Days, then From and To for two dates, as cells of a control grid (ViewControls).
 * `onRange` gets the address change (`days`/`from`, null to drop); `onTo` a new
 * last day, which is a new page day.
 */
export function DaysFields({
  date,
  range,
  onRange,
  onTo,
}: {
  date: string;
  range: DaysRange;
  onRange: (patch: { days?: string | null; from?: string | null }) => void;
  onTo: (to: string) => void;
}) {
  return (
    <>
      <ViewField label="Days">
        <Select
          value={range.kind}
          onChange={(v) => onRange(v === "1" ? { days: null, from: null } : v === "dates" ? { days: null, from: range.from ?? shiftDay(date, -13) } : { days: v, from: null })}
          options={RANGES}
        />
      </ViewField>
      {range.kind === "dates" ? (
        <>
          <ViewField label="From">
            <TextInput type="date" value={range.start} max={date} onChange={(v) => v && onRange({ from: v })} title="First day of the range" />
          </ViewField>
          <ViewField label="To">
            <TextInput type="date" value={date} onChange={(v) => DATE_RE.test(v) && v !== date && onTo(v)} title="Last day of the range, the day shown" />
          </ViewField>
        </>
      ) : null}
    </>
  );
}
