import { AlertTriangle, Check, ChevronDown, Loader2, X } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Badge } from "@/components/Badge";
import { Button } from "@/components/Button";
import { Working } from "@/components/Working";
import { CollapsibleButton } from "@/components/Collapsible";
import { RunLog } from "@/components/RunLog";
import { EmptyState } from "@/components/EmptyState";
import { WelcomeDialog } from "@/components/WelcomeDialog";
import { MiniMap } from "@/components/digests/MiniMap";
import { StatusBadges } from "@/components/digests/StatusBadges";
import type { HomeStatus, JobStatus, RunSummary, SetupStatus } from "@/lib/api";
import { useDigestMap, useLatestDigest, useStartEmbed } from "@/lib/digests";
import { formatDayLong, formatStamp, plural } from "@/lib/format";
import { type JobId, JOB_ORDER } from "@/lib/jobs";
import { useHomeStatus } from "@/lib/status";
import { cn } from "@/lib/utils";
import { TwoColumn } from "@/components/layout/TwoColumn";
import { type Column, Table, TableRow } from "@/components/layout/Table";
import { PaperTitle } from "@/components/PaperTitle";
import { SourceLine } from "@/components/SourceLine";
import { sourceLine } from "@/lib/source";
import { usePoolDay } from "@/lib/pool";
import { useFeeds } from "@/lib/feeds";

