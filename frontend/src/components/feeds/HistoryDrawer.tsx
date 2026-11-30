import { X } from "lucide-react";
import { useEffect, useState } from "react";
import { Button } from "@/components/Button";
import { EmptyState } from "@/components/EmptyState";
import { Working } from "@/components/Working";
import { useFeedEdit, useFeedsHistory, type HistoryEntry } from "@/lib/feeds";
import { formatStamp } from "@/lib/format";
import { cn } from "@/lib/utils";

const ACTION_LABEL: Record<string, string> = {
  add: "Added",
  remove: "Removed",
  pause: "Paused",
  resume: "Resumed",
  move: "Moved",
  rename: "Renamed",
  rename_section: "Renamed section",
  restore: "Restored",
};

/**
 * DESIGN.md "Elevation": the one overlay in the app. Right-hand panel,
 * 420 px (full width on phone) over a scrim. Each entry stands for the list
 * after its change (F37): Restore goes to that version, through the same
 * guarded write path (a new backup is taken first). The newest entry is the
 * current list and has no Restore. Backups no entry stands for are listed
 * as earlier versions.
 */
export function HistoryDrawer({ open, onClose, nameFor }: { open: boolean; onClose: () => void; nameFor: (url: string) => string }) {
  const history = useFeedsHistory(open);
  const restore = useFeedEdit<{ backup: string }>("/feeds/restore");
  const [confirm, setConfirm] = useState<string | null>(null);
  const [diff, setDiff] = useState<{ name: string; text: string } | null>(null);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  const showDiff = async (name: string) => {
    const res = await fetch(`/api/feeds/backups/${encodeURIComponent(name)}/diff`);
    setDiff({ name, text: res.ok ? await res.text() : "Could not load the changes." });
  };

  const entries = history.data?.entries ?? [];
  const backupsWithoutEntry = (history.data?.backups ?? []).filter((b) => !entries.some((e) => e.version === b.name));

  return (
    <div className="fixed inset-0 z-40" role="presentation">
      <div className="absolute inset-0 bg-scrim" onClick={onClose} aria-hidden />
      <aside
        role="dialog"
        aria-modal="true"
        aria-label="Feed list history"
        className="absolute inset-y-0 right-0 w-full sm:w-[420px] bg-surface border-l border-border flex flex-col"
      >
        <header className="flex items-center justify-between px-5 h-header border-b border-border shrink-0">
          <h2 className="text-section-title font-semibold text-ink">History</h2>
          <Button variant="icon" aria-label="Close" title="Close" onClick={onClose}>
            <X className="size-4" aria-hidden />
          </Button>
        </header>
        <div className="flex-1 overflow-y-auto">
          {history.isPending ? (
            <Working className="p-5">Loading</Working>
          ) : history.isError ? (
            <div className="p-5">
              <EmptyState title="Could not load the history">{(history.error as Error).message}</EmptyState>
            </div>
          ) : entries.length === 0 && backupsWithoutEntry.length === 0 ? (
            <p className="p-5 text-muted-foreground">No changes yet. Each change to the feed list is kept here as a version you can restore.</p>
          ) : (
            <ul className="divide-y divide-rule">
              {entries.map((e, i) => (
                <li key={`${e.at}-${i}`} className="px-5 py-3.5 space-y-1">
                  <div className="flex items-baseline justify-between gap-3">
                    <span className="text-body text-ink font-medium">{describe(e, nameFor, entries)}</span>
                    <span className="font-mono text-mono-small mono-words text-muted-foreground whitespace-nowrap">{formatStamp(e.at)}</span>
                  </div>
                  {e.url ? (
                    <div className="font-mono text-mono-small text-muted-foreground truncate" title={e.url}>
                      {e.url.replace(/^https?:\/\/(www\.)?/, "")}
                    </div>
                  ) : null}
                  {e.version ? (
                    <RestoreRow
                      busy={restore.isPending}
                      confirming={confirm === e.version}
                      onConfirm={() => setConfirm(e.version!)}
                      onCancel={() => setConfirm(null)}
                      onRestore={() => restore.mutate({ backup: e.version! }, { onSuccess: () => setConfirm(null) })}
                      onDiff={() => showDiff(e.version!)}
                    />
                  ) : null}
                </li>
              ))}
              {backupsWithoutEntry.map((b) => (
                <li key={b.name} className="px-5 py-3.5 space-y-1">
                  <div className="flex items-baseline justify-between gap-3">
                    <span className="text-body text-ink font-medium">Earlier version</span>
                    <span className="font-mono text-mono-small mono-words text-muted-foreground whitespace-nowrap">{b.at ? formatStamp(b.at) : b.name}</span>
                  </div>
                  <RestoreRow
                    busy={restore.isPending}
                    confirming={confirm === b.name}
                    onConfirm={() => setConfirm(b.name)}
                    onCancel={() => setConfirm(null)}
                    onRestore={() => restore.mutate({ backup: b.name }, { onSuccess: () => setConfirm(null) })}
                    onDiff={() => showDiff(b.name)}
                  />
                </li>
              ))}
            </ul>
          )}
          {restore.isError ? <p className="px-5 py-3 text-label text-danger">{(restore.error as Error).message}</p> : null}
        </div>
        {diff ? (
          <div className="shrink-0 border-t border-border max-h-[45%] flex flex-col">
            <div className="flex items-center justify-between px-5 py-2">
              <span className="text-label text-muted-foreground truncate">Changes compared with the current list</span>
              <Button variant="text" onClick={() => setDiff(null)}>
                Close
              </Button>
            </div>
            <pre className="flex-1 overflow-auto mx-5 mb-4 rounded-md bg-bg px-3.5 py-3 font-mono text-log text-ink-2 whitespace-pre">
              {diff.text.trim() ? diff.text.split("\n").map((line, i) => (
                <span key={i} className={cn("block", line.startsWith("+") && !line.startsWith("+++") && "text-success", line.startsWith("-") && !line.startsWith("---") && "text-danger")}>
                  {line}
                </span>
              )) : "Same as the current list."}
            </pre>
          </div>
        ) : null}
      </aside>
    </div>
  );
}

