import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";

/** Settings pages (backend api/settings.py). */

export type FeedsSettings = { backups_keep: number };
export type ScoutSettings = {
  mode: "fetch" | "embeddings" | "model";
  pool_days: number;
  rubric: string; // own instructions (Settings → Interests); "" = made from the interests
  rubric_file: string; // config file only; its text moves into `rubric` at start
  instructions?: "interests" | "own"; // sent with a save from Interests, never stored
  prompt: string; // the scoring instruction template, the user's own; "" = the default
  prompt_file: string; // config file only
  starting_tags: string[]; // tags for the first screened digests (Settings → Interests); the digests' own tags win once there are any
  contact_email: string;
  lookup_timeout: number;
  lookup_skip_after: number;
};
export type LLMSettings = {
  mode: "local" | "api" | "cli";
  base_url: string;
  model: string;
  api_key_env: string;
  json_mode: "auto" | "schema" | "prompt";
  temperature: number;
  command: "claude" | "codex" | "gemini" | "custom";
  cli_model: string;
  cli_template: string[];
  scoring_model: string; // Model for the digest; "" = the model above (a model for notes went on 2026-11-29)
  context_tokens: number;
  timeout_seconds: number;
};
export type Theme = { name: string; text: string; weight: number };

/** An interest's priority (I10): the ranking weight, shown as High, Normal or Low. */
export type Priority = "high" | "normal" | "low";
export const PRIORITY_WEIGHT: Record<Priority, number> = { high: 1.15, normal: 1, low: 0.85 };
export const PRIORITY_LABEL: Record<Priority, string> = { high: "High", normal: "Normal", low: "Low" };
/** The priority nearest to a weight (an install may have another weight, such as 0.7). */
export function priorityOf(weight: number): Priority {
  const w = Number.isFinite(weight) ? weight : 1;
  return (Object.keys(PRIORITY_WEIGHT) as Priority[]).reduce((best, p) => (Math.abs(PRIORITY_WEIGHT[p] - w) < Math.abs(PRIORITY_WEIGHT[best] - w) ? p : best), "normal");
}
export type EmbeddingsSettings = {
  mode: "off" | "local" | "endpoint";
  model: string;
  device: "auto" | "cpu" | "cuda";
  base_url: string;
  api_key_env: string;
  timeout_seconds: number;
  batch_size: number;
  top_n: number;
  audit_sample: number;
  protect_title_only: boolean;
  preset: string;
  themes: Theme[];
};
export type JobsSettings = {
  backend: string; // always the app's own scheduler ("none" went on 2026-11-29)
  scout: string;
  papernotes: string;
  autocommit: string;
  app: string;
  schedule: Record<string, string[]>;
  catch_up: boolean;
  check_hourly: boolean;
};

export type ZoteroSettings = {
  user_id_env: string;
  api_key_env: string;
  refresh_minutes: number;
  tag_queue: string;
  tag_claimed: string;
  tag_done: string;
  tag_failed: string;
  highlight_tag: string;
  excluded_collections: string[];
  local_api: boolean;
  write_tags: boolean; // Move the workflow tags
  /** Highlights: off (no Highlights section), note (in the note), pdf (in the note and on the PDF in Zotero).
   *  Before 2026-11-29 two switches, notes.highlights and zotero.write_highlights (the backend reads them). */
  highlights: "off" | "note" | "pdf";
};
export type NotesSettings = {
  enabled: boolean;
  max_per_run: number;
  max_fails: number;
  max_paper_tokens: number;
  open_in: "" | "none" | "default" | "link"; // "" = link with a folder of your own, else none
  open_link: string; // the Linked app pattern ({file}, {path}, {folder}); "" = the Obsidian one
  allow_write: boolean;
  prompt: string; // the note instruction template, the user's own; "" = the default
  prompt_file: string; // config file only
};

export type EmailSettings = {
  enabled: boolean;
  provider: "gmail" | "outlook" | "smtp";
  host: string;
  port: number;
  security: "ssl" | "starttls" | "none";
  username: string;
  from_address: string; // config file only: not on the page (E12)
  password_env: string;
  recipients: string[];
  daily: boolean; // before 2026-11-29 a second switch; Send e-mails (`enabled`) alone decides now
};
/** Where the notes and digests live (changed only through useNotesFolderApply, which moves the files). */
export type FoldersSettings = { path: string | null; notes: string; digests: string; lists_in_digests: boolean };
export type PapersSettings = { stars: boolean; tags: "topics" | "both"; hidden_zotero_tags: string[] };
export type TagsSettings = { merge_prompt: string; merge_prompt_file: string };
export type AutocommitSettings = { enabled: boolean; repo: string; paths: string[]; branch: string; push: boolean; remote: string; message_prefix: string };