export default function HomePage() {
  const status = useHomeStatus();
  const digest = useLatestDigest();
  const [sp, setSp] = useSearchParams();
  const runsOpen = sp.get("runs") === "1";
  const setRunsOpen = (open: boolean) => {
    const next = new URLSearchParams(sp);
    if (open) next.set("runs", "1");
    else next.delete("runs");
    setSp(next, { replace: true });
  };

  if (status.isPending) return <Frame><Working>Loading</Working></Frame>;
  if (status.isError) {
    return (
      <Frame>
        <EmptyState title="LiteratureScout is not running">
          Start it from the LiteratureScout shortcut, then reload this page.
        </EmptyState>
      </Frame>
    );
  }
  const s = status.data;
  const setup = setupSteps(s);
  const mapDay = s.modules.scout !== "fetch" ? (s.latest_digest?.date ?? s.pool?.date ?? null) : null;
  // a ranked digest: every paper kept, its tags only the closest interest
  const ranked = Boolean(digest.data?.ranked_only && digest.data.date === s.latest_digest?.date);

  return (
    <Frame>
      {s.setup && !s.setup.welcomed ? <WelcomeDialog /> : null}
      <LastNight s={s} open={runsOpen} onToggle={() => setRunsOpen(!runsOpen)} />
      {runsOpen ? <RunsTable jobs={s.jobs} /> : null}
      {s.feeds.report?.note ? <p className="text-label text-ink-2 -mt-4">{s.feeds.report.note}</p> : null}
      {setup?.everRan ? <SetupList steps={setup.steps} everRan /> : null}

      {/* main: today's digest, or with the digest off what came in per feed; before the first run, the setup list.
          Side (right): note queue, map, feeds today */}
      <TwoColumn side={<StatusColumn s={s} mapDay={mapDay} />} sidePosition="right" sideLabel="Status" sideClassName="space-y-7">
        <section className="space-y-3">
          {setup && !setup.everRan ? (
            <SetupList steps={setup.steps} everRan={false} />
          ) : s.modules.scout === "fetch" ? (
            <NewToday s={s} />
          ) : (
          <>
          <ColumnHead
            title={s.latest_digest?.date === s.today ? "Today's digest" : "Latest digest"}
            status={
              s.latest_digest ? (
                <>
                  {s.latest_digest.date !== s.today ? `${formatDayLong(s.latest_digest.date)}: ` : ""}
                  {ranked ? `${plural(digest.data?.papers.length ?? s.latest_digest.keep, "paper")}, best fit first` : `${s.latest_digest.keep} kept, ${s.latest_digest.maybe} maybe`}
                </>
              ) : null
            }
            link={s.latest_digest ? { to: `/digests/${s.latest_digest.date}`, label: "Open in Digests" } : undefined}
          />
          {!s.latest_digest || s.latest_digest.pool_only ? (
            s.pool ? (
              <EmptyState title="No digest for the latest run">
                {plural(s.pool.counts.fetched, "new paper")} {s.pool.counts.fetched === 1 ? "was" : "were"} fetched on {formatDayLong(s.pool.date)}.{" "}
                <Link to={`/feeds/${s.pool.date}`}>Everything fetched for this day</Link>
              </EmptyState>
            ) : (
            <EmptyState title="No digest yet">
              {lastFailed(s, "fetch")
                ? "Fetch feeds failed in its last run. See Logs above."
                : lastFailed(s, "digest")
                  ? "The digest failed in its last run. See Logs above."
                  : "The digest has not run yet."}
            </EmptyState>
            )
          ) : digest.isPending ? (
            <Working>Loading</Working>
          ) : digest.isError ? (
            <EmptyState title="Could not load the digest">{(digest.error as Error).message}</EmptyState>
          ) : (
            <div className="rounded-lg border border-border bg-surface divide-y divide-rule">
              {digest.data.papers.map((p, i) => {
                const href = p.doi ? `https://doi.org/${p.doi}` : p.link || undefined;
                const display = p.feed_name ?? digest.data.feed_names[p.journal];
                return (
                  <article key={`${p.doi ?? p.title}-${i}`} className={cn("grid gap-x-2 px-4 py-3.5", ranked ? "grid-cols-1" : "grid-cols-[60px_minmax(0,1fr)]")}>
                    {ranked ? null : (
                      <div className="pt-0.5">
                        <Badge kind={p.bucket} />
                      </div>
                    )}
                    <div className="min-w-0">
                      {/* the badges keep their own column at the right: they never wrap under the title */}
                      <div className="flex items-start gap-x-3">
                        <h3 className="text-row-title font-semibold text-ink flex-1 min-w-0">
                          {href ? (
                            <a href={href} target="_blank" rel="noreferrer" className="text-ink no-underline hover:text-link hover:underline">
                              <PaperTitle title={p.title} />
                            </a>
                          ) : (
                            p.title
                          )}
                        </h3>
                        <div className="shrink-0">
                          <StatusBadges
                            zotero={p.doi ? digest.data.zotero[p.doi] : undefined}
                            noteStem={p.doi ? digest.data.notes[p.doi] : undefined}
                            state={digest.data.zotero_state}
                            titleOnly={p.title_only}
                          />
                        </div>
                      </div>
                      <div className="mt-0.5 flex flex-wrap items-baseline gap-x-3 text-label">
                        <SourceLine {...sourceLine(p.journal, display, p.journal_is_feed)} />
                        {ranked ? (
                          p.best_theme ? <span className="text-muted-foreground">{p.best_theme}</span> : null
                        ) : p.tags.map((t) => (
                          <Link key={t} to={`/digests/${digest.data.date}?tag=${encodeURIComponent(t)}`} className="font-mono text-mono-small text-muted-foreground no-underline hover:text-link hover:underline">
                            #{t}
                          </Link>
                        ))}
                      </div>
                    </div>
                  </article>
                );
              })}
            </div>
          )}
          </>
          )}
        </section>
      </TwoColumn>
    </Frame>
  );
}

/** The heading of a Home column block: title, optional muted status, the "Open in X" link at the right.
 *  One size in both columns, so the two columns' headings and links sit on one line. */
function ColumnHead({ title, status, link }: { title: React.ReactNode; status?: React.ReactNode; link?: { to: string; label: string } }) {
  return (
    <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
      <h2 className="text-section-title font-semibold text-ink">{title}</h2>
      {status ? <span className="text-body text-muted-foreground tabular">{status}</span> : null}
      {link ? (
        <Link to={link.to} className="ml-auto text-button font-medium no-underline hover:underline">
          {link.label}
        </Link>
      ) : null}
    </div>
  );
}

