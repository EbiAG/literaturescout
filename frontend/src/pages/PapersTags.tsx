import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Button } from "@/components/Button";
import { CollapsibleButton } from "@/components/Collapsible";
import { Working } from "@/components/Working";
import { EmptyState } from "@/components/EmptyState";
import { selectClass, TextInput } from "@/components/Form";
import { FilterBar, FilterField, ShowingLine } from "@/components/layout/FilterBar";
import { type Column, Table, TableRow } from "@/components/layout/Table";
import { formatStamp, plural } from "@/lib/format";
import { type MergeGroup, type Preview, REASON_TEXT, type TagRow, type TagsResponse, useApplyMerges, useDecideMerge, useImportMerges, useRunTagMerge, useTagApply, useTagMerge, useTagPreview, useTags, useTagUndo } from "@/lib/tags";
import { cn } from "@/lib/utils";
import { PapersFrame } from "@/pages/Papers";
import { plainTitle } from "@/components/PaperTitle";
import { SettingsLine } from "@/components/SettingsLine";

/**
 * The Tags view of the Papers page: the topics the note writer
 * has used, with counts, what each goes with, the topics that are probably
 * the same, and the three operations (rename, merge, remove) with a preview
 * before anything is written and an undo of the last ten.
 */
type Sort = "notes" | "name" | "recent" | "rare";
/** The operation being set up, and where its panel shows: under the suggestion row or under the topic's table row. */
type Pending = { op: "rename" | "remove"; from: string; to?: string; where: "suggestion" | "table" } | null;

export default function PapersTagsPage() {
  const tags = useTags();
  const [q, setQ] = useState("");
  const [sort, setSort] = useState<Sort>("notes");
  const [pending, setPending] = useState<Pending>(null);
  const d = tags.data;

  const rows = useMemo(() => {
    if (!d) return [];
    const needle = q.trim().toLowerCase();
    let out = needle ? d.rows.filter((r) => r.tag.includes(needle)) : d.rows;
    if (sort === "name") out = [...out].sort((a, b) => a.tag.localeCompare(b.tag));
    else if (sort === "recent") out = [...out].sort((a, b) => (b.last_used ?? "").localeCompare(a.last_used ?? "") || b.notes - a.notes);
    else if (sort === "rare") out = [...out].sort((a, b) => a.notes - b.notes || a.tag.localeCompare(b.tag));
    return out;
  }, [d, q, sort]);

  const status = d ? (
    <>
      {plural(d.totals.topics, "tag")} on {plural(d.totals.with_topics, "note")} · {d.totals.once} used once · {d.totals.three_plus} used three times or more
      {d.totals.suggestions ? <> · {d.totals.suggestions} probably duplicated</> : null}
      {!d.editable ? (
        <span className="text-muted-foreground">
          {" "}
          · <SettingsLine text="Editing notes is off: switch it on in Settings → Notes folder." />
        </span>
      ) : null}
    </>
  ) : undefined;

  return (
    <PapersFrame
      view="tags"
      subtitle={status}
      bar={
        d && d.rows.length ? (
          <FilterBar flush>
            <FilterField label="Search" grow>
              <TextInput type="search" value={q} onChange={setQ} mono placeholder="Tag" />
            </FilterField>
            <FilterField label="Sort" width="10rem">
              <select className={selectClass} value={sort} onChange={(e) => setSort(e.target.value as Sort)} aria-label="Sort">
                <option value="notes">Most notes</option>
                <option value="rare">Fewest notes</option>
                <option value="recent">Last used</option>
                <option value="name">Name</option>
              </select>
            </FilterField>
          </FilterBar>
        ) : null
      }
    >
      {tags.isPending ? (
        <Working>Loading</Working>
      ) : tags.isError ? (
        <EmptyState title="Could not load the tags">{(tags.error as Error).message}</EmptyState>
      ) : d && d.rows.length === 0 ? (
        <EmptyState title="No tags yet" />
      ) : d ? (
        <>
          <ShowingLine shown={rows.length} total={d.rows.length} onClear={q ? () => setQ("") : undefined} />
          <ModelMerges editable={d.editable} />
          {d.suggestions.length ? <Suggestions data={d} pending={pending?.where === "suggestion" ? pending : null} onMerge={(from, to) => setPending({ op: "rename", from, to, where: "suggestion" })} onClose={() => setPending(null)} /> : null}

          <Table columns={TAG_COLUMNS} actions="128px">
            {rows.map((r) => (
              <TagRowItem
                key={r.tag}
                row={r}
                editable={d.editable}
                pending={pending?.where === "table" && pending.from === r.tag ? pending : null}
                onAction={(p) => setPending(p)}
                onClose={() => setPending(null)}
                allTags={d.rows}
              />
            ))}
          </Table>

          {d.undo.length ? <RecentChanges data={d} /> : null}
        </>
      ) : null}
    </PapersFrame>
  );
}

