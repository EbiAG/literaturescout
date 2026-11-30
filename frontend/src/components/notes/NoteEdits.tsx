import { X } from "lucide-react";
import { useId, useMemo, useState } from "react";
import { Button } from "@/components/Button";
import { TextArea, inputClass } from "@/components/Form";
import { ApiError } from "@/lib/api";
import { type NoteResponse, useNoteEdit } from "@/lib/papers";
import { useTags } from "@/lib/tags";
import { cn } from "@/lib/utils";

/**
 * The three edits the app allows on a note (DESIGN.md "Editing"):
 * the Key takeaways bullets, the topics and the reader's own My notes
 * section. Each is an inline form; a 409 means the file changed on disk and
 * the edit is dropped with a Reload offer rather than overwriting. `onDone(true)`
 * after a write, so the reader can say "Saved to file".
 */

export function EditMyNotes({ note, stem, text: initial, onDone }: { note: NoteResponse; stem: string; text: string; onDone: (saved: boolean) => void }) {
  const [text, setText] = useState(initial);
  const edit = useNoteEdit(stem);
  const conflict = edit.isError && edit.error instanceof ApiError && edit.error.status === 409;
  const lines = text.split("\n").length;
  return (
    <form
      className="space-y-2"
      onSubmit={(e) => {
        e.preventDefault();
        edit.mutate({ kind: "mynotes", text, mtime: note.mtime }, { onSuccess: () => onDone(true) });
      }}
    >
      <TextArea value={text} onChange={setText} rows={Math.min(24, Math.max(4, lines + 1))} aria-label="My notes" placeholder="Your own notes on this paper" className="max-w-[72ch]" />
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="primary" type="submit" busy={edit.isPending}>
          Save
        </Button>
        <Button variant="secondary" onClick={() => onDone(false)} disabled={edit.isPending}>
          Cancel
        </Button>
        <span className="text-label text-muted-foreground">Saved at the end of the note, as its My notes section.</span>
      </div>
      <EditError edit={edit} conflict={conflict} />
    </form>
  );
}

export function EditTakeaways({ note, stem, bullets, onDone }: { note: NoteResponse; stem: string; bullets: string[]; onDone: (saved: boolean) => void }) {
  const [text, setText] = useState(bullets.join("\n"));
  const edit = useNoteEdit(stem);
  const conflict = edit.isError && edit.error instanceof ApiError && edit.error.status === 409;
  return (
    <form
      className="space-y-2"
      onSubmit={(e) => {
        e.preventDefault();
        edit.mutate({ kind: "takeaways", bullets: text.split("\n"), mtime: note.mtime }, { onSuccess: () => onDone(true) });
      }}
    >
      <TextArea value={text} onChange={setText} rows={Math.max(3, text.split("\n").length + 1)} aria-label="Key takeaways, one per line" className="max-w-[72ch]" />
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="primary" type="submit" busy={edit.isPending}>
          Save
        </Button>
        <Button variant="secondary" onClick={() => onDone(false)} disabled={edit.isPending}>
          Cancel
        </Button>
        <span className="text-label text-muted-foreground">One bullet per line. Saved into the note file.</span>
      </div>
      <EditError edit={edit} conflict={conflict} />
    </form>
  );
}