/** The right-hand column: note queue, the map, feeds today. */
function StatusColumn({ s, mapDay }: { s: HomeStatus; mapDay: string | null }) {
  return (
    <>
    {s.modules.notes ? (
    <section className="space-y-3">
      <ColumnHead title="Note queue" link={{ to: "/papers", label: "Open in Papers" }} />
      <div>
      {s.zotero.available ? (
        <div className="divide-y divide-rule border-y border-rule">
          <QueueRow label="Queued" n={s.zotero.counts.queued} />
          <QueueRow label="In progress" n={s.zotero.counts.in_progress} />
          <QueueRow label="Failed" n={s.zotero.counts.failed} danger />
          <QueueRow label="Papers with a note" n={s.papers_with_note} />
        </div>
      ) : (
        <p className="text-label text-muted-foreground">
          Zotero unavailable: {s.zotero.reason}. {plural(s.papers_with_note, "paper")} with a note.
        </p>
      )}
      <ZoteroLine z={s.zotero} />
      </div>
    </section>
    ) : null}

    {mapDay ? <HomeMap day={mapDay} /> : null}

    <section className="space-y-3">
      <ColumnHead title="Feeds today" link={{ to: "/feeds", label: "Open in Feeds" }} />
      {s.feeds.report ? (
        <div>
          <div className="flex flex-wrap gap-[3px]" aria-label={`${plural(s.feeds.ok, "feed")} OK, ${s.feeds.failing} failed`}>
            {s.feeds.cells.map((c) => (
              <Link
                key={c.url}
                to="/feeds"
                title={`${c.name}: ${c.ok ? "OK" : c.status ? `failed (${c.status})` : "failed"}`}
                className={cn("block h-2.5 w-2.5 rounded-xs", c.ok ? "bg-success-soft" : "bg-danger")}
              />
            ))}
          </div>
          <p className="mt-2 text-label text-ink-2 tabular">
            {plural(s.feeds.ok, "feed")} OK
            {s.feeds.failing ? (
              <>
                , <span className="text-danger font-medium">{s.feeds.failing} failed</span>
              </>
            ) : null}
            .
            {s.pool && s.pool.date === s.feeds.report.started.slice(0, 10) ? (
              <>
                {" "}
                <Link to={`/feeds/${s.pool.date}`} className="text-link no-underline hover:underline" title="Everything fetched that day, with what happened to each paper">
                  Everything fetched for this day
                </Link>
                {s.pool.mode === "fetch" ? ", not ranked" : ""}.
              </>
            ) : s.feeds.report.new_papers != null ? (
              ` ${plural(s.feeds.report.new_papers, "new paper")}.`
            ) : null}
          </p>
        </div>
      ) : (
        <p className="text-label text-muted-foreground">Fetch feeds has not run yet.</p>
      )}
    </section>
    </>
  );
}
// ---- first run --------------------------------------------

type SetupStep = { to: string; label: string; done: boolean; detail: string };

/**
 * The setup steps in order, from the status facts, for the modules that are
 * on; null once everything needed is set and a run has happened. Shown
 * again when a module is switched on later without its setup (Paper notes
 * without Zotero), so the gap is named where the user looks first.
 */
function setupSteps(s: HomeStatus): { steps: SetupStep[]; everRan: boolean } | null {
  const st: SetupStatus | null = s.setup;
  if (!st) return null;
  const rank = s.modules.scout !== "fetch";
  const score = s.modules.scout === "model";
  const notes = s.modules.notes;
  const llm = st.llm;
  // ticked once the model has answered a Test (or written a digest or note), not because a default is set
  const llmReady = llm.tested && (llm.mode !== "api" || Boolean(llm.key_found));
  const llmDetail = llmReady
    ? llm.mode === "api"
      ? `${llm.model} at ${llm.provider}`
      : llm.mode === "cli"
        ? `${llm.model} through your login`
        : `${llm.model} on this computer`
    : llm.mode === "api" && !llm.key_found
      ? `${llm.model} at ${llm.provider}: the key is missing.`
      : "Choose the language model, then click Test.";
  const steps: SetupStep[] = [
    { to: "/settings/feeds", label: "Feeds", done: st.feeds_active > 0, detail: st.feeds_active ? plural(st.feeds_active, "feed") : "Add journal feeds." },
    ...(rank ? [{ to: "/settings/interests", label: "Interests", done: st.interests > 0, detail: st.interests ? plural(st.interests, "interest") : "Add your interests." }] : []),
    ...(rank ? [{ to: "/settings/ranking", label: "Ranking", done: st.embeddings_mode !== "off", detail: st.embeddings_mode !== "off" ? st.embeddings_model : "Choose where the ranking model runs." }] : []),
    ...(score || notes ? [{ to: "/settings/llm", label: "Language model", done: llmReady, detail: llmDetail }] : []),
    ...(notes ? [{ to: "/settings/zotero", label: "Zotero", done: s.zotero.available, detail: s.zotero.available ? "Connected" : "Enter your Zotero user ID and API key." }] : []),
  ];
  if (st.ever_ran && steps.every((x) => x.done)) return null;
  steps.push({ to: "/settings/jobs", label: "Fetch feeds", done: st.ever_ran, detail: st.ever_ran ? "Has run" : "Click Run now in Settings → Jobs, or wait for the first scheduled run." });
  return { steps, everRan: st.ever_ran };
}