export type Sections = {
  feeds: FeedsSettings;
  scout: ScoutSettings;
  llm: LLMSettings;
  embeddings: EmbeddingsSettings;
  jobs: JobsSettings;
  zotero: ZoteroSettings;
  notes: NotesSettings;
  email: EmailSettings;
  autocommit: AutocommitSettings;
  papers: PapersSettings;
  tags: TagsSettings;
  folders: FoldersSettings;
};
export type SectionName = keyof Sections;

export type SettingsResponse = {
  sections: Sections;
  overrides: Record<SectionName, string[]>; // keys the overlay sets (saved in the app)
  from_file: Record<SectionName, string[]>; // keys the config file sets (not shown; About says the rule)
  editable: Record<SectionName, string[] | null>;
  config_file: string | null;
  overlay_file: string;
  readonly: {
    paths: Record<string, string | null>;
    server: { host: string; port: number; poll_seconds: number };
    folders: FoldersSettings;
    zotero: Record<string, unknown>;
    jobs_backend: string;
    logs: Record<string, string>;
  };
};

/**
 * When a job runs, for the help under its switch. The backend gives Paper notes
 * (09:00) and Autocommit (21:00) a time when they are switched on with none of
 * their own (api/settings.py DEFAULT_TIMES); with another scheduler, nothing is said.
 */
export function runTimeText(times: string[] | undefined, backend: string, defaultTime: string): string {
  if (backend !== "internal") return "";
  if (!times) return `The job runs daily at ${defaultTime} unless you change the time in Settings → Jobs.`;
  if (times.length) return `The job runs daily at ${[...times].sort().join(", ")}; change it in Settings → Jobs.`;
  return "The job has no run time: add one in Settings → Jobs.";
}

export function useSettings() {
  return useQuery({ queryKey: ["settings"], queryFn: () => api<SettingsResponse>("/settings") });
}

export type PromptInfo = { source: "default" | "custom" | "file"; text: string; default: string; placeholders: string[]; diff: string; changed_lines: number; fixed: string };
export type PromptsResponse = { scoring: PromptInfo; notes: PromptInfo; tags: PromptInfo };

export function usePrompts() {
  return useQuery({ queryKey: ["settings", "prompts"], queryFn: () => api<PromptsResponse>("/settings/prompts") });
}

export function usePromptPreview() {
  return useMutation({
    mutationFn: (body: { kind: "scoring" | "notes" | "tags"; text?: string }) => api<{ text: string; system: string; n: number }>("/settings/prompts/preview", { method: "POST", body: JSON.stringify(body) }),
  });
}

export function useScoutRubric() {
  return useQuery({ queryKey: ["scout-rubric"], queryFn: () => api<{ text: string; source: "custom" | "file" | "themes" | "generic"; from_interests: string; digest_tags: string[] }>("/settings/scout/rubric") });
}

export function useUpdateSection<K extends SectionName>(section: K) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (patch: Partial<Sections[K]>) => api<Sections[K]>(`/settings/${section}`, { method: "PUT", body: JSON.stringify(patch) }),
    onSuccess: (data) => {
      qc.setQueryData<SettingsResponse>(["settings"], (old) => (old ? { ...old, sections: { ...old.sections, [section]: data } } : old));
      void qc.invalidateQueries({ queryKey: ["settings"] });
      void qc.invalidateQueries({ queryKey: ["jobs"] });
      void qc.invalidateQueries({ queryKey: ["health"] });
      void qc.invalidateQueries({ queryKey: ["status"] });
      void qc.invalidateQueries({ queryKey: ["feeds"] });
      void qc.invalidateQueries({ queryKey: ["scout-rubric"] });
    },
  });
}

export function useResetSection<K extends SectionName>(section: K) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (keys?: string[]) => api<Sections[K]>(`/settings/${section}${keys?.length ? `?keys=${keys.join(",")}` : ""}`, { method: "DELETE" }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["settings"] }),
  });
}

// ---- language model ---------------------------------------------------------

export type LLMOptions = {
  presets: Record<string, { mode: string; base_url: string; model: string; name: string }>;
  cli_commands: Record<string, { template: string[]; models: string[]; name: string }>;
  modes: string[];
  json_modes: string[];
};
export type LLMTestResult = {
  ok: boolean;
  label: string;
  reply: string | null;
  model: string | null;
  seconds: number | null;
  prompt_tokens: number | null;
  completion_tokens: number | null;
  error: string | null;
};
export type KeyStatus = { found: boolean; source: "env" | "store" | ""; env_name: string; provider: string; description: string; store_available: boolean };

