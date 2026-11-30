import { ChevronLeft, ChevronRight } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";

/**
 * Page frame (DESIGN.md Layout, rule 1).
 *
 * PageHeader: the header every main page starts with.
 *   title    the page title (h1, `page-title`)
 *   status   one status line under it (feed health, the digest count, the notes totals)
 *   actions  the page's actions, right of the title. From md up they sit in a box of
 *            `h-control` level with the title row and never make the header taller, so a
 *            tab strip below stays at the same y on every tab; a control with a label
 *            above it overflows that box, so give such a control its label beside it.
 *            Below md they wrap onto their own line under the status.
 *   <PageHeader title="Papers" status={<NotesLine />} actions={<Button>Export</Button>} />
 *
 * DayHeader: the day line of Feeds and Digests, one line: arrows, date, summary (muted),
 * then `link` at the right; `below` (the model line) goes under it, never between. Arrows,
 * date and link stay on the first row (level with the calendar's month row); a summary that
 * does not fit beside the date moves to its own line under it instead of being squeezed.
 *   prev / next  { to, label }: `to` null greys the arrow; `label` is its name and tooltip
 *   <DayHeader date="Wednesday 18 November 2026" summary="12 kept, 5 maybe"
 *     prev={{ to: "/digests/2026-11-17", label: "Previous digest" }} next={{ to: null, label: "Next digest" }}
 *     link={<Link to="/feeds/2026-11-18">Everything fetched for this day</Link>} below="Screened by" />
 */
export function PageHeader({ title, status, actions }: { title: ReactNode; status?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="grid grid-cols-1 md:grid-cols-[minmax(0,1fr)_auto] gap-x-6">
      <h1 className="md:col-start-1 md:row-start-1 min-h-control flex items-center text-page-title font-semibold text-ink">{title}</h1>
      {status ? <div className="md:col-start-1 md:row-start-2 text-body text-muted-foreground tabular mt-0.5">{status}</div> : null}
      {actions ? (
        <div className="mt-2 md:mt-0 md:col-start-2 md:row-start-1 md:h-control flex flex-wrap md:flex-nowrap items-center gap-x-4 gap-y-2">{actions}</div>
      ) : null}
    </div>
  );
}

export type DayLink = { to: string | null; label: string };

const ARROW =
  "size-control inline-flex items-center justify-center rounded-md border border-control bg-surface text-ink " +
  "no-underline hover:bg-neutral-soft aria-disabled:opacity-40 aria-disabled:pointer-events-none";

export function DayHeader({
  date,
  prev,
  next,
  summary,
  link,
  below,
}: {
  date: ReactNode;
  prev: DayLink;
  next: DayLink;
  summary?: ReactNode;
  link?: ReactNode;
  below?: ReactNode;
}) {
  return (
    <div className="space-y-1">
      <div className="flex flex-wrap md:flex-nowrap items-start gap-x-4 gap-y-2">
        <div className="flex flex-1 min-w-0 flex-wrap items-center gap-x-4 gap-y-1">
          <div className="flex shrink-0 items-center gap-1.5">
            <DayArrow link={prev} icon={<ChevronLeft className="size-4" aria-hidden />} />
            <DayArrow link={next} icon={<ChevronRight className="size-4" aria-hidden />} />
          </div>
          <h2 className="min-w-0 md:shrink-0 md:whitespace-nowrap text-page-title font-semibold text-ink">{date}</h2>
          {summary ? <span className="min-w-0 text-label text-muted-foreground tabular">{summary}</span> : null}
        </div>
        {link ? (
          <span className="ml-auto min-h-control flex flex-wrap md:flex-nowrap md:shrink-0 md:whitespace-nowrap items-center gap-x-3 text-button font-medium">{link}</span>
        ) : null}
      </div>
      {below ? <div className="text-label text-muted-foreground tabular">{below}</div> : null}
    </div>
  );
}

function DayArrow({ link, icon }: { link: DayLink; icon: ReactNode }) {
  return (
    <Link to={link.to ?? "#"} aria-disabled={!link.to} aria-label={link.label} title={link.label} className={ARROW}>
      {icon}
    </Link>
  );
}
