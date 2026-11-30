import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { Outcome } from "@/lib/outcomes";

// ---- types (backend services/pool.py, contracts/pool.md) --------------------

export type Fate = Outcome;

export type PoolPaper = {
  title: string;
  journal: string | null;
  feed: string | null;
  feed_name: string | null;
  journal_is_feed?: boolean;
  /** ranked lower but sent to the model anyway; `fate` is then the model's verdict */
  spot_check?: boolean;
  doi: string | null;
  link: string | null;
  abstract: string | null;
  title_only: boolean;
  fate: Fate;
  score: number | null;
  tags: string[];
  relevance: string | null;
  embed_score: number | null;
  best_theme: string | null;
  date: string;
};

export type PoolDay = {
  date: string;
  started: string | null;
  mode: "fetch" | "embeddings" | "model";
  model: string | null;
  embed_model: string | null;
  digest: string | null;
  counts: Partial<Record<Fate, number>> & { fetched: number; spot_check?: number };
  files: string[];
};

export type PoolDayDetail = PoolDay & {
  papers: PoolPaper[];
  feeds: { url: string | null; name: string | null; count: number }[];
  fates: Fate[];
};

export type FeedPapers = {
  url: string;
  days: number;
  since: string;
  papers: PoolPaper[];
  counts: Partial<Record<Fate, number>>;
  runs: number;
};

export type PoolIndex = { days: PoolDay[]; latest: string | null; dir: string | null };

export function usePoolIndex() {
  return useQuery({ queryKey: ["pool"], queryFn: () => api<PoolIndex>("/pool") });
}

export function usePoolDay(date: string | undefined, enabled = true) {
  return useQuery({
    queryKey: ["pool", date],
    queryFn: () => api<PoolDayDetail>(`/pool/${date}`),
    enabled: enabled && Boolean(date),
  });
}

export function useFeedPapers(url: string | null, days = 30) {
  return useQuery({
    queryKey: ["pool-feed", url, days],
    queryFn: () => api<FeedPapers>(`/pool/feed?url=${encodeURIComponent(url ?? "")}&days=${days}`),
    enabled: Boolean(url),
  });
}