export function useLLMOptions() {
  return useQuery({ queryKey: ["settings", "llm", "options"], queryFn: () => api<LLMOptions>("/settings/llm/options"), staleTime: Infinity });
}
export function useLLMTest() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (overrides: Partial<LLMSettings>) => api<LLMTestResult>("/settings/llm/test", { method: "POST", body: JSON.stringify(overrides) }),
    onSuccess: (r) => {
      if (r.ok) void qc.invalidateQueries({ queryKey: ["status"] }); // Home ticks the model once it has answered
    },
  });
}
export function useLLMModels() {
  return useMutation({
    mutationFn: (overrides: Partial<LLMSettings>) => api<{ ok: boolean; label: string; models: string[]; error?: string }>("/settings/llm/models", { method: "POST", body: JSON.stringify(overrides) }),
  });
}
export function useKeyStatus(provider: string | undefined, envName: string | undefined) {
  const q = new URLSearchParams();
  if (provider) q.set("provider", provider);
  if (envName) q.set("api_key_env", envName);
  // an empty provider (no server address yet) asks nothing: the server would answer for the language model's provider
  return useQuery({ queryKey: ["settings", "llm", "key", provider, envName], queryFn: () => api<KeyStatus>(`/settings/llm/key?${q}`), enabled: provider !== "" });
}
export function useSetKey() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ key, provider }: { key: string; provider?: string }) => api<KeyStatus>("/settings/llm/key", { method: "PUT", body: JSON.stringify({ key, provider }) }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["settings", "llm", "key"] }),
  });
}
export function useRemoveKey() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (provider?: string) => api<KeyStatus>(`/settings/llm/key${provider ? `?provider=${encodeURIComponent(provider)}` : ""}`, { method: "DELETE" }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["settings", "llm", "key"] }),
  });
}

// ---- embeddings -------------------------------------------------------------

export type CatalogueEntry = { repo_id: string; size_mb: number; dim: number; vram_gb: number; note: string; installed: boolean };
export type EmbeddingsOptions = {
  catalogue: CatalogueEntry[];
  installed: { repo_id: string; size_mb: number; curated: boolean }[];
  local_available: boolean;
  models_dir: string;
  interest_examples: { field: string; name: string; text: string }[];
  modes: string[];
  presets: Record<string, { mode: "local" | "api"; base_url: string; model: string; name: string }>;
  stored_days: string[];
};
export type EmbedTestResult = { ok: boolean; label: string; dim: number | null; seconds: number | null; similarity_ants: number | null; similarity_cake: number | null; error: string | null };
export type DownloadState = { repo_id: string | null; running: boolean; done: boolean; error: string | null; lines: string[]; started: string | null };
export type PreviewRow = {
  title: string;
  journal: string;
  doi: string | null;
  title_only: boolean;
  score: number;
  best_theme: string;
  fits: Record<string, number>;
  kept: boolean;
  protected: boolean;
  near_miss: boolean;
};
export type Preview = {
  date: string;
  stored_model: string | null;
  embedder: string;
  model_mismatch: boolean;
  pool: number;
  top_n: number;
  kept: number;
  cut: number;
  cutoff: number | null;
  themes: { name: string; weight: number }[];
  rows: PreviewRow[];
  histogram: { from: number; to: number; count: number; kept: number }[];
  scatter: { points: { title: string; embed_score: number; score: number; bucket: string }[]; misses: number | null; audit?: { title: string; embed_score: number; llm_score: number | null; would_keep: boolean }[]; model?: string };
};

export function useEmbeddingsOptions() {
  return useQuery({ queryKey: ["settings", "embeddings", "options"], queryFn: () => api<EmbeddingsOptions>("/settings/embeddings/options") });
}
export function useEmbedTest() {
  return useMutation({ mutationFn: (overrides: Partial<EmbeddingsSettings>) => api<EmbedTestResult>("/settings/embeddings/test", { method: "POST", body: JSON.stringify(overrides) }) });
}
export function useDownloadStatus(poll: boolean) {
  return useQuery({ queryKey: ["settings", "embeddings", "download"], queryFn: () => api<DownloadState>("/settings/embeddings/download"), refetchInterval: poll ? 1500 : false });
}
export function useStartDownload() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (repo_id: string) => api<DownloadState>("/settings/embeddings/download", { method: "POST", body: JSON.stringify({ repo_id }) }),
    onSuccess: (data) => qc.setQueryData(["settings", "embeddings", "download"], data),
  });
}
export function useRemoveModel() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (repo_id: string) => api<{ removed: boolean }>(`/settings/embeddings/models/${repo_id}`, { method: "DELETE" }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["settings", "embeddings", "options"] }),
  });
}
export function usePreview() {
  return useMutation({
    mutationFn: (body: { themes?: Theme[]; top_n?: number; date?: string; overrides?: Partial<EmbeddingsSettings> }) =>
      api<Preview>("/settings/embeddings/preview", { method: "POST", body: JSON.stringify(body) }),
  });
}

