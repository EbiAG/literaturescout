import { useEffect } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRunsChanged } from "@/lib/jobs";
import { api, type Health, type HomeStatus, type JobStatus, type ZoteroStatus } from "@/lib/api";

export function useHealth() {
  // every 5 s while the program does not answer, so the page reconnects soon after it is started again
  return useQuery({ queryKey: ["health"], queryFn: () => api<Health>("/health"), refetchInterval: (q) => (q.state.status === "error" ? 5_000 : 60_000) });
}

export type ControlAction = "restart" | "quit" | "reset" | "uninstall" | "purge";

/** Settings → About: the server stops right after answering; the message is what the page shows. */
export function useControl() {
  return useMutation({ mutationFn: (action: ControlAction) => api<{ action: ControlAction; message: string; app_dir: string }>("/control", { method: "POST", body: JSON.stringify({ action }) }) });
}

/** Settings → General, Control: whether the app starts when the user signs in (null: not installed with the installer here). */
export function useAutostart(enabled: boolean) {
  return useQuery({ queryKey: ["autostart"], queryFn: () => api<{ on: boolean | null }>("/autostart"), enabled });
}

export function useSetAutostart() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (on: boolean) => api<{ on: boolean | null }>("/autostart", { method: "PUT", body: JSON.stringify({ on }) }),
    onSuccess: (r) => qc.setQueryData(["autostart"], r),
  });
}

export function useHomeStatus() {
  const q = useQuery({
    queryKey: ["status"],
    queryFn: () => api<HomeStatus>("/status"),
    // every 3 s while a job runs, so Home shows its result when it ends
    refetchInterval: (q) => (q.state.data?.jobs.some((j) => j.last?.running) ? 3_000 : 60_000),
  });
  useRunsChanged(q.data?.jobs.map((j) => `${j.job} ${j.last?.started_raw} ${j.last?.running}`).join("|"));
  return q;
}

export function useRun(job: string, enabled = true) {
  return useQuery({ queryKey: ["runs", job], queryFn: () => api<JobStatus>(`/runs/${job}`), enabled });
}

export function useZoteroStatus() {
  return useQuery({ queryKey: ["zotero"], queryFn: () => api<ZoteroStatus>("/zotero/status"), refetchInterval: 60_000 });
}

export function useZoteroRefresh() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (full: boolean) => api<ZoteroStatus>(`/zotero/refresh?full=${full}`, { method: "POST" }),
    onSuccess: (data) => {
      qc.setQueryData(["zotero"], data);
      void qc.invalidateQueries({ queryKey: ["status"] });
      void qc.invalidateQueries({ queryKey: ["digest"] });
    },
  });
}

/** After a restart (or a reset, or a change of the notes folder): wait for a
 *  server that started just now, then reload the page. */
export function useReloadAfterRestart(active: boolean) {
  useEffect(() => {
    if (!active) return;
    let stop = false;
    let timer: ReturnType<typeof setTimeout>;
    const tick = async () => {
      try {
        const r = await fetch("/api/health", { cache: "no-store" });
        if (r.ok) {
          const j = (await r.json()) as { uptime_seconds: number };
          if (j.uptime_seconds < 30) {
            if (!stop) location.reload();
            return;
          }
        }
      } catch {
        // not up yet
      }
      if (!stop) timer = setTimeout(tick, 1500);
    };
    timer = setTimeout(tick, 2500);
    return () => {
      stop = true;
      clearTimeout(timer);
    };
  }, [active]);
}