/** DESIGN.md: tags match ignoring case, spaces, hyphens and underscores (`ColonySize` = `colony_size` = `colony-size`). */
function normTag(t: string): string {
  return t.replace(/^#/, "").toLowerCase().replace(/[\s_-]+/g, "");
}

/** A new tag is saved in kebab-case: `ColonySize` and `colony size` both become `colony-size`. */
function kebab(t: string): string {
  return t
    .trim()
    .replace(/^#/, "")
    .replace(/([a-z0-9])([A-Z])/g, "$1-$2")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "");
}

/** Edit distance, for "Similar existing tag" (`division-of-labor` vs `division-of-labour`). */
function distance(a: string, b: string): number {
  if (Math.abs(a.length - b.length) > 2) return 3;
  let prev = Array.from({ length: b.length + 1 }, (_, j) => j);
  for (let i = 1; i <= a.length; i++) {
    const cur = [i];
    for (let j = 1; j <= b.length; j++) cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
    prev = cur;
  }
  return prev[b.length];
}

type TagOption = { kind: "existing" | "similar" | "create"; tag: string };

/**
 * Tags as chips with a remove button, plus a search box over the tags already
 * used (the Tags API). Existing tags match ignoring case and separators; near
 * misses are offered as "Similar existing tag"; a new tag only through the
 * explicit "Create #tag-name" option, in kebab-case.
 */
export function EditTopics({ note, stem, topics, onDone }: { note: NoteResponse; stem: string; topics: string[]; onDone: (saved: boolean) => void }) {
  const [chips, setChips] = useState<string[]>(topics);
  const [q, setQ] = useState("");
  const [active, setActive] = useState<number | null>(null);
  const edit = useNoteEdit(stem);
  const vocab = useTags();
  const conflict = edit.isError && edit.error instanceof ApiError && edit.error.status === 409;
  const listId = useId();

  const options = useMemo<TagOption[]>(() => {
    const needle = normTag(q);
    if (!needle) return [];
    const have = new Set(chips.map(normTag));
    const all = (vocab.data?.rows ?? []).map((r) => r.tag).filter((t) => !have.has(normTag(t)));
    const matching = all.filter((t) => normTag(t).includes(needle));
    matching.sort((a, b) => Number(normTag(b) === needle) - Number(normTag(a) === needle) || Number(normTag(b).startsWith(needle)) - Number(normTag(a).startsWith(needle)) || a.localeCompare(b));
    const similar = needle.length >= 4 ? all.filter((t) => !normTag(t).includes(needle) && distance(normTag(t), needle) <= (needle.length >= 8 ? 2 : 1)) : [];
    const exact = (vocab.data?.rows ?? []).some((r) => normTag(r.tag) === needle) || have.has(needle);
    const name = kebab(q);
    return [
      ...matching.slice(0, 8).map((tag): TagOption => ({ kind: "existing", tag })),
      ...similar.slice(0, 3).map((tag): TagOption => ({ kind: "similar", tag })),
      ...(!exact && name ? [{ kind: "create", tag: name } as TagOption] : []),
    ];
  }, [q, chips, vocab.data]);
  // Enter picks the highlighted option; nothing is highlighted by default when only "Create" is offered
  const current = active ?? (options[0] && options[0].kind !== "create" ? 0 : null);

  const add = (o: TagOption) => {
    setChips((c) => (c.some((t) => normTag(t) === normTag(o.tag)) ? c : [...c, o.tag]));
    setQ("");
    setActive(null);
  };

  return (
    <form
      className="space-y-2"
      onSubmit={(e) => {
        e.preventDefault();
        edit.mutate({ kind: "topics", topics: chips, mtime: note.mtime }, { onSuccess: () => onDone(true) });
      }}
    >
      {chips.length ? (
        <ul className="flex flex-wrap gap-1.5" aria-label="Tags">
          {chips.map((t) => (
            <li key={t} className="inline-flex items-center h-7 pl-2 pr-0.5 rounded-sm border border-control bg-surface font-mono text-mono-small text-ink">
              #{t}
              <button
                type="button"
                onClick={() => setChips((c) => c.filter((x) => x !== t))}
                aria-label={`Remove #${t}`}
                title={`Remove #${t}`}
                className="ml-0.5 size-6 inline-flex items-center justify-center rounded-sm text-muted-foreground hover:text-ink hover:bg-neutral-soft"
              >
                <X className="size-3.5" aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-label text-muted-foreground">No tags yet</p>
      )}
      <div className="relative max-w-sm">
        <input
          type="search"
          role="combobox"
          aria-label="Add a tag"
          aria-expanded={options.length > 0}
          aria-controls={listId}
          aria-activedescendant={current != null ? `${listId}-${current}` : undefined}
          aria-autocomplete="list"
          placeholder="Add a tag"
          value={q}
          onChange={(e) => {
            setQ(e.target.value);
            setActive(null);
          }}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown" && options.length) {
              e.preventDefault();
              setActive(current == null ? 0 : Math.min(options.length - 1, current + 1));
            } else if (e.key === "ArrowUp" && options.length) {
              e.preventDefault();
              setActive(current == null ? options.length - 1 : Math.max(0, current - 1));
            } else if (e.key === "Enter") {
              // never submits the form from the search box
              e.preventDefault();
              if (current != null && options[current]) add(options[current]);
            } else if (e.key === "Escape" && q) {
              e.preventDefault();
              setQ("");
            }
          }}
          className={cn(inputClass, "font-mono text-mono-small")}
        />
        {options.length ? (
          <ul id={listId} role="listbox" aria-label="Tags to add" className="absolute z-20 mt-1 w-full rounded-md border border-control bg-surface py-1 shadow-sm">
            {options.map((o, i) => (
              <li
                key={`${o.kind}-${o.tag}`}
                id={`${listId}-${i}`}
                role="option"
                aria-selected={i === current}
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => add(o)}
                onMouseEnter={() => setActive(i)}
                className={cn("px-2.5 py-1.5 cursor-pointer flex items-baseline justify-between gap-3", i === current && "bg-neutral-soft")}
              >
                {o.kind === "create" ? (
                  <span className="text-body text-link">
                    Create <span className="font-mono text-mono-small">#{o.tag}</span>
                  </span>
                ) : (
                  <span className="font-mono text-mono-small text-ink">#{o.tag}</span>
                )}
                {o.kind === "similar" ? <span className="text-label text-muted-foreground">Similar existing tag</span> : null}
              </li>
            ))}
          </ul>
        ) : null}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="primary" type="submit" busy={edit.isPending}>
          Save
        </Button>
        <Button variant="secondary" onClick={() => onDone(false)} disabled={edit.isPending}>
          Cancel
        </Button>
        <span className="text-label text-muted-foreground">Zotero tags are edited in Zotero.</span>
      </div>
      <EditError edit={edit} conflict={conflict} />
    </form>
  );
}

function EditError({ edit, conflict }: { edit: ReturnType<typeof useNoteEdit>; conflict: boolean }) {
  if (!edit.isError) return null;
  return (
    <p className="text-label text-danger">
      {(edit.error as Error).message}{" "}
      {conflict ? (
        <button type="button" className="text-link hover:underline" onClick={() => window.location.reload()}>
          Reload
        </button>
      ) : null}
    </p>
  );
}
