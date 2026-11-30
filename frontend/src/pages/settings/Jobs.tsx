import { AlertTriangle, Check, Loader2 } from "lucide-react";
import { Fragment, type ReactNode, useState } from "react";
import { Button } from "@/components/Button";
import { EmptyState } from "@/components/EmptyState";
import { CollapsibleButton } from "@/components/Collapsible";
import { RunLog } from "@/components/RunLog";
import { Working } from "@/components/Working";
import { Field, ListInput, Row, Switch, SwitchRow } from "@/components/Form";
import { SettingsPage } from "@/components/layout/SectionHeader";
import { type Column, Table, TableRow } from "@/components/layout/Table";
import { SettingsPanel, ValueRow, useEditor } from "@/components/settings/SettingsPanel";
import { ApiError } from "@/lib/api";
import { formatClock, formatStamp, plural } from "@/lib/format";
import { Link, useSearchParams } from "react-router-dom";
import { type JobAction, JOB_NAMES, type ScheduledJob, useJobAction, useJobs } from "@/lib/jobs";
import { useSettings } from "@/lib/settings";
import { useSectionDraft } from "@/lib/settingsForm";
import { cn } from "@/lib/utils";

/** The jobs with run times of their own; the digest runs after each scheduled Fetch feeds. */
const TIMED = ["fetch", "papernotes", "autocommit"] as const;

/** The jobs table (DESIGN.md Layout, rule 5): job, schedule ("After Fetch feeds" on one line,
 *  the next run under it), last run (mono), and Run now + the switch in a fixed last column.
 *  Rows stack below lg, so the table never scrolls sideways in the Settings column. */
const COLS: Column[] = [
  { key: "job", label: "Job", width: "minmax(0,1fr)" },
  { key: "schedule", label: "Schedule", width: "128px" },
  { key: "last", label: "Last run", width: "112px", mono: true },
];

/** A schedule with its times in mono ("Daily 08:00"), the words sans; the same in the table and the read view. */
function ScheduleText({ text }: { text: string }) {
  return (
    <>
      {text.split(/(\d{1,2}:\d{2})/).map((part, i) =>
        i % 2 ? (
          <span key={i} className="font-mono text-mono-small tabular whitespace-nowrap">
            {part}
          </span>
        ) : (
          part
        ),
      )}
    </>
  );
}

export default function JobsPage() {
  const jobs = useJobs();
  return (
    <SettingsPage title="Jobs">
      <JobsSection jobs={jobs} />
      <ScheduleSection />
    </SettingsPage>
  );
}

// ---- today's table ---------------------------------------------------------------

function JobsSection({ jobs }: { jobs: ReturnType<typeof useJobs> }) {
  const d = jobs.data;
  return (
    <section className="space-y-3">
      {jobs.isPending ? (
        <Working>Loading</Working>
      ) : jobs.isError ? (
        <EmptyState title="Could not load the jobs">{(jobs.error as Error).message}</EmptyState>
      ) : d ? (
        <>
          <Table columns={COLS} actions="128px" stackBelow="lg">
            {d.jobs.map((j) => (
              <JobRow key={j.job} job={j} />
            ))}
          </Table>
          <p className="text-label text-muted-foreground max-w-2xl">The jobs run while the app runs, even with the browser closed.</p>
        </>
      ) : null}
    </section>
  );
}

/** The last run had warnings (exit code 2): it did its work. */
const warnedRun = (job: ScheduledJob) => job.last_result === 2 && (job.last_warnings ?? 0) > 0;

/** The last run failed (267009: Task Scheduler's "running"). */
const failedRun = (job: ScheduledJob) => Boolean(job.last_result) && job.last_result !== 267009 && !warnedRun(job);

