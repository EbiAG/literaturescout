import { AlertTriangle } from "lucide-react";
import { useState } from "react";
import { Select } from "@/components/Form";
import { Working } from "@/components/Working";
import { formatStamp, plural } from "@/lib/format";
import { type RunRef, useRunLog } from "@/lib/jobs";
import { cn } from "@/lib/utils";

/** A job's log line that reads as a failure. "failed" as a word, not the
 *  `note-failed` tag the notes job removes on success. */
export function isErrorLine(ln: string): boolean {
  return /error|exception|traceback|\[!\]|\[fail\]|(?<![\w-])failed/i.test(ln) && !/^\s*File /.test(ln) && !isWarningLine(ln);
}

const WARNING = /^(\s*)\[warning\] /;

/** A warning the job listed at the end of its run (exit code 2): the triangle, not the danger colour. */
export function isWarningLine(ln: string): boolean {
  return WARNING.test(ln);
}

function LogLine({ ln }: { ln: string }) {
  const m = ln.match(WARNING);
  if (!m) return <>{ln}</>;
  return (
    <>
      {m[1]}
      <AlertTriangle className="inline size-3.5 mr-[1ch] align-[-2px] text-ink" aria-label="Warning" />
      {ln.slice(m[0].length)}
    </>
  );
}

/** The one look for log text (job runs on Home and Jobs, the app log on About):
 *  error lines in the danger colour, long lines wrapped (indents kept), scrolls past ~28 rem. */
export function LogBox({ lines, isError = isErrorLine, className }: { lines: string[]; isError?: (ln: string) => boolean; className?: string }) {
  return (
    <pre className={cn("m-0 rounded-md bg-bg px-3.5 py-3 font-mono text-log text-ink-2 overflow-y-auto whitespace-pre-wrap break-words max-h-[28rem]", className)}>
      {lines.map((ln, i) => (
        <span key={i} className={cn("block pl-[4ch] -indent-[4ch]", isError(ln) && "text-danger")}>
          <LogLine ln={ln} />
        </span>
      ))}
    </pre>
  );
}

function runLabel(r: RunRef): string {
  const when = r.started ? formatStamp(r.started) : r.id;
  const result = r.running ? "Running" : r.ok ? (r.warnings ? plural(r.warnings, "warning") : "OK") : r.exit_code == null ? "Did not finish" : `Failed (${r.exit_code})`;
  return `${when} · ${result}`;
}

/**
 * One run of a job, whole, fetched when shown. Home shows the newest run;
 * Jobs (`history`) adds a picker for the earlier runs still in the log file.
 */
export function RunLog({ job, history = false }: { job: string; history?: boolean }) {
  const [run, setRun] = useState<string | null>(null);
  const log = useRunLog(job, run, true);

  if (log.isPending) return <Working>Loading</Working>;
  if (log.isError) return <p className="text-label text-danger">{(log.error as Error).message}</p>;
  const d = log.data;
  if (!d.run) return <p className="text-label text-muted-foreground">Not run yet.</p>;

  return (
    <div className="space-y-2">
      {history && d.runs.length > 1 ? (
        <Select
          aria-label={`${d.label}: run to show`}
          value={d.run.id}
          onChange={setRun}
          options={d.runs.map((r) => ({ value: r.id, label: runLabel(r) }))}
          className="w-auto max-w-full"
        />
      ) : null}
      {d.lines.length ? <LogBox lines={d.lines} /> : <p className="text-label text-muted-foreground">Nothing logged in this run.</p>}
    </div>
  );
}
