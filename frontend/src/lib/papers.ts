import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";

export type PaperRow = {
  id: string;
  kind: "note" | "queued" | "in_progress" | "failed";
  title: string;
  authors_short: string;
  publisher: string | null;
  year: number | null;
  year_raw: string | null;
  citekey: string | null;
  stem: string | null;
  doi: string | null;
  zotero_key: string | null;
  in_zotero: boolean;
  tags: string[]; // union, for filtering
  zotero_tags: string[]; // the user's own Zotero tags (projects, housekeeping)
  topics: string[]; // Claude's topic tags (what the paper is about)
  collections: string[];
  stars: number;
  /** the model's summary is in the note (false: a note made from the reader's highlights alone) */
  summary: boolean;
  /** the note is an older `_reading` file: Combine notes first */
  reading_file: boolean;
  summary_source: string | null;
  highlights_total: number;
  takeaways: number;
  date: string | null;
  date_label: string;
  failures: number | null;
  queued: boolean;
  in_progress: boolean;
  failed: boolean;
  /** why a note picked on this page was not written */
  reason: string | null;
};

/** Write notes on the Papers page: the Paper notes run for papers picked here. */
export type WriteItem = { key: string; title: string; citekey: string | null; state: "queued" | "in_progress" | "written" | "failed"; reason: string | null; stem: string | null };
export type WriteRun = { started: string; finished: string | null; items: WriteItem[]; rewrite: boolean };
export type WriteState = {
  /** paper notes on, Zotero connected, the app runs the jobs */
  available: boolean;
  reason: string | null;
  /** Paper notes is running, whoever started it */
  running: boolean;
  /** the last run started here since the app started */
  run: WriteRun | null;
  /** Highlights is In the note and on the PDF: the Highlight the PDF box starts ticked */
  pdf_highlights: boolean;
  /** the Highlights setting (zotero.highlights); the Highlight the PDF box shows unless it is Off */
  highlights?: "off" | "note" | "pdf";
};
export type Candidate = { key: string; title: string; authors_short: string; year: number | null; doi: string | null; citekey: string | null };
export type CheckResult = { key: string; ok: boolean; reason: string | null };
export const MAX_PICKS = 10;
export const MINUTES_PER_PAPER = 2;

export type PapersResponse = {
  rows: PaperRow[];
  totals: { notes: number; queued: number; in_progress: number; failed: number; no_summary: number };
  facets: { tags: string[]; collections: string[]; years: string[]; sources: string[] };
  zotero_state: "ok" | "stale" | "unavailable";
  /** papers.* settings: whether ⭐ tags are a rating, and which tag rows to show */
  display: { stars: boolean; tags: "topics" | "both" };
  write: WriteState | null;
};

export type NoteMeta = {
  stem: string;
  citekey: string | null;
  title: string | null;
  doi: string | null;
  zotero_key: string | null;
  tags: string[];
  topics: string[];
  stars: number;
  year: number | null;
  publisher: string | null;
  authors: string[];
  authors_short: string;
  created: string | null;
  summary_source: string | null;
  /** the model's summary is in the note (false: made from the reader's highlights alone) */
  summary: boolean;
  /** an older `<citekey>_reading.md`, until Combine notes merges it */
  reading_file: boolean;
  collections: string[];
  takeaways: string[];
  highlights: Record<string, number>;
  highlights_total: number;
  has_report: boolean;
  has_assessment: boolean;
};

export type NoteResponse = {
  meta: NoteMeta;
  zotero_tags: string[];
  text: string;
  links: Record<string, string | null>;
  open_url: string | null; // Open in, Linked app: the link, filled in
  open_default: boolean; // Open in, Default app: useOpenNote
  zotero_url: string | null;
  /** the paper's Zotero item now (after a merge, the kept one); null when Zotero does not know it */
  zotero_key: string | null;
  doi_url: string | null;
  attachments_base: string;
  /** the file's modification time the text was read at; sent back with an edit so a changed file is never overwritten */
  mtime: number;
  /** the reader's own `## My notes` section (markdown), null when the note has none */
  my_notes: string | null;
  /** notes.allow_write, either mode */
  editable: boolean;
  tags_mode: "topics" | "both";
};

export function usePapers() {
  return useQuery({
    queryKey: ["papers"],
    queryFn: () => api<PapersResponse>("/papers"),
    // every 3 s while Paper notes runs, so the badges follow the run
    refetchInterval: (q) => (q.state.data?.write?.running ? 3_000 : 60_000),
  });
}

export type Candidates = { total: number; items: Candidate[]; collections: string[]; years: string[] };

/** Show No note: the papers of the Zotero library that are not on the list, filtered (the count
 *  on the segment comes from here too, so it follows Search, Collection and Year). */
export function useCandidates(f: { q: string; coll: string; year: string; sort: string }, enabled: boolean) {
  const params = new URLSearchParams({ q: f.q.trim(), coll: f.coll, year: f.year, sort: f.sort });
  return useQuery({
    queryKey: ["papers-candidates", params.toString()],
    queryFn: () => api<Candidates>(`/papers/candidates?${params}`),
    enabled,
    placeholderData: (prev) => prev,
    staleTime: 30_000,
  });
}