function SetupList({ steps, everRan }: { steps: SetupStep[]; everRan: boolean }) {
  return (
    <section className="rounded-lg border border-border bg-surface px-5 py-4 max-w-2xl space-y-3">
      <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
        <h2 className="text-card-title font-semibold text-ink">{everRan ? "Remaining steps" : "Set up LiteratureScout"}</h2>
        <Link to="/settings" className="text-label text-muted-foreground no-underline hover:text-link hover:underline">
          Digest and Paper notes: Settings → General
        </Link>
      </div>
      <ol className="space-y-2">
        {steps.map((x, i) => (
          <li key={x.to} className="grid grid-cols-[24px_132px_minmax(0,1fr)] items-baseline gap-x-2">
            {x.done ? (
              <Check className="size-4 self-center text-success" aria-label="done" />
            ) : (
              <span className="size-5 self-center inline-flex items-center justify-center rounded-full border border-control font-mono text-mono-small text-ink-2 tabular" aria-hidden>
                {i + 1}
              </span>
            )}
            <Link to={x.to} className={cn("text-body no-underline hover:underline", x.done ? "text-ink-2" : "text-ink font-medium")}>
              {x.label}
            </Link>
            <span className="text-label text-muted-foreground">{x.detail}</span>
          </li>
        ))}
      </ol>
    </section>
  );
}

function Frame({ children }: { children: React.ReactNode }) {
  return (
    <div className="space-y-6">
      <h1 className="sr-only">Home</h1>
      {children}
    </div>
  );
}

/**
 * The compact map: the day's kept papers and maybes on the
 * interests, the whole card a link to the day's map. The digest stores
 * the day's vectors as it runs, so the map is normally there by morning; a day
 * from before that offers "Map the day".
 */
function HomeMap({ day }: { day: string }) {
  const map = useDigestMap(day);
  const start = useStartEmbed();
  const d = map.data;
  if (!d || d.status === "off" || d.status === "no_pool" || d.status === "error") return null;
  const papers = d.papers.filter((p) => p.fate === "keep" || p.fate === "kept" || p.fate === "maybe");
  const kept = papers.filter((p) => p.fate !== "maybe").length;
  // a ranked digest marks its papers `kept`, a screened one `keep` or `maybe`: no Maybe to count
  const ranked = papers.length > 0 && papers.every((p) => p.fate === "kept");
  const what = ranked ? `${plural(papers.length, "paper")}` : `${kept} kept and ${papers.length - kept} maybe papers`;
  const href = `/digests/${day}/map`;
  return (
    <section className="space-y-3">
      <ColumnHead title="Ranking map" link={{ to: href, label: "Open the map" }} />
      {d.status === "ready" ? (
        <div>
          <Link to={href} className="block rounded-lg border border-border bg-surface p-2 no-underline hover:border-control" title="The day's map">
            <MiniMap themes={d.themes} papers={papers} label={ranked ? `${plural(papers.length, "paper")} between the interests` : `${kept} kept and ${papers.length - kept} maybe papers between the interests`} />
          </Link>
          <p className="mt-1.5 text-label text-muted-foreground tabular">
            {what}, each placed near the interests it fits best.
          </p>
        </div>
      ) : d.status === "embedding" ? (
        <Working className="text-label tabular">
          Mapping, {d.done} of {d.total} papers
        </Working>
      ) : (
        <p className="text-label text-muted-foreground">
          <Button variant="text" onClick={() => start.mutate(day)} busy={start.isPending}>
            Map the day
          </Button>
          {d.status === "stale" && d.message ? ` ${d.message}` : ""}
        </p>
      )}
    </section>
  );
}

