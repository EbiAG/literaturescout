import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";

// ---- types (backend services/templates.py) --------------------------------------

export type TemplatePart = "interests" | "screening_instructions" | "scoring_prompt" | "note_prompt" | "starting_tags";

/** An example the app ships, or an imported file (`source`: "the {name} example" or the file's name). */
export type TemplateSummary = { id: string; name: string; source: string; field: string; description: string; credit: string; parts: TemplatePart[] };

export type Origin = { template: string | null; at: string | null; parts: string[]; can_undo: boolean };

export type Interest = { name: string; text: string; weight: number };

export type PreviewPart = {
  part: TemplatePart;
  label: string;
  value: Interest[] | string[] | string;
  current: Interest[] | string[] | string;
  same: boolean; // the template's value is what the user has now
  unused?: boolean; // starting tags while the user's digests have tags of their own: importing them changes nothing
  problem: string | null; // why it cannot be used (a prompt made for another version)
};

export type TemplatePreview = { template: TemplateSummary; parts: PreviewPart[] };

/** An example the app ships (`id`) or a chosen file's text and name. */
export type TemplateSource = { id: string } | { text: string; file_name: string };

export function useTemplates() {
  return useQuery({ queryKey: ["templates"], queryFn: () => api<{ templates: TemplateSummary[]; origin: Origin }>("/templates"), staleTime: 60_000 });
}

export function usePreviewTemplate() {
  return useMutation({ mutationFn: (src: TemplateSource) => api<TemplatePreview>("/templates/preview", { method: "POST", body: JSON.stringify(src) }) });
}

/** After applying or undoing, the settings pages and the templates list read again. */
function useRefresh() {
  const qc = useQueryClient();
  return () => {
    void qc.invalidateQueries({ queryKey: ["templates"] });
    void qc.invalidateQueries({ queryKey: ["settings"] });
  };
}

export function useApplyTemplate() {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: (body: TemplateSource & { parts: TemplatePart[] }) => api<Origin>("/templates/apply", { method: "POST", body: JSON.stringify(body) }),
    onSuccess: refresh,
  });
}

export function useUndoTemplate() {
  const refresh = useRefresh();
  return useMutation({ mutationFn: () => api<{ undone: string }>("/templates/undo", { method: "POST" }), onSuccess: refresh });
}

/** Download the user's own settings as a file ("LiteratureScout settings {date}"). */
export async function exportSettings(): Promise<void> {
  const r = await fetch("/api/templates/export", { method: "POST" });
  if (!r.ok) throw new Error((await r.json().catch(() => null))?.detail ?? `Export: failed (${r.status})`);
  const blob = await r.blob();
  const name = /filename="([^"]+)"/.exec(r.headers.get("content-disposition") ?? "")?.[1] ?? "LiteratureScout settings.toml";
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  a.click();
  URL.revokeObjectURL(a.href);
}