function JobRow({ job }: { job: ScheduledJob }) {
  const act = useJobAction();
  const [confirm, setConfirm] = useState<"run" | null>(null); // Run now asks first; the switch acts at once
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [emptyQueue, setEmptyQueue] = useState<string | null>(null); // the paper notes: nothing tagged in Zotero (409)
  const [sp] = useSearchParams();
  // a failed last run shows its log, and so does the job named in ?log= (the Papers page's Paper notes log link)
  const [logOpen, setLogOpen] = useState(() => sp.get("log") === job.job || Boolean(job.last_run && failedRun(job)));
  const busy = act.isPending;
  const running = job.state === "running";
  const off = job.enabled === false;
  const digestOff = job.job === "digest" && !job.found; // Digest set to Off in Settings → General
  const moduleOff = !job.found && (job.job === "papernotes" || job.job === "autocommit"); // its switch is off: on General, or on Notes folder (Autocommit)
  const after = job.after ? (JOB_NAMES[job.after as keyof typeof JOB_NAMES] ?? job.after) : null;
  const schedule = job.schedule ?? (after ? `After ${after}` : null);

  const doAction = (action: JobAction, force = false) => {
    setError(null);
    setNote(null);
    setEmptyQueue(null);
    act.mutate(
      { job: job.job, action, force },
      {
        onSuccess: (updated) => {
          if (action === "run" && updated.queued != null) setNote(`Started. ${plural(updated.queued, "paper")} queued in Zotero.`);
        },
        onError: (e) => {
          const conflict = action === "run" && e instanceof ApiError && e.status === 409;
          if (conflict && job.job === "papernotes") setEmptyQueue(e.message);
          else if (conflict) setNote(e.message); // the job, or the one it must not overlap with, is running
          else setError((e as Error).message);
        },
        onSettled: () => setConfirm(null),
      },
    );
  };

  const stateText = !job.found ? (job.state === "unknown" ? "Unknown" : "Not found") : running ? "Running" : off ? "Off" : "On";
  const muted = off || !job.found;

  const jobCell = (
    <>
      <div className={cn("text-row-title font-semibold flex items-center gap-2", digestOff ? "text-muted-foreground" : "text-ink")}>
        {job.label}
        {running ? <Loader2 className="size-3.5 animate-spin text-link" aria-hidden /> : null}
      </div>
      {digestOff || moduleOff ? (
        <div className="text-label text-muted-foreground">
          <Link to={job.job === "autocommit" ? "/settings/notes-folder" : "/settings/general"} className="text-muted-foreground hover:text-link">
            {digestOff ? "The Digest module is off" : "Switched off"}
          </Link>
        </div>
      ) : !job.found && job.error ? (
        <div className="text-label text-muted-foreground">{job.error}</div>
      ) : null}
      {job.found && job.waiting ? <div className="text-label text-muted-foreground tabular">{job.waiting} waiting for the digest</div> : null}
      {job.last_run ? (
        <CollapsibleButton open={logOpen} onToggle={() => setLogOpen((o) => !o)}>
          Log
        </CollapsibleButton>
      ) : null}
    </>
  );

  // the schedule, the next run under it in the grid, after it when the rows stack
  const scheduleCell = (
    <span className={cn("text-label", muted ? "text-muted-foreground" : "text-ink-2")}>
      {/* several run times wrap after their commas, inside the column */}
      <span className="lg:block">{schedule ? <ScheduleText text={schedule} /> : job.found ? "Not scheduled" : ""}</span>
      {job.found && (off || job.next_run) ? (
        <>
          <span className="lg:hidden"> · </span>
          <span className="lg:block text-badge text-muted-foreground whitespace-nowrap">
            {off ? (
              "Switched off"
            ) : (
              <>
                next <span className="font-mono tabular mono-words">{formatStamp(job.next_run!)}</span>
              </>
            )}
          </span>
        </>
      ) : null}
    </span>
  );

  // the time on one line (mono); a result other than OK goes under it in the grid, after it when the rows stack, in sans
  const lastCell = job.last_run ? (
    <span className={cn(failedRun(job) ? "text-danger" : "text-ink-2")}>
      <span className="whitespace-nowrap">
        {formatStamp(job.last_run)}
        {job.last_result === 0 ? <Check className="inline size-3 ml-1 text-success align-[-1px]" aria-label="OK" /> : null}
        {warnedRun(job) ? <AlertTriangle className="inline size-3 ml-1 text-ink align-[-1px]" aria-hidden /> : null}
      </span>
      {job.last_result_name && job.last_result !== 0 ? (
        <>
          <span className="lg:hidden"> · </span>
          <span className="lg:block break-words font-sans text-label">{job.last_result_name}</span>
        </>
      ) : null}
      {job.checked ? (
        <span className="block font-sans text-label text-muted-foreground">
          Last check {formatClock(job.checked)}: {plural(job.set_aside ?? 0, "paper").replace(" ", " ")} set aside.
        </span>
      ) : null}
      {job.email_failed ? (
        <span className="font-sans text-label text-danger" title={job.email_error ?? undefined}>
          {" "}
          (e-mail failed)
        </span>
      ) : null}
    </span>
  ) : (
    <span className="font-sans text-label text-muted-foreground">{job.found ? "Not run yet" : "Not found"}</span>
  );

  const actions = (
    <span className="flex flex-nowrap items-center gap-2">
      {job.can_run ? (
        <Button variant="secondary" disabled={busy || running || off || confirm !== null} onClick={() => setConfirm("run")} title={off ? "Switch the job on first" : running ? "Already running" : undefined}>
          Run now
        </Button>
      ) : null}
      {job.can_toggle ? (
        <Switch on={!off} disabled={busy} label={`${job.label} scheduled`} onChange={() => doAction(off ? "enable" : "disable")} />
      ) : job.found ? (
        <span className="text-label text-muted-foreground">{stateText}</span>
      ) : null}
    </span>
  );

  const below =
    confirm || error || note || emptyQueue || logOpen ? (
      <div className="space-y-2 pt-1">
        {/* Run now asks on a line of its own, so the actions column keeps its width */}
        {confirm ? (
          <div className="flex flex-wrap items-center lg:justify-end gap-2">
            <span className="text-label text-ink-2">{`Run ${job.label} now?`}</span>
            <Button variant="primary" busy={busy} onClick={() => doAction(confirm)}>
              Run
            </Button>
            <Button variant="secondary" disabled={busy} onClick={() => setConfirm(null)}>
              Cancel
            </Button>
          </div>
        ) : null}
        {error ? <p className="text-label text-danger">{error}</p> : null}
        {note ? <p className="text-label text-ink-2">{note}</p> : null}
        {emptyQueue ? (
          <p className="text-label text-ink-2 flex flex-wrap items-center gap-x-2">
            <span>{emptyQueue}</span>
            <Button variant="text" disabled={busy} onClick={() => doAction("run", true)}>
              Run anyway
            </Button>
          </p>
        ) : null}
        {logOpen ? <RunLog job={job.job} history /> : null}
      </div>
    ) : null;

  return (
    <TableRow
      className={cn(!job.found && job.state === "not_found" && "bg-bg")}
      cells={{ job: jobCell, schedule: scheduleCell, last: lastCell }}
      actions={actions}
      after={below}
    />
  );
}