/**
 * Home with the digest off: the latest day's new papers counted per feed,
 * grouped by the feed list's sections, each feed a link to its papers.
 */
function NewToday({ s }: { s: HomeStatus }) {
  const day = s.pool?.date;
  const pool = usePoolDay(day, Boolean(day));
  const feeds = useFeeds();
  if (!day) {
    return (
      <EmptyState title="Nothing fetched yet">
        {lastFailed(s, "fetch") ? "Fetch feeds failed in its last run. See Logs above." : "Fetch feeds has not run yet."}
      </EmptyState>
    );
  }
  const counts = new Map((pool.data?.feeds ?? []).filter((f) => f.url && f.count > 0).map((f) => [f.url as string, f]));
  const groups: { name: string; rows: { url: string; name: string; count: number }[] }[] = [];
  const placed = new Set<string>();
  for (const sec of feeds.data?.sections ?? []) {
    const rows = sec.feeds.filter((f) => counts.has(f.url)).map((f) => ({ url: f.url, name: f.name, count: counts.get(f.url)!.count }));
    rows.forEach((r) => placed.add(r.url));
    if (rows.length) groups.push({ name: sec.name, rows });
  }
  const rest = [...counts.values()].filter((f) => !placed.has(f.url as string));
  if (rest.length) groups.push({ name: "Other feeds", rows: rest.map((f) => ({ url: f.url as string, name: f.name ?? (f.url as string), count: f.count })) });
  const total = pool.data?.counts.fetched ?? s.pool?.counts.fetched ?? 0;
  return (
    <>
      <ColumnHead
        title={day === s.today ? "New today" : `New on ${formatDayLong(day)}`}
        status={`${plural(total, "paper")} from ${plural(counts.size, "feed")}`}
        link={{ to: `/feeds/${day}`, label: "Open in Feeds" }}
      />
      {pool.isPending || feeds.isPending ? (
        <Working>Loading</Working>
      ) : total === 0 ? (
        <EmptyState title="No new papers">The feeds had nothing new.</EmptyState>
      ) : (
        <div className="rounded-lg border border-border bg-surface px-4 py-1">
          {groups.map((g) => (
            <section key={g.name} className="py-2">
              <h3 className="text-group-title font-semibold text-ink pt-1 pb-1">{g.name}</h3>
              <ul className="divide-y divide-rule">
                {g.rows.map((r) => (
                  <li key={r.url}>
                    <Link to={`/feeds/${day}?feed=${encodeURIComponent(r.url)}`} className="flex items-center justify-between gap-4 py-2 text-body text-ink no-underline hover:text-link">
                      <span className="min-w-0 truncate">{r.name}</span>
                      <span className="font-mono text-mono tabular text-ink-2">{r.count}</span>
                    </Link>
                  </li>
                ))}
              </ul>
            </section>
          ))}
        </div>
      )}
    </>
  );
}

function QueueRow({ label, n, danger }: { label: string; n: number; danger?: boolean }) {
  const hot = danger && n > 0;
  return (
    <div className="flex items-center justify-between py-2.5">
      <span className={cn("text-body", hot ? "text-danger" : "text-ink")}>{label}</span>
      <span className={cn("font-mono text-mono tabular", hot ? "text-danger font-medium" : "text-ink")}>{n}</span>
    </div>
  );
}

/** The Zotero line under the note queue, only on a problem (review H37): out of date, a failed check, the first check running. */
function ZoteroLine({ z }: { z: HomeStatus["zotero"] }) {
  if (!z.available) return null;
  const at = z.fetched ? formatStamp(z.fetched) : null;
  if (!at && z.refreshing && !z.error)
    return (
      <p className="mt-1.5 text-label text-muted-foreground">
        <Working inline>Checking Zotero</Working>
      </p>
    );
  const line = z.error ? (at ? `Zotero check failed; last checked ${at}` : "Zotero check failed") : at && z.stale ? `Zotero last checked ${at}: out of date` : null;
  return line ? <p className="mt-1.5 text-label text-muted-foreground tabular">{line}</p> : null;
}