const TAG_COLUMNS: Column[] = [
  { key: "tag", label: "Tag", width: "minmax(0,1.2fr)" },
  { key: "notes", label: "Notes", width: "70px", align: "right", mono: true },
  { key: "last", label: "Last used", width: "110px", mono: true },
  { key: "co", label: "Often with", width: "minmax(0,1.5fr)", mono: true },
];

// ---- merges suggested by the model ------------------

/**
 * The model reads the whole vocabulary and proposes groups; each waits for a
 * decision here. Apply runs the accepted groups through the same rename as
 * the table, so every step is in Recent changes with an undo.
 */
function ModelMerges({ editable }: { editable: boolean }) {
  const merge = useTagMerge();
  const run = useRunTagMerge();
  const decide = useDecideMerge();
  const apply = useApplyMerges();
  const imp = useImportMerges();
  const [open, setOpen] = useState(true);
  const [showDone, setShowDone] = useState(false);
  const m = merge.data;
  if (!m) return null;
  const running = m.status === "running";
  const proposed = m.groups.filter((g) => g.status === "proposed");
  const accepted = m.groups.filter((g) => g.status === "accepted");
  const done = m.groups.filter((g) => g.status === "rejected" || g.status === "applied");
  const busy = running || run.isPending || apply.isPending || imp.isPending || decide.isPending;
  const err = run.error ?? apply.error ?? imp.error ?? decide.error;
  const summary = [proposed.length ? `${proposed.length} to decide` : "", accepted.length ? `${accepted.length} accepted` : "", done.length ? `${done.length} done` : ""].filter(Boolean).join(" · ");
  return (
    <section className="rounded-lg border border-border bg-surface">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-2 min-h-11">
        <h2 className="text-row-title">
          <CollapsibleButton open={open} onToggle={() => setOpen((o) => !o)} className="text-ink font-semibold text-left">
            Merges suggested by the language model {summary ? <span className="text-muted-foreground font-normal tabular">· {summary}</span> : null}
          </CollapsibleButton>
        </h2>
        <span className="ml-auto flex flex-wrap items-center gap-x-3 gap-y-1">
          {m.can_import ? (
            <Button variant="text" className="h-control" disabled={busy} busy={imp.isPending} onClick={() => imp.mutate()}>
              Import merges
            </Button>
          ) : null}
          {accepted.length && editable ? (
            <Button variant="primary" disabled={busy} busy={apply.isPending} onClick={() => apply.mutate()}>
              Apply {plural(accepted.length, "accepted group")}
            </Button>
          ) : null}
          <Button variant="secondary" disabled={busy} busy={running} onClick={() => run.mutate()}>
            {m.ran_at ? "Ask again" : "Suggest merges"}
          </Button>
        </span>
      </div>
      <p className={cn("px-4 pb-2 text-label tabular", m.status === "error" || err ? "text-danger" : "text-muted-foreground")}>
        {err
          ? (err as Error).message
          : running
            ? <Working inline>{m.message}</Working>
            : m.status === "error"
              ? m.message
              : m.ran_at
                ? `Asked ${m.model ?? "the language model"} on ${formatStamp(m.ran_at)}${m.message ? `: ${m.message.charAt(0).toLowerCase()}${m.message.slice(1)}` : "."}`
                : "The language model hasn't been asked yet. Your notes don't change until you click Apply."}
        {apply.data ? ` Applied ${plural(apply.data.groups, "group")}: ${plural(apply.data.changed, "note")} changed${apply.data.skipped.length ? `, ${apply.data.skipped.length} not changed` : ""}.` : ""}
      </p>
      {open && (proposed.length || accepted.length || done.length) ? (
        <div className="border-t border-rule divide-y divide-rule">
          {[...proposed, ...accepted].map((g) => (
            <MergeRow key={g.id} g={g} editable={editable} busy={busy} onDecide={(status, keep) => decide.mutate({ id: g.id, status, keep })} />
          ))}
          {done.length ? (
            <div className="px-4 py-2">
              <CollapsibleButton open={showDone} onToggle={() => setShowDone((o) => !o)}>
                {plural(done.length, "rejected or applied group")}
              </CollapsibleButton>
            </div>
          ) : null}
          {showDone ? done.map((g) => <MergeRow key={g.id} g={g} editable={editable} busy={busy} onDecide={(status, keep) => decide.mutate({ id: g.id, status, keep })} />) : null}
        </div>
      ) : null}
    </section>
  );
}