// ---- schedule ------------------------------------------------------------------

/** Run times split on commas or spaces ("08:00, 20:00" or "08:00 20:00"). Any one
 *  character between hours and minutes reads as the colon ("17.00", or "17Ö00" from
 *  a German keyboard), as does none ("1700"); "9:00" becomes "09:00". */
function parseTimes(s: string): string[] {
  return s
    .split(/[,\s]+/)
    .filter(Boolean)
    .map((t) => {
      const m = /^(\d{1,2})\D(\d{2})$/.exec(t) ?? /^(\d{2})(\d{2})$/.exec(t); // not "170" as 01:70
      return m ? `${m[1].padStart(2, "0")}:${m[2]}` : t;
    });
}

function ScheduleSection() {
  const settings = useSettings();
  const form = useSectionDraft("jobs", settings.data?.sections.jobs);
  const editor = useEditor();
  if (!form.draft || !settings.data) return null;
  const d = form.draft;
  const sec = settings.data.sections;
  const digestOn = sec.scout.mode !== "fetch";
  // a job whose module is off: its field greyed, with what to switch on
  const offHint: Partial<Record<(typeof TIMED)[number], ReactNode>> = {
    papernotes: sec.notes.enabled ? undefined : (
      <>
        The Paper notes module is off: switch it on in Settings → <Link to="/settings/general">General</Link>.
      </>
    ),
    autocommit: sec.autocommit.enabled ? undefined : (
      <>
        The Autocommit job is switched off: switch on Schedule the Autocommit job in Settings → <Link to="/settings/notes-folder">Notes folder</Link>.
      </>
    ),
  };

  return (
    <SettingsPanel
      title="Schedule"
      help="Daily run times, one or more per job, for example 08:00, 20:00."
      state={editor.panel("schedule", form)}
      className="max-w-2xl"
      readView={
        <>
          {TIMED.map((k) => (
            <Fragment key={k}>
              {(d.schedule[k] ?? []).length ? (
                <Row label={JOB_NAMES[k]} value={<ScheduleText text={`Daily ${[...(d.schedule[k] ?? [])].sort().join(", ")}`} />} />
              ) : (
                <ValueRow label={JOB_NAMES[k]} value="" empty="Not scheduled" />
              )}
              {k === "fetch" && digestOn ? <ValueRow label={JOB_NAMES.digest} value={`After ${JOB_NAMES.fetch}`} /> : null}
            </Fragment>
          ))}
          <ValueRow label="Catch up missed runs" value={d.catch_up} />
          <ValueRow label="Check busy feeds every hour" value={d.check_hourly ?? true} />
        </>
      }
    >
      {TIMED.map((k) => (
        <div key={k} className={cn(offHint[k] && "opacity-60")} aria-disabled={offHint[k] ? true : undefined}>
          <Field
            label={JOB_NAMES[k]}
            changed={form.isDirty("schedule")}
            help={offHint[k] ?? (k === "fetch" ? (digestOn ? "The digest runs after each of these." : undefined) : k === "papernotes" ? "Add times to clear a backlog faster." : undefined)}
          >
            <ListInput value={d.schedule[k] ?? []} onChange={(v) => form.set("schedule", { ...d.schedule, [k]: v })} parse={parseTimes} mono placeholder="08:00" className="max-w-xs" />
          </Field>
        </div>
      ))}
      <SwitchRow on={d.catch_up} onChange={(v) => form.set("catch_up", v)} label="Catch up missed runs" help="If the computer was off or asleep at a run time, the job runs as soon as the app is running again." />
      <SwitchRow
        on={d.check_hourly ?? true}
        onChange={(v) => form.set("check_hourly", v)}
        label="Check busy feeds every hour"
        help="Checks busy feeds every hour, between runs of Fetch feeds, and sets aside their new papers. Fetch feeds collects them all together at its next run. A feed is busy when it often has many new papers. New feeds are also checked every hour, for their first 7 days."
      />
    </SettingsPanel>
  );
}
