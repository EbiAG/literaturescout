/** Thin fetch wrapper for /api. Throws on non-2xx with the server's detail. */

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

/** The message of a request that got no answer at all: the program has stopped (status 0). */
export const NOT_RUNNING = "LiteratureScout is not running.";

export function isNotRunning(e: unknown): boolean {
  return e instanceof ApiError && e.status === 0;
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api${path}`, {
      headers: { Accept: "application/json", ...(init?.body ? { "Content-Type": "application/json" } : {}) },
      ...init,
    });
  } catch {
    throw new ApiError(0, NOT_RUNNING); // the browser's own wording differs ("Failed to fetch", "NetworkError when attempting to fetch resource")
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const j = await res.json();
      detail = j.detail ?? JSON.stringify(j);
    } catch {
      /* keep statusText */
    }
    throw new ApiError(res.status, detail);
  }
  return (await res.json()) as T;
}

export type Health = {
  status: string;
  name: string;
  version: string;
  uptime_seconds: number;
  folder: string | null; // the external notes folder; null = in the app
  folder_exists: boolean;
  config_source: string | null;
  host: string;
  port: number;
  app_log: string;
  app_dir: string;
  /** Settings → General, Control: shown when the launcher runs the server; Uninstall when an entry exists */
  control: boolean;
  installed: boolean;
  jobs_backend: string;
  /** modules: the scout mode and whether paper notes are on (Papers page shown) */
  modules: { scout: "fetch" | "embeddings" | "model"; notes: boolean };
  /** any digest exists (the Digests tab stays for them with Digest off) */
  digests?: boolean;
};

import type { JobId, ScheduledJob } from "@/lib/jobs";

// ---- digests (contracts/digest.md) -----------------------------------------

export type Bucket = "keep" | "maybe";

export type DigestPaper = {
  title: string;
  bucket: Bucket;
  journal: string;
  doi: string | null;
  link: string;
  tags: string[];
  relevance: string;
  abstract: string | null;
  title_only: boolean;
  score: number | null;
  embed_score: number | null;
  /** sidecar (in-app scout): the profile theme the paper fits best, and the fit per theme */
  best_theme: string | null;
  theme_fits: Record<string, number> | null;
  /** the user's name for the feed this paper came from, when known */
  feed_name?: string | null;
  /** `journal` is the feed's RSS title, not a journal (set by the API) */
  journal_is_feed?: boolean;
};

export type DigestSummary = {
  date: string; // YYYY-MM-DD
  keep: number;
  maybe: number;
  title_only: number;
  files: string[];
  /** the in-app scout fetched that day (pool) but wrote no digest (fetch mode) */
  pool_only?: boolean;
  /** ranked by fit only, no model: every paper kept, no Maybe */
  ranked_only?: boolean;
};

export type DigestIndex = {
  days: DigestSummary[]; // newest first
  latest: string | null;
  first: string | null;
};

export type Digest = DigestSummary & {
  papers: DigestPaper[];
  journals: string[];
  tags: string[];
  prev: string | null;
  next: string | null;
  /** digest `Journal` (feed title) -> the user's display name for that feed, when renamed */
  feed_names: Record<string, string>;
  /** paper DOI -> Zotero badges, only for DOIs found in the index */
  zotero: Record<string, ZoteroBadges>;
  /** paper DOI -> note stem in the vault */
  notes: Record<string, string>;
  zotero_state: "ok" | "stale" | "unavailable";
  /** sidecar (in-app scout): which model scored the day, the prefilter summary, whether papers carry scores */
  model: string | null;
  prefilter: { model?: string; pool?: number; kept?: number; cut?: number; cutoff?: number | null; misses?: number; top_n?: number } | null;
  scored: boolean;
  /** ranked by embeddings only, no language model behind the digest */
  ranked_only: boolean;
  /** the day's pool summary when the in-app scout wrote one */
  pool: import("@/lib/pool").PoolDay | null;
};

// ---- zotero / status / runs -------------------------------------------------

export type ZoteroBadges = {
  key: string;
  in_zotero: boolean;
  queued: boolean;
  in_progress: boolean;
  failed: boolean;
  done: boolean;
  tags: string[];
};

export type ZoteroStatus = {
  available: boolean;
  reason: string | null;
  fetched: string | null;
  version: number | null;
  items: number;
  excluded: number;
  counts: { queued: number; in_progress: number; failed: number; done: number };
  refreshing: boolean;
  stale: boolean;
  error: string | null;
  /** where the copy was last read from: the desktop app on this computer, or zotero.org */
  source?: "local" | "web" | null;
  /** Read from Zotero on this computer: whether the desktop app answered when last looked for (null: switch off, or not looked for yet) */
  local_answers?: boolean | null;
  user_id_env: string;
  api_key_env: string;
};

export type RunSummary = {
  job: string;
  job_label: string;
  started: string | null;
  finished: string | null;
  started_raw: string;
  finished_raw: string | null;
  duration_seconds: number | null;
  exit_code: number | null;
  ok: boolean;
  running: boolean;
  summary: string | null;
  error: string | null;
  warnings?: string[]; // an OK run's warnings (exit code 2)
  tail: string[];
};

export type JobStatus = {
  job: JobId;
  label: string;
  log_file: string;
  log_exists: boolean;
  last: RunSummary | null;
  previous: RunSummary | null;
  schedule: ScheduledJob | null; // the scheduler's view of the job
  email_failed?: boolean; // the Digest: its last run's e-mail failed (the run itself is OK)
  email_error?: string | null;
};

export type FeedCell = { url: string; name: string; status: number; ok: boolean };

export type HomeStatus = {
  jobs: JobStatus[];
  any_failed: boolean;
  latest_digest: DigestSummary | null;
  today: string;
  zotero: ZoteroStatus;
  notes_total: number;
  papers_with_note: number;
  notes_without_summary: number;
  feeds: {
    report: { started: string; new_papers: number | null; ok: number; failed: number; note?: string | null } | null;
    cells: FeedCell[];
    ok: number;
    failing: number;
    codes: Record<string, number>;
  };
  /** the newest pool day (in-app scout) */
  pool: import("@/lib/pool").PoolDay | null;
  modules: { scout: "fetch" | "embeddings" | "model"; notes: boolean };
  /** the facts behind Home's setup list */
  setup: SetupStatus | null;
};

export type SetupStatus = {
  ever_ran: boolean;
  welcomed: boolean;
  feeds: number;
  feeds_active: number;
  interests: number;
  llm: { mode: "local" | "api" | "cli"; provider: string; model: string; key_found: boolean | null; tested: boolean };
  embeddings_mode: "off" | "local" | "endpoint";
  embeddings_model: string;
};