function MergeRow({ g, editable, busy, onDecide }: { g: MergeGroup; editable: boolean; busy: boolean; onDecide: (status: "proposed" | "accepted" | "rejected", keep?: string) => void }) {
  const tags = [g.keep, ...g.merge];
  const open = g.status === "proposed" || g.status === "accepted";
  const changed = g.applied.reduce((a, r) => a + r.changed, 0);
  const skipped = g.applied.reduce((a, r) => a + r.skipped.length, 0);
  return (
    <div className="px-4 py-2 grid grid-cols-1 md:grid-cols-[1fr_auto] gap-x-4 gap-y-1 items-start">
      <div className="min-w-0 space-y-0.5">
        <div className="font-mono text-mono-small text-ink flex flex-wrap items-baseline gap-x-2 gap-y-1">
          {g.merge.map((t) => (
            <span key={t}>
              <TagLink tag={t} /> <span className="text-muted-foreground tabular">({g.counts[t] ?? 0})</span>
            </span>
          ))}
          <span className="text-muted-foreground font-sans">into</span>
          {open && editable ? (
            <select value={g.keep} onChange={(e) => onDecide(g.status as "proposed" | "accepted", e.target.value)} disabled={busy} className="h-7 rounded-md border border-control bg-surface px-1.5 font-mono text-mono-small text-ink" aria-label="Surviving name">
              {tags.map((t) => (
                <option key={t} value={t}>
                  {t} ({g.counts[t] ?? 0})
                </option>
              ))}
            </select>
          ) : (
            <span>
              <TagLink tag={g.keep} strong /> <span className="text-muted-foreground tabular">({g.counts[g.keep] ?? 0})</span>
            </span>
          )}
        </div>
        <div className="text-label text-muted-foreground">
          {g.kind === "broader" ? "Narrower into broader · " : ""}
          {g.reason}
          {g.evidence.length ? ` · ${g.evidence.join("; ")}` : ""}
        </div>
        {g.status === "applied" ? (
          <div className="text-label text-muted-foreground tabular">
            Applied: {plural(changed, "note")} changed{skipped ? `, ${skipped} not changed` : ""}.
          </div>
        ) : null}
      </div>
      <div className="md:justify-self-end flex items-center gap-x-2">
        {g.status === "proposed" && editable ? (
          <>
            <Button variant="text" disabled={busy} onClick={() => onDecide("accepted")}>
              Accept
            </Button>
            <Button variant="danger-text" disabled={busy} onClick={() => onDecide("rejected")}>
              Reject
            </Button>
          </>
        ) : g.status === "applied" ? (
          <span className="text-label text-success">Applied</span>
        ) : (
          <>
            <span className="text-label text-muted-foreground">{g.status === "accepted" ? "Accepted" : g.status === "rejected" ? "Rejected" : ""}</span>
            {editable ? (
              <Button variant="text" disabled={busy} onClick={() => onDecide("proposed")}>
                Undo
              </Button>
            ) : null}
          </>
        )}
      </div>
    </div>
  );
}

// ---- suggestions -------------------------------------------------------------

function Suggestions({ data, pending, onMerge, onClose }: { data: TagsResponse; pending: Pending; onMerge: (from: string, to: string) => void; onClose: () => void }) {
  const [open, setOpen] = useState(true);
  const pairs = data.suggestions.flatMap((s) => s.tags.slice(1).map((variant, i) => ({ variant, count: s.counts[i + 1], keep: s.tags[0], keepCount: s.counts[0], reason: s.reason })));
  return (
    <section className="rounded-lg border border-border bg-surface">
      <h2 className="flex items-center px-4 h-11 text-row-title">
        <CollapsibleButton open={open} onToggle={() => setOpen((o) => !o)} className="text-ink font-semibold">
          Probably the same <span className="text-muted-foreground font-normal tabular">· {pairs.length}</span>
        </CollapsibleButton>
      </h2>
      {open ? (
        <div className="border-t border-rule divide-y divide-rule">
          {pairs.map((p) => {
            const here = pending && pending.from === p.variant && pending.to === p.keep ? pending : null;
            return (
              <div key={`${p.variant}>${p.keep}`}>
                <div className="px-4 py-2 grid grid-cols-1 md:grid-cols-[1fr_auto_auto] gap-x-4 gap-y-1 items-center">
                  <div className="font-mono text-mono-small text-ink flex flex-wrap items-baseline gap-x-2">
                    <TagLink tag={p.variant} /> <span className="text-muted-foreground tabular">({p.count})</span>
                    <span className="text-muted-foreground font-sans">into</span>
                    <TagLink tag={p.keep} /> <span className="text-muted-foreground tabular">({p.keepCount})</span>
                  </div>
                  <div className="text-label text-muted-foreground">{REASON_TEXT[p.reason]}</div>
                  <div className="md:justify-self-end">
                    {data.editable && !here ? (
                      <Button variant="text" onClick={() => onMerge(p.variant, p.keep)}>
                        Merge
                      </Button>
                    ) : null}
                  </div>
                </div>
                {here ? <OpPanel pending={here} allTags={data.rows} onClose={onClose} /> : null}
              </div>
            );
          })}
        </div>
      ) : null}
    </section>
  );
}

