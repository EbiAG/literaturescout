import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { api } from "@/lib/api";

/** The job ids; `scout` is the one job that fetched and digested before 2026-11-18 (old pages, old data). */
export type JobId = "fetch" | "digest" | "papernotes" | "autocommit" | "scout";

/** What each job is called, in the order a paper meets them. */
export const JOB_NAMES: Record<Exclude<JobId, "scout">, string> = { fetch: "Fetch feeds", digest: "Digest", papernotes: "Paper notes", autocommit: "Autocommit" };
export const JOB_ORDER = Object.keys(JOB_NAMES) as Exclude<JobId, "scout">[];

/** Scheduled jobs (backend services/scheduler.py). */
export type ScheduledJob = {
  job: JobId | "email" | "backfill";
  label: string;
  task_name: string;
  found: boolean;
  state: "ready" | "running" | "disabled" | "queued" | "not_found" | "unknown";
  enabled: boolean | null;
  last_run: string | null;
  last_result: number | null;
  last_result_name: string | null;
  last_warnings?: number; // the last run's warnings (last_result 2)
  next_run: string | null;
  schedule: string | null;
  can_toggle: boolean;
  can_run: boolean;
  error: string | null;
  queued?: number | null; // after Run now on the paper notes: items tagged for a note in Zotero
  after?: string | null; // the job this one runs after ("fetch" for the digest)
  waiting?: number | null; // the digest: papers waiting for it
  email_failed?: boolean; // the digest: its last run's e-mail failed (the run itself is OK)
  email_error?: string | null;
  checked?: string | null; // Fetch feeds: the latest hourly check
  set_aside?: number | null; // Fetch feeds: papers the checks set aside for its next run
};

export type JobsOverview = {
  backend: "internal"; // the app runs the jobs itself (the outside-the-app mode went on 2026-11-29)
  jobs: ScheduledJob[];
  fetched: string | null;
  error: string | null;
};

export type JobAction = "enable" | "disable" | "run";

const anyRunning = (d: JobsOverview | undefined) => !!d?.jobs.some((j) => j.state === "running");

/**
 * Reload what shows a run (open logs, Home, Runs and logs) when `sig`, a
 * page's summary of its jobs' runs, changes: a run started or ended, by the
 * schedule or by Run now. Not on the first load.
 */
export function useRunsChanged(sig: string | undefined, also: string[][] = NO_MORE) {
  const qc = useQueryClient();
  const seen = useRef<string | undefined>(undefined);
  useEffect(() => {
    if (sig === undefined) return;
    if (seen.current !== undefined && seen.current !== sig) for (const key of [["runlog"], ...also]) void qc.invalidateQueries({ queryKey: key });
    seen.current = sig;
  }, [sig, qc, also]);
}

const NO_MORE: string[][] = [];
const ALSO_FOR_JOBS = [["status"], ["runs"]];

/** The jobs; asked every 3 s while one runs, so its spinner stops when the run does. */
export function useJobs() {
  const q = useQuery({ queryKey: ["jobs"], queryFn: () => api<JobsOverview>("/jobs"), refetchInterval: (q) => (anyRunning(q.state.data) ? 3_000 : 60_000) });
  useRunsChanged(q.data?.jobs.map((j) => `${j.job} ${j.state} ${j.last_run}`).join("|"), ALSO_FOR_JOBS);
  return q;
}

export function useJobAction() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ job, action, force }: { job: ScheduledJob["job"]; action: JobAction; force?: boolean }) =>
      api<ScheduledJob>(`/jobs/${job}/${action}${force ? "?force=true" : ""}`, { method: "POST" }),
    onSuccess: (updated) => {
      qc.setQueryData<JobsOverview>(["jobs"], (old) => (old ? { ...old, jobs: old.jobs.map((j) => (j.job === updated.job ? updated : j)) } : old));
      void qc.invalidateQueries({ queryKey: ["status"] });
      void qc.invalidateQueries({ queryKey: ["runs"] });
      void qc.invalidateQueries({ queryKey: ["runlog", updated.job] }); // an open log shows the new run
    },
  });
}

export type AppLog = { path: string; exists: boolean; size: number; lines: string[] };

export function useAppLog(enabled: boolean, lines = 200) {
  return useQuery({ queryKey: ["applog", lines], queryFn: () => api<AppLog>(`/log?lines=${lines}`), enabled, refetchInterval: enabled ? 30_000 : false });
}

/** One run in a job's log (`id` is the stamp on its Starting line). */
export type RunRef = { id: string; started: string | null; finished: string | null; ok: boolean; running: boolean; exit_code: number | null; warnings?: number };
export type RunLog = { job: string; label: string; log_file: string; runs: RunRef[]; run: RunRef | null; lines: string[] };

/** One run's whole log; `run` empty is the newest. Refreshed while a run is in progress. */
export function useRunLog(job: string, run: string | null, enabled: boolean) {
  return useQuery({
    queryKey: ["runlog", job, run],
    queryFn: () => api<RunLog>(`/runs/${job}/log${run ? `?run=${encodeURIComponent(run)}` : ""}`),
    enabled,
    placeholderData: (prev) => prev, // keep the picker and the old lines while another run loads
    refetchInterval: (q) => (q.state.data?.run?.running ? 10_000 : false),
  });
}
