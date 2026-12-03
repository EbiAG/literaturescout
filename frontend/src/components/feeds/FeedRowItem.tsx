import { Check, Clock, Pencil, Trash2, AlertTriangle, X } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/Button";
import { Switch, inputClass, selectClass } from "@/components/Form";
import { TableRow } from "@/components/layout/Table";
import { HOURLY_WHY, crossrefIssn, feedAddress, missingLine, type FeedRow } from "@/lib/feeds";
import { formatStamp } from "@/lib/format";
import { cn } from "@/lib/utils";

const NEW_SECTION = "__new__";

export type FeedActions = {
  pause: (url: string) => void;
  resume: (url: string) => void;
  remove: (url: string) => void;
  rename: (url: string, name: string) => void;
  move: (url: string, section: string) => void;
  /** open the drawer with the feed's papers from the pool */
  papers?: (url: string) => void;
};

/**
 * One feed row (DESIGN.md "Feeds table") of the shared Table (FeedsTable's columns).
 * The Feed cell holds the name and, under it, the address (truncated first) with a
 * "Paused" badge before it. Failing rows are tinted `danger-soft`; paused rows have a
 * muted name and "–" numbers. Remove asks on a line of its own under the row.
 */
export function FeedRowItem({
  feed,
  sections,
  busy,
  actions,
}: {
  feed: FeedRow;
  sections: string[];
  busy: boolean;
  actions: FeedActions;
}) {
  const [editing, setEditing] = useState(false);
  const [confirmRemove, setConfirmRemove] = useState(false);
  const [draftName, setDraftName] = useState(feed.name);
  const [draftSection, setDraftSection] = useState(feed.section);
  const [newSection, setNewSection] = useState("");
  const failing = !feed.paused && feed.in_report && !feed.ok;
  const host = feedAddress(feed.url);
  const viaCrossref = crossrefIssn(feed.url) !== null;

  const numbers = feed.paused || !feed.in_report ? null : { entries: feed.entries ?? 0, new: feed.new ?? 0 };
  // Last OK (F13): "never" = fetched but never worked; "not fetched yet" = added after the last run
  const lastSeen = feed.paused
    ? feed.last_ok
      ? formatStamp(feed.last_ok)
      : "–"
    : feed.last_ok
      ? formatStamp(feed.last_ok)
      : feed.in_report
        ? "never"
        : "not fetched yet";

  if (editing) {
    // the inline rename of DESIGN.md "Feeds table" (as for section names): Enter saves, Escape cancels
    const cancel = () => {
      setDraftName(feed.name);
      setDraftSection(feed.section);
      setNewSection("");
      setEditing(false);
    };
    // "New section" turns the select into a text field; moving a feed to a name not in the list creates the section
    const target = draftSection === NEW_SECTION ? newSection.trim() : draftSection;
    const canSave = Boolean(draftName.trim()) && Boolean(target);
    const save = () => {
      const name = draftName.trim();
      if (name && name !== feed.name) actions.rename(feed.url, name);
      if (target !== feed.section) actions.move(feed.url, target);
      setEditing(false);
    };
    const escape = (e: React.KeyboardEvent) => {
      if (e.key === "Escape") cancel();
    };
    return (
      <form
        className="md:col-span-full px-4 py-2 flex flex-wrap items-center gap-1 bg-bg"
        onSubmit={(e) => {
          e.preventDefault();
          if (canSave) save();
        }}
      >
        <input
          autoFocus
          aria-label={`Name of ${feed.name}`}
          value={draftName}
          disabled={busy}
          onChange={(e) => setDraftName(e.target.value)}
          onKeyDown={escape}
          className={cn(inputClass, "min-w-48 flex-1 w-auto")}
        />
        {draftSection === NEW_SECTION ? (
          <input
            autoFocus
            aria-label={`New section for ${feed.name}`}
            placeholder="New section name"
            value={newSection}
            disabled={busy}
            onChange={(e) => setNewSection(e.target.value)}
            onKeyDown={escape}
            className={cn(inputClass, "w-56 max-w-full")}
          />
        ) : (
          <select
            aria-label={`Section of ${feed.name}`}
            value={draftSection}
            disabled={busy}
            onChange={(e) => setDraftSection(e.target.value)}
            onKeyDown={escape}
            className={cn(selectClass, "w-auto max-w-56")}
          >
            {sections.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
            <option value={NEW_SECTION}>New section</option>
          </select>
        )}
        <Button variant="icon" type="submit" aria-label="Save" title="Save" disabled={busy || !canSave} className="text-success hover:text-success">
          <Check className="size-4" aria-hidden />
        </Button>
        <Button variant="icon" aria-label="Cancel" title="Cancel" onClick={cancel}>
          <X className="size-4" aria-hidden />
        </Button>
      </form>
    );
  }

  const dash = <span className="text-muted-foreground">–</span>;
  // Status (F12, R14): OK, or failed with the HTTP code when the server gave one other than 200
  const statusCell =
    feed.paused || !feed.in_report ? (
      dash
    ) : failing ? (
      <span className="text-danger font-medium whitespace-nowrap">{feed.status && feed.status !== 200 ? `failed (${feed.status})` : "failed"}</span>
    ) : (
      <span className="text-ink-2">OK</span>
    );

  const newCell = numbers ? (
    actions.papers ? (
      <button type="button" onClick={() => actions.papers?.(feed.url)} className="rounded-sm font-medium text-link hover:underline" title="Papers this feed delivered (last 30 days)">
        {numbers.new}
      </button>
    ) : (
      <span className="font-medium text-ink">{numbers.new}</span>
    )
  ) : actions.papers && !feed.paused ? (
    <button type="button" onClick={() => actions.papers?.(feed.url)} className="rounded-sm text-muted-foreground hover:text-link hover:underline" title="Papers this feed delivered (last 30 days)">
      –
    </button>
  ) : (
    dash
  );

  const missing = feed.paused ? null : missingLine(feed);
  const feedCell = (
    <>
      <div className={cn("text-row-title font-semibold truncate", feed.paused ? "text-muted-foreground" : "text-ink")} title={feed.name}>
        {feed.name}
      </div>
      <div className="flex items-baseline gap-2 min-w-0">
        {feed.paused ? <span className="shrink-0 text-label text-muted-foreground">Paused</span> : null}
        <span className={cn(viaCrossref ? "text-label" : "font-mono text-mono-small", "text-muted-foreground truncate")} title={feed.url}>
          {host}
        </span>
        {/* a phone has no New column: the count goes after the address */}
        {numbers ? <span className="md:hidden shrink-0 text-label text-muted-foreground tabular">· {newCell} new</span> : null}
      </div>
      {/* a phone has no Last OK column for the error: it goes under the address */}
      {failing && feed.error ? <div className="md:hidden text-label text-danger break-words">{feed.error}</div> : null}
      {feed.hourly && !feed.paused ? (
        <div className="flex items-center gap-1 text-label text-muted-foreground" title={HOURLY_WHY[feed.hourly]}>
          <Clock className="size-3.5 shrink-0" aria-hidden />
          Checked every hour
        </div>
      ) : null}
      {missing ? (
        <div className="flex items-start gap-1 text-label text-ink-2">
          <AlertTriangle className="size-3.5 shrink-0 mt-[3px]" aria-hidden />
          <span>{missing}</span>
        </div>
      ) : null}
    </>
  );

  return (
    <TableRow
      tint={failing ? "danger" : undefined}
      cells={{
        feed: feedCell,
        status: statusCell,
        entries: numbers ? <span className="text-ink-2">{numbers.entries}</span> : dash,
        new: newCell,
        seen: (
          <span className={cn("whitespace-nowrap", failing ? "text-danger" : lastSeen === "–" ? "text-muted-foreground" : "text-ink-2")} title={failing && feed.error ? feed.error : undefined}>
            {lastSeen}
          </span>
        ),
      }}
      actions={
        <>
          <span className="mr-1">
            <Switch on={!feed.paused} disabled={busy} label={`Fetch ${feed.name}`} onChange={(on) => (on ? actions.resume(feed.url) : actions.pause(feed.url))} />
          </span>
          <Button
            variant="icon"
            aria-label={`Edit name and section of ${feed.name}`}
            title="Edit name and section"
            disabled={busy}
            onClick={() => {
              setDraftName(feed.name);
              setDraftSection(feed.section);
              setNewSection("");
              setEditing(true);
            }}
          >
            <Pencil className="size-3.5" aria-hidden />
          </Button>
          <Button variant="icon" aria-label={`Remove ${feed.name}`} title="Remove" disabled={busy || confirmRemove} onClick={() => setConfirmRemove(true)}>
            <Trash2 className="size-3.5" aria-hidden />
          </Button>
        </>
      }
      after={
        confirmRemove ? (
          <div className="flex flex-wrap items-center justify-end gap-2 pt-1">
            <Button variant="danger" busy={busy} onClick={() => actions.remove(feed.url)}>
              Remove
            </Button>
            <Button variant="secondary" disabled={busy} onClick={() => setConfirmRemove(false)}>
              Cancel
            </Button>
          </div>
        ) : null
      }
    />
  );
}
