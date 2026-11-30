import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";

/** Tag hygiene (backend services/tags.py, contracts/tags.md): the topics vocabulary and the bulk operations. */
export type TagRow = { tag: string; notes: number; last_used: string | null; co: string[]; similar: string[] };
export type Suggestion = { tags: string[]; counts: number[]; reason: "separator" | "spelling" | "plural" | "near" };
export type UndoEntry = { id: string; when: string; op: "rename" | "remove"; from_tag: string; to_tag: string | null; notes: number };
export type TagsResponse = {
  rows: TagRow[];
  totals: { topics: number; notes: number; with_topics: number; once: number; three_plus: number; suggestions: number };
  suggestions: Suggestion[];
  undo: UndoEntry[];
  editable: boolean;
};
export type TagOp = { op: "rename" | "remove"; from_tag: string; to_tag?: string | null };
export type Preview = { op: string; from_tag: string; to_tag: string | null; merge: boolean; notes: { stem: string; title: string | null; mtime: number }[] };
export type ApplyResult = { changed: string[]; skipped: { stem: string; reason: string }[]; undo_id: string | null };

export function useTags() {
  return useQuery({ queryKey: ["tags"], queryFn: () => api<TagsResponse>("/tags") });
}

/** The co-occurrence graph (the Graph view): tags on at least `minNotes` notes, linked when they share `minShared` or more. */
export type GraphNode = { tag: string; notes: number; last_used: string | null; stems: string[] };
export type GraphLink = { a: string; b: string; shared: number };
export type GraphNote = { stem: string; title: string | null; authors_short: string; year: number | null; publisher: string | null };
export type GraphResponse = {
  nodes: GraphNode[];
  links: GraphLink[];
  notes: Record<string, GraphNote>;
  min_notes: number;
  min_shared: number;
  totals: { topics: number; drawn: number; unlinked: number; below: number };
};

export function useTagGraph(minNotes: number, minShared: number) {
  return useQuery({
    queryKey: ["tags", "graph", minNotes, minShared],
    queryFn: () => api<GraphResponse>(`/tags/graph?min_notes=${minNotes}&min_shared=${minShared}`),
    placeholderData: keepPreviousData,
  });
}

export function useTagPreview() {
  return useMutation({ mutationFn: (body: TagOp) => api<Preview>("/tags/preview", { method: "POST", body: JSON.stringify(body) }) });
}

function invalidate(qc: ReturnType<typeof useQueryClient>) {
  void qc.invalidateQueries({ queryKey: ["tags"] });
  void qc.invalidateQueries({ queryKey: ["papers"] });
  void qc.invalidateQueries({ queryKey: ["note"] });
}

export function useTagApply() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: TagOp & { notes: Record<string, number> }) => api<ApplyResult>("/tags/apply", { method: "POST", body: JSON.stringify(body) }),
    onSuccess: () => invalidate(qc),
  });
}

export function useTagUndo() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api<ApplyResult>("/tags/undo", { method: "POST", body: JSON.stringify({ id }) }),
    onSuccess: () => invalidate(qc),
  });
}

export const REASON_TEXT: Record<Suggestion["reason"], string> = {
  separator: "same words, different separators",
  spelling: "British and American spelling",
  plural: "singular and plural",
  near: "one letter apart",
};

// ---- merges suggested by the model ---------------------

export type MergeGroup = {
  id: string;
  keep: string;
  merge: string[];
  counts: Record<string, number>;
  kind: "same" | "broader";
  reason: string;
  evidence: string[];
  status: "proposed" | "accepted" | "rejected" | "applied";
  source: "model" | "file";
  applied: { from: string; to: string; changed: number; skipped: { stem: string; reason: string }[]; undo_id: string | null }[];
};

export type MergeView = {
  status: "idle" | "running" | "done" | "error";
  message: string | null;
  ran_at: string | null;
  model: string | null;
  calls: number;
  call: number;
  groups: MergeGroup[];
  totals: Record<string, number>;
  can_import: boolean;
  editable: boolean;
};

/** Polls every 2 s while the model is working. */
export function useTagMerge() {
  return useQuery({
    queryKey: ["tags", "merge"],
    queryFn: () => api<MergeView>("/tags/merge"),
    refetchInterval: (query) => (query.state.data?.status === "running" ? 2000 : false),
  });
}

export function useRunTagMerge() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api<MergeView>("/tags/merge/run", { method: "POST" }),
    onSuccess: (data) => qc.setQueryData(["tags", "merge"], data),
  });
}

export function useDecideMerge() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { id: string; status: "proposed" | "accepted" | "rejected"; keep?: string }) => api<MergeView>("/tags/merge/decide", { method: "POST", body: JSON.stringify(body) }),
    onSuccess: (data) => qc.setQueryData(["tags", "merge"], data),
  });
}

export function useApplyMerges() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api<{ groups: number; changed: number; skipped: { tag: string; reason: string }[] }>("/tags/merge/apply", { method: "POST" }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["tags"] });
      void qc.invalidateQueries({ queryKey: ["papers"] });
      void qc.invalidateQueries({ queryKey: ["note"] });
    },
  });
}

export function useImportMerges() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api<MergeView>("/tags/merge/import", { method: "POST" }),
    onSuccess: (data) => qc.setQueryData(["tags", "merge"], data),
  });
}
