import { AlertTriangle } from "lucide-react";
import { SettingsLine } from "@/components/SettingsLine";
import { Working } from "@/components/Working";
import { useMemo } from "react";
import { Link, Navigate, useParams } from "react-router-dom";
import { EmptyState } from "@/components/EmptyState";
import { DayHeader, PageHeader } from "@/components/PageHeader";
import { TwoColumn } from "@/components/layout/TwoColumn";
import { Calendar } from "@/components/digests/Calendar";
import { PoolDayView, poolModelLine } from "@/components/pool/PoolDayView";
import type { DigestSummary } from "@/lib/api";
import { useDigestIndex } from "@/lib/digests";
import { useFeeds } from "@/lib/feeds";
import { formatDayLong, formatStamp, plural, todayIso } from "@/lib/format";
import { type PoolDay, usePoolDay, usePoolIndex } from "@/lib/pool";

const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;

/**
 * Module 1's page: what the feeds
 * brought, one day at a time, every paper with its fate. The feed list
 * itself lives in Settings → Feeds; a health line on top says whether the
 * last run had failing feeds and links there.
 */
export default function FeedsPage() {
  const { date } = useParams<{ date: string }>();
  const index = usePoolIndex();

  if (!date) {
    if (index.isPending) return <Frame><Working>Loading</Working></Frame>;
    if (index.isError) return <Frame><EmptyState title="Could not load the fetched papers">{(index.error as Error).message}</EmptyState></Frame>;
    if (!index.data.latest) return <Frame><NoPoolYet /></Frame>;
    // today, even before the run: a day without a run says so, and the calendar shows where the runs are
    return <Navigate to={`/feeds/${todayIso()}`} replace />;
  }
  if (!DATE_RE.test(date)) return <Navigate to="/feeds" replace />;
  return <FeedsDay date={date} />;
}

/** The page header shared with Digests and Papers (PageHeader): title and the health line. */
function Frame({ actions, children }: { actions?: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="space-y-5">
      <PageHeader title="Feeds" status={<HealthLine />} actions={actions} />
      {children}
    </div>
  );
}

/** One line, only when something needs a look (review FT1): Fetch feeds has not run, or feeds failed, with a link to them. */
function HealthLine() {
  const feeds = useFeeds();
  const d = feeds.data;
  if (!d) return null;
  const t = d.totals;
  const r = d.report;
  if (!r) return <p>Fetch feeds has not run yet.</p>;
  const failing = t.failing ?? 0;
  const missing = d.sections.flatMap((s) => s.feeds).filter((f) => f.missing_at && !f.paused).map((f) => f.name);
  if (!failing && !missing.length) return null;
  return (
    <div className="space-y-1">
      {failing ? (
        <p className="flex flex-wrap items-center gap-x-2 text-danger">
          <AlertTriangle className="size-4 shrink-0" aria-hidden />
          <span>
            Last run {formatStamp(r.started)}: {plural(t.ok ?? 0, "feed")} OK, <span className="font-medium">{failing} failed</span>.
          </span>
          <Link to="/settings/feeds" className="text-link">
            See which
          </Link>
        </p>
      ) : null}
      {missing.length ? (
        <p className="flex items-start gap-x-2 text-ink-2">
          <AlertTriangle className="size-4 shrink-0 mt-[3px]" aria-hidden />
          <span>
            <SettingsLine text={missingText(missing)} />
          </span>
        </p>
      ) : null}
    </div>
  );
}

/** "Nature Communications may be missing papers. ..." or "2 feeds may be missing papers: A and B. ..." */
function missingText(names: string[]): string {
  const why = "You can see why in Settings → Feeds.";
  if (names.length === 1) return `${names[0]} may be missing papers. ${why}`;
  const list = `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
  return `${names.length} feeds may be missing papers: ${list}. ${why}`;
}

function NoPoolYet() {
  return (
    <EmptyState title="Nothing fetched yet">Fetch feeds has not run yet.</EmptyState>
  );
}

function FeedsDay({ date }: { date: string }) {
  const index = usePoolIndex();
  const digests = useDigestIndex();

  const days = index.data?.days ?? [];
  const asSummaries = useMemo<DigestSummary[]>(() => days.map((p) => ({ date: p.date, keep: p.counts.fetched, maybe: 0, title_only: 0, files: p.files })), [days]);
  const today: PoolDay | undefined = days.find((p) => p.date === date);
  const sorted = useMemo(() => [...days.map((p) => p.date)].sort(), [days]);
  const prev = [...sorted].reverse().find((d) => d < date) ?? null;
  const next = sorted.find((d) => d > date) ?? null;
  const hasDigest = digests.data?.days.some((d) => d.date === date && !d.pool_only) ?? false;
  const isToday = date === todayIso();
  // a run report dated this day means Fetch feeds ran but recorded no list of papers (the older pipeline)
  const report = useFeeds().data?.report;
  const ranThatDay = Boolean(report && report.started.slice(0, 10) === date);
  // the model line sits under the day line; the list below reads the same (cached) day
  const pool = usePoolDay(date, Boolean(today));

  return (
    <Frame>
      <TwoColumn
        side={
          index.data ? (
            <Calendar
              days={asSummaries}
              selected={date}
              first={sorted[0] ?? null}
              basePath="/feeds"
              labelOf={(d) => `${d.date}, ${d.keep} fetched`}
              missingLabel="no run"
              gridLabel="Fetched papers calendar"
            />
          ) : (
            <div className="h-[280px]" />
          )
        }
        sideLabel="Fetched papers calendar"
        collapsibleOnPhone="Calendar"
        mainClassName="space-y-4"
      >
        <DayHeader
          date={formatDayLong(date)}
          summary={today ? plural(today.counts.fetched, "new paper") : null}
          prev={{ to: prev ? `/feeds/${prev}` : null, label: "Previous day" }}
          next={{ to: next ? `/feeds/${next}` : null, label: "Next day" }}
          link={
            hasDigest ? (
              <Link to={`/digests/${date}`} className="text-link no-underline hover:underline">
                Open in Digests
              </Link>
            ) : null
          }
          below={today && pool.data ? poolModelLine(pool.data) : null}
        />
        {index.data && !today ? (
          <EmptyState title={isToday && !ranThatDay ? "Nothing fetched yet today" : `Nothing fetched on ${formatDayLong(date)}`}>
            {ranThatDay
              ? `The run of ${formatStamp(report!.started)} recorded no list of fetched papers.`
              : isToday
                ? "Fetch feeds has not run yet today."
                : "Fetch feeds did not run that day."}{" "}
            {index.data.latest ? <Link to={`/feeds/${index.data.latest}`}>Latest day: {formatDayLong(index.data.latest)}</Link> : null}
          </EmptyState>
        ) : (
          <PoolDayView date={date} />
        )}
      </TwoColumn>
    </Frame>
  );
}