/** Rename notes to their citekeys: notes named after a citekey their paper no longer has. */
export type Rename = { stem: string; new: string; title: string; zotero_key: string | null; links: number; images: number; problem: string | null };
/** Links to a paper without a note whose citekey changed in Zotero: [[old]] becomes [[new]]. */
export type Relink = { old: string; new: string; title: string; links: number };
export type RenamePlan = { renames: Rename[]; skipped: Rename[]; relinks: Relink[] };
export type RenameResult = { renamed: number; links: number; images: number; problems: string[]; relinked: number };

export function useRenames() {
  return useQuery({ queryKey: ["papers-renames"], queryFn: () => api<RenamePlan>("/papers/renames"), staleTime: 60_000 });
}

/** Rename the notes (with their links and images). 409 while a job runs. */
export function useApplyRenames() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ stems, relinks }: { stems: string[]; relinks: string[] }) => api<RenameResult>("/papers/renames", { method: "POST", body: JSON.stringify({ stems, relinks }) }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["papers-renames"] });
      void qc.invalidateQueries({ queryKey: ["papers"] });
    },
  });
}

/** Check papers with Zotero before they are picked: the checks the run makes before the model. */
export function useWriteCheck() {
  return useMutation({
    mutationFn: (keys: string[]) => api<CheckResult[]>("/papers/write/check", { method: "POST", body: JSON.stringify({ keys }) }),
  });
}

/** What a run started here does: `rewrite` writes the note of a paper that has one again; `highlights` false keeps the passages off the PDF. */
export type WriteRequest = { keys: string[]; rewrite?: boolean; keep_edits?: boolean; highlights?: boolean };

/** Start Paper notes for the picked papers. 409 says why it cannot start. */
export function useWriteNotes() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (req: WriteRequest) => api<WriteState>("/papers/write", { method: "POST", body: JSON.stringify(req) }),
    onSuccess: (state) => {
      qc.setQueryData(["papers-write"], state);
      void qc.invalidateQueries({ queryKey: ["papers"] });
      void qc.invalidateQueries({ queryKey: ["papers-candidates"] });
    },
  });
}

/** Whether notes can be written from the app now, and the last run started here (the note page's Rewrite note). Every 3 s while Paper notes runs. */
export function useWriteState(enabled = true) {
  return useQuery({
    queryKey: ["papers-write"],
    queryFn: () => api<WriteState>("/papers/write"),
    enabled,
    refetchInterval: (q) => (q.state.data?.running ? 3_000 : 60_000),
  });
}

export function useNote(stem: string | undefined) {
  return useQuery({
    queryKey: ["note", stem],
    queryFn: () => api<NoteResponse>(`/papers/${encodeURIComponent(stem!)}`),
    enabled: Boolean(stem),
  });
}

/** Edit the Key takeaways bullets, the topics or the My notes section of a note. 409 = the file changed on disk. */
export function useNoteEdit(stem: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ kind, bullets, topics, text, mtime }: { kind: "takeaways" | "topics" | "mynotes"; bullets?: string[]; topics?: string[]; text?: string; mtime: number }) =>
      api<NoteResponse>(`/papers/${encodeURIComponent(stem)}/${kind}`, {
        method: "PUT",
        body: JSON.stringify(kind === "takeaways" ? { bullets, mtime } : kind === "topics" ? { topics, mtime } : { text, mtime }),
      }),
    onSuccess: (data) => {
      qc.setQueryData(["note", stem], data);
      void qc.invalidateQueries({ queryKey: ["papers"] });
    },
  });
}

/** Download URL for an export (plain anchors, so the browser saves the file). */
export function exportNotesUrl(stems: string[], flavour: "obsidian" | "plain" | "html" | "keys"): string {
  return `/api/export/notes?stems=${encodeURIComponent(stems.join(","))}&flavour=${flavour}`;
}
export function exportDigestsUrl(format: "csv" | "md", from?: string, to?: string): string {
  const q = new URLSearchParams({ format });
  if (from) q.set("from", from);
  if (to) q.set("to", to);
  return `/api/export/digests?${q}`;
}

/** Open in, Default app: the server opens the note with the system's app for .md files (on the computer that runs the app). */
export function useOpenNote() {
  return useMutation({ mutationFn: (stem: string) => api<{ ok: boolean }>(`/papers/${encodeURIComponent(stem)}/open`, { method: "POST" }) });
}

/** The app a Linked app link opens, by its scheme ("obsidian://..." is Obsidian); null when unknown. */
const LINK_APPS: Record<string, string> = { obsidian: "Obsidian", vscode: "VS Code", vscodium: "VSCodium", logseq: "Logseq", zettlr: "Zettlr", typora: "Typora", marktext: "MarkText", notion: "Notion" };
export function linkedAppName(url: string): string | null {
  const scheme = url.split(":", 1)[0].toLowerCase();
  return LINK_APPS[scheme] ?? null;
}