function RestoreRow({
  busy,
  confirming,
  onConfirm,
  onCancel,
  onRestore,
  onDiff,
}: {
  busy: boolean;
  confirming: boolean;
  onConfirm: () => void;
  onCancel: () => void;
  onRestore: () => void;
  onDiff: () => void;
}) {
  return (
    <div className="flex flex-wrap items-center gap-2 text-label">
      <Button variant="text" onClick={onDiff}>
        Compare with current list
      </Button>
      {confirming ? (
        <>
          <span className="text-ink">Restore this version?</span>
          <Button variant="danger" busy={busy} onClick={onRestore}>
            Restore
          </Button>
          <Button variant="secondary" disabled={busy} onClick={onCancel}>
            Cancel
          </Button>
        </>
      ) : (
        <Button variant="text" disabled={busy} onClick={onConfirm}>
          Restore this version
        </Button>
      )}
    </div>
  );
}

/** A restored backup as "the version of {time}": the time of the change it stands for, or for an
 *  earlier version the time in its file name (rss_feeds_list_20261129-080203.txt), as the list shows them. */
function versionName(name: string | undefined, entries: HistoryEntry[]): string {
  const at = entries.find((x) => x.version === name)?.at;
  if (at) return `the version of ${formatStamp(at)}`;
  const m = /(\d{4})(\d\d)(\d\d)-(\d\d)(\d\d)(\d\d)/.exec(name ?? "");
  return m ? `the version of ${formatStamp(`${m[1]}-${m[2]}-${m[3]}T${m[4]}:${m[5]}:${m[6]}`)}` : "an earlier version";
}

function describe(e: HistoryEntry, nameFor: (url: string) => string, entries: HistoryEntry[]): string {
  const label = ACTION_LABEL[e.action] ?? e.action;
  const who = e.url ? nameFor(e.url) : "";
  switch (e.action) {
    case "add":
    case "move":
      return `${label} ${e.name ?? who} → ${e.section ?? ""}`.trim();
    case "rename":
      return e.name ? `Renamed to “${e.name}”` : `Cleared the name of ${who}`;
    case "rename_section":
      return `Renamed section “${e.detail ?? ""}” → “${e.section ?? ""}”`;
    case "restore":
      return `Restored ${versionName(e.detail, entries)}`;
    default:
      return `${label} ${who}`.trim();
  }
}