// ---- one topic ---------------------------------------------------------------

function TagRowItem({ row, editable, pending, onAction, onClose, allTags }: { row: TagRow; editable: boolean; pending: Pending; onAction: (p: Pending) => void; onClose: () => void; allTags: TagRow[] }) {
  return (
    <TableRow
      cells={{
        tag: (
          <div className="font-mono text-mono-small">
            <TagLink tag={row.tag} strong />
            {row.similar.length ? (
              <span className="ml-2 text-muted-foreground" title={`Probably the same as ${row.similar.join(", ")}`}>
                ≈ {row.similar.join(", ")}
              </span>
            ) : null}
          </div>
        ),
        notes: (
          <Link to={`/papers?tag=${encodeURIComponent(row.tag)}`} className="text-ink-2 no-underline hover:text-link hover:underline">
            {row.notes}
          </Link>
        ),
        last: <span className="text-muted-foreground">{row.last_used ? formatDay(row.last_used) : "Never"}</span>,
        co: (
          <span className="text-muted-foreground md:block md:truncate">
            {row.co.map((t, i) => (
              <span key={t}>
                {i ? ", " : ""}
                <TagLink tag={t} />
              </span>
            ))}
          </span>
        ),
      }}
      actions={
        editable && !pending ? (
          <span className="flex items-center gap-x-3">
            <Button variant="text" onClick={() => onAction({ op: "rename", from: row.tag, where: "table" })}>
              Rename
            </Button>
            <Button variant="danger-text" onClick={() => onAction({ op: "remove", from: row.tag, where: "table" })}>
              Remove
            </Button>
          </span>
        ) : null
      }
      after={pending ? <OpPanel pending={pending} allTags={allTags} onClose={onClose} inRow /> : null}
    />
  );
}

/** "1 Mar 2026" from a note's `created` date. */
function formatDay(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}

function TagLink({ tag, strong }: { tag: string; strong?: boolean }) {
  return (
    <Link to={`/papers?tag=${encodeURIComponent(tag)}`} className={cn("no-underline hover:text-link hover:underline", strong ? "text-ink font-semibold" : "text-muted-foreground")}>
      #{tag}
    </Link>
  );
}

// ---- the operation: form, preview, apply --------------------------------------

