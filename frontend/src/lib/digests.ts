import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type Digest, type DigestIndex } from "@/lib/api";
import type { Fate } from "@/lib/pool";

export function useDigestIndex() {
  return useQuery({ queryKey: ["digests"], queryFn: () => api<DigestIndex>("/digests") });
}

export function useDigest(date: string | undefined) {
  return useQuery({
    queryKey: ["digest", date],
    queryFn: () => api<Digest>(`/digests/${date}`),
    enabled: Boolean(date),
  });
}

export function useLatestDigest(enabled = true) {
  return useQuery({
    queryKey: ["digest", "latest"],
    queryFn: () => api<Digest>("/digests/latest"),
    enabled,
  });
}

// ---- the digest map (backend services/day_embed.py) ----------------

export type MapStatus = "ready" | "embedding" | "none" | "stale" | "off" | "error" | "no_pool";

export type MapTheme = { name: string; weight: number };

export type MapPaper = {
  index: number;
  title: string;
  journal: string | null;
  feed_name: string | null;
  doi: string | null;
  link: string | null;
  fate: Fate;
  spot_check?: boolean;
  score: number | null;
  tags: string[];
  relevance: string | null;
  title_only: boolean;
  best_theme: string | null;
  embed_score: number | null;
  /** unweighted cosine per theme, in theme order */
  fits: number[];
};

export type MapResponse = {
  day: string;
  status: MapStatus;
  done: number;
  total: number;
  message: string | null;
  model: string | null;
  embedded_at: string | null;
  refit_at: string | null;
  themes: MapTheme[];
  papers: MapPaper[];
  counts: Partial<Record<Fate, number>>;
};

/** Polls every 1.5 s while the day is being embedded. */
export function useDigestMap(date: string, enabled = true) {
  return useQuery({
    queryKey: ["digest-map", date],
    queryFn: () => api<MapResponse>(`/digests/${date}/map`),
    enabled,
    refetchInterval: (query) => (query.state.data?.status === "embedding" ? 1500 : false),
  });
}

export function useStartEmbed() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (date: string) => api<MapResponse>(`/digests/${date}/embed`, { method: "POST" }),
    onSuccess: (data, date) => {
      qc.setQueryData(["digest-map", date], data);
    },
  });
}

// ---- across days (GET /api/digests/map) ----------------------

export type RangeStatus = "ready" | "missing" | "stale" | "embedding";
export type Group = "keep" | "maybe" | "drop" | "cut" | "other";

export type RangeDay = {
  day: string;
  status: RangeStatus;
  counts: Partial<Record<Fate, number>>;
  /** group -> median of the papers' best (unweighted) fit, ready days only */
  median_best: Partial<Record<Group, number>>;
  message: string | null;
};

export type RangePaper = {
  day: string;
  index: number;
  title: string;
  fate: Fate;
  spot_check?: boolean;
  score: number | null;
  journal: string | null;
  feed_name: string | null;
  doi: string | null;
  link: string | null;
  tags: string[];
  relevance: string | null;
  title_only: boolean;
  best_theme: string | null;
  fits: number[];
};

export type RangeMapResponse = {
  start: string;
  end: string;
  status: "ready" | "off";
  message: string | null;
  model: string | null;
  themes: MapTheme[];
  days: RangeDay[];
  papers: RangePaper[];
  /** days with a pool whose store is missing or stale */
  unmapped: number;
};

/** `fates` is a comma list or "all"; polls every 3 s while a day of the range is being embedded. */
export function useRangeMap(start: string, end: string, fates: string, papers = true, enabled = true) {
  const qs = new URLSearchParams({ start, end, fates, papers: String(papers) });
  return useQuery({
    queryKey: ["digest-range", start, end, fates, papers],
    queryFn: () => api<RangeMapResponse>(`/digests/map?${qs.toString()}`),
    enabled,
    refetchInterval: (query) => (query.state.data?.days.some((d) => d.status === "embedding") ? 3000 : false),
  });
}

/** Queue every day of the range without a usable store. */
export function useEmbedRange() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ start, end }: { start: string; end: string }) => api<{ queued: string[] }>(`/digests/map/embed?${new URLSearchParams({ start, end }).toString()}`, { method: "POST" }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["digest-range"] });
      void qc.invalidateQueries({ queryKey: ["digest-map"] });
    },
  });
}