// ---- e-mail, autocommit, credential store ---------------------------------------

export type EmailOptions = {
  presets: Record<string, { host?: string; port?: number; security?: "ssl" | "starttls" | "none" }>;
  missing: string[];
  password: { found: boolean; source: string; env_name: string; provider: string; description: string };
};
export type EmailPreviewResult = { kind: string; subject: string; text: string; html: string; summary: string; n_files: number; start: string; end: string; keep: number; maybe: number };

export function useEmailOptions() {
  return useQuery({ queryKey: ["settings", "email", "options"], queryFn: () => api<EmailOptions>("/settings/email/options") });
}
export function useEmailTest() {
  return useMutation({ mutationFn: (overrides: Partial<EmailSettings>) => api<{ ok: boolean; to?: string[]; error?: string }>("/settings/email/test", { method: "POST", body: JSON.stringify(overrides) }) });
}
/** Send the latest digest: its mail now, with the saved settings. */
export function useEmailSendLatest() {
  return useMutation({ mutationFn: () => api<{ sent: boolean; recipients: number; day: string }>("/settings/email/send-latest", { method: "POST" }) });
}
export function useEmailPreview() {
  return useMutation({ mutationFn: (days: number) => api<EmailPreviewResult>(`/settings/email/preview?days=${days}`) });
}
export function useAutocommitStatus() {
  return useQuery({ queryKey: ["settings", "autocommit", "status"], queryFn: () => api<{ git: string | null; enabled: boolean; repo?: string; paths?: string[]; error?: string }>("/settings/autocommit/status") });
}
export function useAutocommitDryRun() {
  return useMutation({ mutationFn: () => api<{ status: string; repo: string | null; paths: string[] | null; lines: string[] }>("/settings/autocommit/dry-run", { method: "POST" }) });
}

/** A secret in the OS credential store for any provider id ("email:me@example.org"). Values never come back. */
export function useKeyStore(provider: string, envName: string) {
  const qc = useQueryClient();
  const key = ["settings", "keys", provider, envName];
  const path = `/settings/keys/${encodeURIComponent(provider)}?env=${encodeURIComponent(envName)}`;
  const status = useQuery({ queryKey: key, queryFn: () => api<KeyStatus>(path), enabled: provider.length > 0 });
  const invalidate = () => {
    void qc.invalidateQueries({ queryKey: key });
    void qc.invalidateQueries({ queryKey: ["settings", "email", "options"] });
    void qc.invalidateQueries({ queryKey: ["zotero"] });
    void qc.invalidateQueries({ queryKey: ["status"] });
    void qc.invalidateQueries({ queryKey: ["digest"] });
  };
  const set = useMutation({ mutationFn: (value: string) => api<KeyStatus>(path, { method: "PUT", body: JSON.stringify({ key: value }) }), onSuccess: invalidate });
  const remove = useMutation({ mutationFn: () => api<KeyStatus>(path, { method: "DELETE" }), onSuccess: invalidate });
  return { status, set, remove };
}


// ---- Settings → Notes folder ----------------------------------------------------------
export type NotesFolderRequest = { path: string | null; notes: string; digests: string; move: boolean };
export type NotesFolderPart = { what: "notes" | "digests"; old: string; new: string; files: number; new_files: number; changes: boolean };
export type NotesFolderPlan = { changes: boolean; move: boolean; problems: string[]; folder: string | null; parts: NotesFolderPart[]; lists_to_app: boolean };

/** What a change would do (file counts, problems); touches nothing. */
export function useNotesFolderCheck() {
  return useMutation({ mutationFn: (body: NotesFolderRequest) => api<NotesFolderPlan>("/settings/notes-folder/check", { method: "POST", body: JSON.stringify(body) }) });
}

/** Moves (or points at) the folders, stores them and restarts the app. */
export function useNotesFolderApply() {
  return useMutation({
    mutationFn: (body: NotesFolderRequest) => api<NotesFolderPlan & { ok: boolean; restarting: boolean; notes: string[] }>("/settings/notes-folder", { method: "POST", body: JSON.stringify(body) }),
  });
}


export type WelcomeChoice = { digest: ScoutSettings["mode"]; notes: boolean };

/** The first-open welcome's answer: switches the parts on like Settings → General, and the welcome is not shown again. */
export function useWelcome() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (choice: WelcomeChoice) => api<WelcomeChoice>("/settings/welcome", { method: "POST", body: JSON.stringify(choice) }),
    onSuccess: () => void qc.invalidateQueries(),
  });
}
