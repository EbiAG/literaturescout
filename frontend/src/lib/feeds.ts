import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { formatClock } from "@/lib/format";

// ---- types (backend services/feeds.py) -------------------------------------

export type FeedRow = {
  url: string;
  name: string;
  name_source: "user" | "feed" | "url";
  section: string;
  paused: boolean;
  in_report: boolean;
  ok: boolean | null;
  status: number | null;
  error: string | null;
  entries: number | null;
  new: number | null;
  seconds: number | null;
  last_ok: string | null;
  missing_at?: string | null; // none of its papers known at a check or the latest run: some may have dropped off
  missing_entries?: number | null;
  missing_where?: "run" | "check" | null;
  hourly?: "new" | "busy" | null; // the hourly checks read it
};

export type FeedSection = { name: string; feeds: FeedRow[]; failing: number; paused: number };

export type ReportSummary = {
  started: string;
  finished: string | null;
  new_papers: number | null;
  ok: number;
  failed: number;
  digest: string | null;
  keep: number | null;
  maybe: number | null;
};

export type FeedsOverview = {
  sections: FeedSection[];
  section_names: string[];
  totals: { feeds: number; active?: number; paused?: number; ok?: number; failing?: number; no_report?: number; missing?: number };
  report: ReportSummary | null;
  writable: boolean;
  path: string | null;
};

export type HistoryEntry = {
  at: string;
  action: string;
  url?: string;
  section?: string;
  name?: string;
  backup?: string; // the list before this change
  detail?: string;
  version?: string; // the backup holding the list after this change; none for the newest (the current list)
};
export type BackupInfo = { name: string; at: string; size: number };
export type FeedsHistory = { entries: HistoryEntry[]; backups: BackupInfo[] };

export type TestFetchResult = {
  url: string;
  ok: boolean;
  status: number;
  title: string | null;
  entries: number;
  newest: string | null;
  sample_titles: string[];
  error: string | null;
  seconds: number;
};

// ---- queries ---------------------------------------------------------------

export function useFeeds() {
  return useQuery({ queryKey: ["feeds"], queryFn: () => api<FeedsOverview>("/feeds") });
}

export function useFeedsHistory(enabled: boolean) {
  return useQuery({ queryKey: ["feeds", "history"], queryFn: () => api<FeedsHistory>("/feeds/history"), enabled });
}

/** Every edit returns the fresh overview; it is written straight into the cache. */
export function useFeedEdit<TBody>(path: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: TBody) => api<FeedsOverview>(path, { method: "POST", body: JSON.stringify(body) }),
    onSuccess: (data) => {
      qc.setQueryData(["feeds"], data);
      void qc.invalidateQueries({ queryKey: ["feeds", "history"] });
    },
  });
}

const CROSSREF_FEED = /^https?:\/\/api\.crossref\.org\/journals\/(\d{4}-?\d{3}[\dXx])\/works\/?$/i;

/** The ISSN of a journal followed through Crossref (a Crossref feed), else null. */
export function crossrefIssn(url: string): string | null {
  const m = url.match(CROSSREF_FEED);
  return m ? m[1].toUpperCase() : null;
}

/** How a feed's address is shown: "Crossref, ISSN 1545-2069", or the address without https:// and www. */
export function feedAddress(url: string): string {
  const issn = crossrefIssn(url);
  return issn ? `Crossref, ISSN ${issn}` : url.replace(/^https?:\/\/(www\.)?/, "");
}

export type FeedCandidate = {
  url: string;
  source: "direct" | "link" | "anchor" | "template" | "guess" | "crossref";
  label: string | null;
  test: TestFetchResult | null;
};

export type DiscoveryResult = {
  input: string;
  url: string;
  kind: "feed" | "page" | "blocked" | "error" | "issn";
  status: number;
  page_title: string | null;
  issns: string[];
  candidates: FeedCandidate[];
  note: string | null;
  seconds: number;
};

export function useDiscover() {
  return useMutation({
    mutationFn: (url: string) => api<DiscoveryResult>("/feeds/discover", { method: "POST", body: JSON.stringify({ url }) }),
  });
}

export function useTestFetch() {
  return useMutation({
    mutationFn: (url: string) => api<TestFetchResult>("/feeds/test", { method: "POST", body: JSON.stringify({ url }) }),
  });
}

/** The line under a feed that may be missing papers: none of its papers had been collected before. */
export function missingLine(f: FeedRow): string | null {
  if (!f.missing_at) return null;
  const at = formatClock(f.missing_at);
  const when = f.missing_where === "run" ? `At the ${at} run of Fetch feeds` : `At the ${at} check`;
  return `${when}, none of its ${f.missing_entries ?? 0} papers had been collected before. Older papers may have dropped off the feed first.`;
}

/** The hover text of a feed's Checked every hour label. */
export const HOURLY_WHY: Record<"new" | "busy", string> = {
  new: "New feed: checked every hour for its first 7 days.",
  busy: "Busy feed: on most of the last 7 days, half or more of its papers were new.",
};