/** `inRow`: inside a table row, which already has the side padding. */
function OpPanel({ pending, allTags, onClose, inRow }: { pending: NonNullable<Pending>; allTags: TagRow[]; onClose: () => void; inRow?: boolean }) {
  const [to, setTo] = useState(pending.to ?? "");
  const preview = useTagPreview();
  const apply = useTagApply();
  const p: Preview | null = preview.data ?? null;
  const norm = (s: string) =>
    s
      .trim()
      .toLowerCase()
      .replace(/^#/, "")
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-|-$/g, "");
  const target = norm(to);
  const existing = pending.op === "rename" ? allTags.find((r) => r.tag === target) : undefined;
  const stale = p && (p.op !== pending.op || p.from_tag !== pending.from || (p.to_tag ?? "") !== (pending.op === "rename" ? target : ""));
  const shown = stale ? null : p;
  const busy = preview.isPending || apply.isPending;
  const done = apply.data;

  const title = pending.op === "remove" ? `Remove #${pending.from} from every note` : existing ? `Merge #${pending.from} into #${existing.tag}` : `Rename #${pending.from}`;

  return (
    <div className={cn("rounded-md border border-border bg-bg px-4 py-3 space-y-2", inRow ? "mt-2" : "mx-4 mb-3")}>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <span className="text-body font-medium text-ink">{title}</span>
        {pending.op === "rename" ? (
          <label className="flex items-center gap-2 text-label text-muted-foreground">
            New name
            <TextInput value={to} onChange={setTo} mono list="all-topics" placeholder="lowercase-hyphenated" aria-label="New name" className="w-64" disabled={!!done} />
            <datalist id="all-topics">
              {allTags.map((r) => (
                <option key={r.tag} value={r.tag} />
              ))}
            </datalist>
          </label>
        ) : null}
        {existing ? <span className="text-label text-muted-foreground tabular">exists on {plural(existing.notes, "note")}: the two become one</span> : null}
      </div>

      {done ? (
        <p className="text-body text-ink-2">
          Changed {plural(done.changed.length, "note")}.
          {done.skipped.length ? (
            <>
              {" "}
              Not changed: {plural(done.skipped.length, "note")} ({done.skipped.map((s) => plainTitle(p?.notes.find((n) => n.stem === s.stem)?.title ?? s.stem)).join(" · ")}).
            </>
          ) : null}{" "}
          <Button variant="text" onClick={onClose}>
            Close
          </Button>
        </p>
      ) : shown ? (
        <div className="space-y-1">
          <p className="text-body text-ink-2 tabular">
            {shown.notes.length === 0 ? "No note carries this tag." : `Changes ${plural(shown.notes.length, "note")}:`}{" "}
            <span className="text-muted-foreground">{shown.notes.slice(0, 6).map((n) => plainTitle(n.title ?? n.stem)).join(" · ")}{shown.notes.length > 6 ? ` · and ${shown.notes.length - 6} more` : ""}</span>
          </p>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant={pending.op === "remove" ? "danger" : "primary"}
              disabled={busy || shown.notes.length === 0}
              busy={apply.isPending}
              onClick={() => apply.mutate({ op: pending.op, from_tag: pending.from, to_tag: pending.op === "rename" ? target : null, notes: Object.fromEntries(shown.notes.map((n) => [n.stem, n.mtime])) })}
            >
              {pending.op === "remove" ? "Remove from these notes" : existing ? "Merge" : "Rename"}
            </Button>
            <Button variant="secondary" onClick={onClose} disabled={busy}>
              Cancel
            </Button>
            <span className="text-label text-muted-foreground">Only the tags in the note files change; Zotero tags are untouched. A note changed since this preview is left alone.</span>
          </div>
        </div>
      ) : (
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="secondary" disabled={busy || (pending.op === "rename" && (!target || target === pending.from))} busy={preview.isPending} onClick={() => preview.mutate({ op: pending.op, from_tag: pending.from, to_tag: pending.op === "rename" ? target : null })}>
            Preview
          </Button>
          <Button variant="secondary" onClick={onClose} disabled={busy}>
            Cancel
          </Button>
        </div>
      )}
      {preview.isError ? <p className="text-label text-danger">{(preview.error as Error).message}</p> : null}
      {apply.isError ? <p className="text-label text-danger">{(apply.error as Error).message}</p> : null}
    </div>
  );
}

// ---- undo ----------------------------------------------------------------------

function RecentChanges({ data }: { data: TagsResponse }) {
  const undo = useTagUndo();
  const [msg, setMsg] = useState<string | null>(null);
  return (
    <section className="space-y-2">
      <h2 className="text-section-title font-semibold text-ink">Recent changes</h2>
      <div className="rounded-lg border border-border bg-surface divide-y divide-rule">
        {data.undo.map((u) => (
          <div key={u.id} className="px-4 py-2 grid grid-cols-1 md:grid-cols-[auto_1fr_auto] gap-x-4 gap-y-1 items-center">
            <span className="font-mono text-mono-small text-muted-foreground tabular mono-words">{formatStamp(u.when)}</span>
            <span className="font-mono text-mono-small text-ink">
              {u.op === "remove" ? `Removed #${u.from_tag}` : `#${u.from_tag} → #${u.to_tag}`} <span className="text-muted-foreground tabular">· {plural(u.notes, "note")}</span>
            </span>
            <div className="md:justify-self-end">
              {data.editable ? (
                <Button
                  variant="text"
                  disabled={undo.isPending}
                  busy={undo.isPending && undo.variables === u.id}
                  onClick={() =>
                    undo.mutate(u.id, {
                      onSuccess: (r) => setMsg(`Restored ${plural(r.changed.length, "note")}${r.skipped.length ? `; ${r.skipped.length} changed since and left alone` : ""}.`),
                      onError: (e) => setMsg((e as Error).message),
                    })
                  }
                >
                  Undo
                </Button>
              ) : null}
            </div>
          </div>
        ))}
      </div>
      <p className="text-label text-muted-foreground">
        {msg ?? "The last ten changes. Undo puts a note back only when nothing else has written it since, so undo in order, newest first."}
      </p>
    </section>
  );
}