// ---- last night strip --------------------------------------------------------

/** The job's last run failed; `scout` (an older backend) counts as Fetch feeds. */
function lastFailed(s: HomeStatus, job: JobId): boolean {
  return s.jobs.find((j) => j.job === job || (job === "fetch" && j.job === "scout"))?.last?.ok === false;
}

const order = (j: JobStatus) => JOB_ORDER.indexOf(j.job === "scout" ? "fetch" : j.job);

function LastNight({ s, open, onToggle }: { s: HomeStatus; open: boolean; onToggle: () => void }) {
  const jobs = [...s.jobs].sort((a, b) => order(a) - order(b));
  // failed runs first, as in the mockup, then runs with warnings
  const rank = (j: JobStatus) => (runState(j.last) === "failed" ? 2 : runState(j.last) === "warned" ? 1 : 0);
  jobs.sort((a, b) => rank(b) - rank(a));
  return (
    <div
      className={cn(
        "rounded-lg border px-4 min-h-touch flex flex-wrap items-center gap-x-5 gap-y-2 py-2",
        s.any_failed ? "bg-danger-soft border-danger-line" : "bg-surface border-border",
      )}
    >
      <span className="text-body font-medium text-ink">Jobs</span>
      {jobs.some((j) => j.last) ? (
        jobs.map((j) => <RunChip key={j.job} job={j} />)
      ) : (
        <span className="text-body text-muted-foreground">None yet</span> // a new install: no row of "no log"
      )}
      <Button variant="secondary" className="ml-auto" onClick={onToggle} aria-expanded={open}>
        Logs <ChevronDown className={cn("size-3.5 transition-transform motion-reduce:transition-none", !open && "-rotate-90")} aria-hidden />
      </Button>
    </div>
  );
}

function runState(r: RunSummary | null): "ok" | "warned" | "failed" | "running" | "none" {
  if (!r) return "none";
  if (r.running) return "running";
  return r.ok ? (r.warnings?.length ? "warned" : "ok") : "failed";
}

/** "2 warnings", for a run with warnings. */
const warningsText = (r: RunSummary | null) => plural(r?.warnings?.length ?? 0, "warning");

function RunChip({ job }: { job: JobStatus }) {
  const r = job.last;
  const state = runState(r);
  const time = r?.finished ? formatStamp(r.finished).split(" ").slice(-1)[0] : r?.started ? formatStamp(r.started).split(" ").slice(-1)[0] : "–";
  return (
    <span className={cn("inline-flex items-center gap-1.5 text-body", state === "failed" ? "text-danger" : "text-ink")}>
      {state === "ok" ? (
        <Check className="size-4 text-success" aria-hidden />
      ) : state === "warned" ? (
        <AlertTriangle className="size-4" aria-hidden />
      ) : state === "failed" ? (
        <X className="size-4" aria-hidden />
      ) : state === "running" ? (
        <Loader2 className="size-4 animate-spin text-link" aria-hidden />
      ) : (
        <span className="size-4 inline-block text-center text-muted-foreground">–</span>
      )}
      <span className={cn(state === "failed" && "font-medium")} title={state === "warned" ? r?.warnings?.join("\n") : undefined}>
        {job.label}
        {state === "failed" ? " failed" : state === "warned" ? `: ${warningsText(r)}` : state === "running" ? " running" : state === "none" ? ": not run yet" : ""}
      </span>
      <span className={cn("font-mono text-mono-small tabular", state === "failed" ? "text-danger" : "text-muted-foreground")}>{time}</span>
      {job.email_failed && state === "ok" ? (
        <span className="text-danger" title={job.email_error ?? undefined}>
          (e-mail failed)
        </span>
      ) : null}
    </span>
  );
}

// ---- runs table --------------------------------------------------------------

/** The columns of Jobs, in its order: Job, Schedule, then the last run. */
const RUN_COLUMNS: Column[] = [
  { key: "job", label: "Job", width: "minmax(0,1.1fr)" },
  { key: "schedule", label: "Schedule", width: "120px" },
  { key: "result", label: "Result", width: "96px" },
  { key: "finished", label: "Finished", width: "120px", mono: true },
  { key: "took", label: "Took", width: "64px", align: "right", mono: true },
  { key: "output", label: "Output", width: "minmax(0,2fr)" },
];

function RunsTable({ jobs }: { jobs: JobStatus[] }) {
  return (
    <Table columns={RUN_COLUMNS}>
      {jobs.map((j) => (
        <RunRow key={j.job} job={j} />
      ))}
    </Table>
  );
}

function RunRow({ job }: { job: JobStatus }) {
  const [logOpen, setLogOpen] = useState(() => runState(job.last) === "failed");
  const r = job.last;
  const state = runState(r);
  return (
    <TableRow
      tint={state === "failed" ? "danger" : undefined}
      cells={{
        job: (
          <>
            <div className="text-row-title font-semibold text-ink">{job.label}</div>
            {r && r.tail.length ? (
              <CollapsibleButton open={logOpen} onToggle={() => setLogOpen((o) => !o)}>
                Log
              </CollapsibleButton>
            ) : null}
          </>
        ),
        schedule: <Scheduled sched={job.schedule} />,
        result: (
          <span className={cn("inline-flex items-center gap-1 text-label", state === "failed" ? "text-danger font-medium" : "text-ink-2")}>
            {state === "ok" ? <Check className="size-3.5 text-success" aria-hidden /> : state === "warned" ? <AlertTriangle className="size-3.5 text-ink" aria-hidden /> : state === "failed" ? <X className="size-3.5" aria-hidden /> : null}
            {state === "ok" ? "OK" : state === "warned" ? warningsText(r) : state === "failed" ? "Failed" : state === "running" ? "Running" : "Not run yet"}
          </span>
        ),
        finished: <span className="text-ink-2">{r?.finished ? formatStamp(r.finished) : r?.started ? `started ${formatStamp(r.started)}` : "–"}</span>,
        took: <span className="text-ink-2">{r?.duration_seconds != null ? duration(r.duration_seconds) : "–"}</span>,
        output: (
          <div className="text-label text-ink-2 md:truncate" title={state === "warned" ? r?.warnings?.join("\n") : (r?.summary ?? r?.error ?? undefined)}>
            {r?.error && state === "failed" ? (
              <span className="text-danger">{r.error}</span>
            ) : state === "warned" && r?.warnings ? (
              r.warnings[0] + (r.warnings.length > 1 ? ` (${plural(r.warnings.length - 1, "more warning")})` : "")
            ) : (
              (r?.summary ?? (job.log_exists ? "" : "Not run yet"))
            )}
          </div>
        ),
      }}
      after={
        logOpen && r ? (
          <div className="mt-2">
            <RunLog job={job.job} />
          </div>
        ) : null
      }
    />
  );
}

/** Runs table "Schedule" column: next run (mono, a time), or why there is none (a phrase, sans). */
function Scheduled({ sched }: { sched: JobStatus["schedule"] }) {
  if (!sched) return <span className="text-label text-muted-foreground">–</span>;
  if (!sched.found) return <span className="text-label text-muted-foreground">{sched.state === "not_found" ? "Not scheduled" : "–"}</span>;
  if (sched.enabled === false)
    return (
      <Link to="/settings" className="text-label text-muted-foreground no-underline hover:text-link hover:underline">
        Switched off
      </Link>
    );
  if (sched.state === "running") return <span className="text-label text-link">Running now</span>;
  return sched.next_run ? <span className="font-mono text-mono-small tabular mono-words text-ink-2">{formatStamp(sched.next_run)}</span> : <span className="text-label text-ink-2">{sched.schedule ?? "–"}</span>;
}

function duration(s: number): string {
  if (s < 90) return `${s} s`;
  const m = Math.round(s / 60);
  return m < 90 ? `${m} min` : `${(s / 3600).toFixed(1)} h`;
}
