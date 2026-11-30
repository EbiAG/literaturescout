import { ChevronDown } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Button } from "@/components/Button";
import { PaperTitle } from "@/components/PaperTitle";
import { CollapsibleButton } from "@/components/Collapsible";
import { Blocks, Callout, Swatch } from "@/components/notes/Blocks";
import { HighlightGroupView, HighlightImageView, buildHighlights, type HighlightsModel } from "@/components/notes/Highlights";
import { Inline, type InlineContext } from "@/components/notes/Inline";
import { EditMyNotes, EditTakeaways, EditTopics } from "@/components/notes/NoteEdits";
import { useRewriteNote } from "@/components/notes/RewriteNote";
import { categoryFromName, stripEmoji } from "@/lib/categories";
import { type Block, parseMarkdown, splitSections } from "@/lib/markdown";
import { linkedAppName, type NoteResponse, useOpenNote } from "@/lib/papers";
import { TagRows } from "@/pages/Papers";
import { useIsPhone } from "@/lib/useMediaQuery";
import { cn } from "@/lib/utils";
import { TwoColumn } from "@/components/layout/TwoColumn";

/**
 * The rendered paper note (DESIGN.md "Note reader", contracts/paper-note.md).
 * Left: contents. Main (max 780 px): header, abstract, key takeaways,
 * highlights by colour, then the generated parts, each collapsible.
 */
type Editable = "takeaways" | "topics" | "mynotes";
type Part = { id: string; title: string; kind: "abstract" | "takeaways" | "highlights" | "mynotes" | "section"; blocks: Block[]; defaultOpen: boolean };

export function NoteReader({ note, stem }: { note: NoteResponse; stem: string }) {
  const isPhone = useIsPhone();
  const ctx = useMemo<InlineContext>(
    () => ({ links: note.links, attachmentsBase: note.attachments_base, tagHref: (t) => `/papers?tag=${encodeURIComponent(t)}` }),
    [note.links, note.attachments_base],
  );
  const model = useMemo(() => buildModel(note.text), [note.text]);
  const [open, setOpen] = useState<Record<string, boolean>>(() => Object.fromEntries(model.parts.map((p) => [p.id, p.defaultOpen])));
  const [editing, setEditingState] = useState<Editable | null>(null);
  // the part just written to the note file, for a green "Saved to file" beside it
  const [saved, setSaved] = useState<Editable | null>(null);
  const setEditing = (part: Editable | null) => {
    setSaved(null);
    setEditingState(part);
  };
  const done = (part: Editable) => (wrote: boolean) => {
    setEditingState(null);
    setSaved(wrote ? part : null);
  };
  const savedMark = (part: Editable) => (saved === part ? <span className="text-label text-success">Saved to file</span> : null);
  const [groupsOpen, setGroupsOpen] = useState<Record<string, boolean>>({});
  const [tocOpen, setTocOpen] = useState(false);
  const rewrite = useRewriteNote(note, stem); // Rewrite note: the model writes this summary note again

  const toggle = (id: string) => setOpen((o) => ({ ...o, [id]: !o[id] }));
  const jump = useCallback((id: string, groupId?: string) => {
    setOpen((o) => ({ ...o, [id]: true }));
    if (groupId) setGroupsOpen((g) => ({ ...g, [groupId]: true }));
    setTocOpen(false);
    history.replaceState(null, "", `#${groupId ?? id}`);
    requestAnimationFrame(() => document.getElementById(groupId ?? id)?.scrollIntoView({ behavior: "smooth", block: "start" }));
  }, []);
  // Deep link: /papers/<stem>#<part id> or #hl-<group> opens that part (also used by the contents list).
  useEffect(() => {
    const hash = decodeURIComponent(window.location.hash.replace(/^#/, ""));
    if (!hash) return;
    const group = model.highlights.groups.find((g) => g.id === hash);
    const hlPart = model.parts.find((p) => p.kind === "highlights");
    if (group && hlPart) return jump(hlPart.id, group.id);
    const part = model.parts.find((p) => p.id === hash);
    if (part) return jump(part.id);
    const owner = Object.entries(model.subsections).find(([, subs]) => subs.some((x) => x.id === hash));
    if (owner) jump(owner[0], hash);
  }, [model, jump]);
  const allGroupsOpen = model.highlights.groups.length > 0 && model.highlights.groups.every((g) => groupsOpen[g.id]);
  const setAllGroups = (v: boolean) => setGroupsOpen(Object.fromEntries(model.highlights.groups.map((g) => [g.id, v])));

  const m = note.meta;
  const toc = (
    <Contents model={model} onJump={jump} />
  );

  const side = (
    <>
      <Link to="/papers" className="inline-flex items-center gap-1 text-button font-medium no-underline hover:underline min-h-8">
        ← All papers
      </Link>
      {isPhone ? (
        <div className="mt-3 rounded-md border border-border bg-surface">
          <button type="button" onClick={() => setTocOpen((o) => !o)} aria-expanded={tocOpen} className="w-full flex items-center justify-between px-4 min-h-touch text-row-title font-semibold text-ink">
            Contents
            <ChevronDown aria-hidden className={cn("size-4 text-muted-foreground transition-transform motion-reduce:transition-none", !tocOpen && "-rotate-90")} />
          </button>
          {tocOpen ? <div className="px-4 pb-3">{toc}</div> : null}
        </div>
      ) : (
        <div className="mt-6 sticky top-6">{toc}</div>
      )}
    </>
  );

  return (
    <TwoColumn side={side} sideLabel="Contents">
      <article className="min-w-0 max-w-reading-max space-y-6">
        <header className="space-y-2.5">
          <div className="font-mono text-mono-small text-muted-foreground flex flex-wrap gap-x-3">
            {m.citekey ? <span>{m.citekey}</span> : null}
            {m.created ? <span>Created {formatCreated(m.created)}</span> : null}
          </div>
          <h1 className="text-note-title font-semibold text-ink">
            {note.doi_url ? (
              <a href={note.doi_url} target="_blank" rel="noreferrer" className="text-ink no-underline hover:text-link hover:underline">
                <PaperTitle title={m.title ?? stem} />
              </a>
            ) : (
              (m.title ?? stem)
            )}
          </h1>
          {m.authors.length ? <p className="text-body text-ink-2">{m.authors.join(", ")}</p> : null}
          <p className="text-body text-muted-foreground">
            {[m.publisher, m.year ? String(m.year) : null].filter(Boolean).join(" · ")}
            {m.collections.length ? `${m.publisher || m.year ? " · " : ""}Collection ${m.collections.join(", ")}` : ""}
          </p>
          <div className="flex flex-wrap items-center gap-x-3 gap-y-2 pt-1">
            {note.zotero_url ? (
              <Button variant="secondary" onClick={() => (window.location.href = note.zotero_url!)}>
                Open in Zotero
              </Button>
            ) : null}
            <OpenNote note={note} stem={stem} />
            {note.doi_url ? (
              // the paper's citing papers on Semantic Scholar, from the DOI alone (as in the note's Info line)
              <Button variant="secondary" onClick={() => window.open(citedByUrl(note.doi_url!), "_blank", "noopener")}>
                Cited by
              </Button>
            ) : null}
            {rewrite.toggle}
          </div>
          {rewrite.panel}
          {editing === "topics" ? (
            // only the note's own tags are edited; the Zotero tags stay as they are above the editor
            <div className="space-y-2">
              {note.tags_mode !== "topics" ? <TagRows zoteroTags={note.zotero_tags} topics={[]} tagHref={(t) => `/papers?tag=${encodeURIComponent(t)}`} /> : null}
              <EditTopics note={note} stem={stem} topics={m.topics} onDone={done("topics")} />
            </div>
          ) : (
            // Edit tags at the end of the note's own Tags row, on its baseline
            <TagRows
              zoteroTags={note.zotero_tags}
              topics={m.topics}
              tagHref={(t) => `/papers?tag=${encodeURIComponent(t)}`}
              mode={note.tags_mode}
              after={
                note.editable ? (
                  <>
                    <Button variant="text" className="shrink-0" onClick={() => setEditing("topics")}>
                      Edit tags
                    </Button>
                    {savedMark("topics")}
                  </>
                ) : undefined
              }
            />
          )}
        </header>

        {model.parts.map((p) => {
          if (p.kind === "abstract" || p.id === "reference" || p.id === "zotero-notes") {
            return (
              <section key={p.id} id={p.id} className="scroll-mt-4">
                <CollapsibleButton open={!!open[p.id]} onToggle={() => toggle(p.id)} className="text-ink text-card-title font-semibold min-h-8">
                  {p.title}
                </CollapsibleButton>
                {open[p.id] ? <Blocks blocks={p.blocks} ctx={ctx} className="mt-2" /> : null}
              </section>
            );
          }
          if (p.kind === "takeaways") {
            const list = p.blocks.find((b) => b.type === "list");
            const items = list && list.type === "list" ? list.items.filter((it) => it.text.trim()) : [];
            return (
              <section key={p.id} id={p.id} className="scroll-mt-4 space-y-2">
                <div className="flex flex-wrap items-baseline gap-x-3">
                  <h2 className="text-section-title font-semibold text-ink">Key takeaways</h2>
                  {note.editable && editing !== "takeaways" ? (
                    <Button variant="text" onClick={() => setEditing("takeaways")}>
                      Edit
                    </Button>
                  ) : null}
                  {savedMark("takeaways")}
                </div>
                {editing === "takeaways" ? (
                  <EditTakeaways note={note} stem={stem} bullets={items.map((it) => it.text)} onDone={done("takeaways")} />
                ) : items.length ? (
                  <Blocks blocks={[{ type: "list", ordered: false, items }]} ctx={ctx} />
                ) : (
                  <p className="rounded-md border border-dashed border-border px-4 py-3 text-muted-foreground">
                    No takeaways written yet. {note.editable ? "Use Edit to add them." : note.open_url || note.open_default ? "Add them in your notes app." : ""}
                  </p>
                )}
              </section>
            );
          }
          if (p.kind === "highlights") {
            const h = model.highlights;
            return (
              <section key={p.id} id={p.id} className="scroll-mt-4 space-y-1">
                {h.groups.length ? (
                  // the heading opens every group (or closes them all when all are open)
                  <h2>
                    <CollapsibleButton
                      open={allGroupsOpen}
                      onToggle={() => setAllGroups(!allGroupsOpen)}
                      controls={h.groups.map((g) => `${g.id}-body`).join(" ")}
                      className="text-ink text-section-title font-semibold min-h-8"
                    >
                      Highlights
                      {h.total ? <span className="ml-2 text-body font-normal text-muted-foreground tabular">{h.total} from the PDF</span> : null}
                    </CollapsibleButton>
                  </h2>
                ) : (
                  <div className="flex flex-wrap items-baseline gap-x-3">
                    <h2 className="text-section-title font-semibold text-ink">Highlights</h2>
                    {h.total ? <span className="text-body text-muted-foreground tabular">{h.total} from the PDF</span> : null}
                  </div>
                )}
                {h.empty && !h.groups.length ? <p className="text-muted-foreground italic">No highlights yet.</p> : null}
                {h.groups.map((g) => (
                  <HighlightGroupView key={g.id} group={g} open={!!groupsOpen[g.id]} onToggle={() => setGroupsOpen((o) => ({ ...o, [g.id]: !o[g.id] }))} ctx={ctx} />
                ))}
                {h.images.length ? (
                  <div className="space-y-4 pt-3">
                    {h.images.map((img) => (
                      <HighlightImageView key={img.id} img={img} ctx={ctx} />
                    ))}
                  </div>
                ) : null}
                {h.rest.length ? <Blocks blocks={h.rest} ctx={ctx} className="pt-3 text-ink-2" /> : null}
              </section>
            );
          }
          if (p.kind === "mynotes") {
            return (
              <section key={p.id} id={p.id} className="scroll-mt-4 space-y-2 border-t border-rule pt-4">
                <div className="flex flex-wrap items-baseline gap-x-3">
                  <h2 className="text-section-title font-semibold text-ink">My notes</h2>
                  {note.editable && editing !== "mynotes" ? (
                    <Button variant="text" onClick={() => setEditing("mynotes")}>
                      Edit
                    </Button>
                  ) : null}
                  {savedMark("mynotes")}
                </div>
                {editing === "mynotes" ? <EditMyNotes note={note} stem={stem} text={note.my_notes ?? ""} onDone={done("mynotes")} /> : <Blocks blocks={p.blocks} ctx={ctx} />}
              </section>
            );
          }
          return (
            <section key={p.id} id={p.id} className="scroll-mt-4 border-t border-rule pt-4">
              <CollapsibleButton open={!!open[p.id]} onToggle={() => toggle(p.id)} className="text-ink text-section-title font-semibold min-h-8">
                {p.title}
              </CollapsibleButton>
              {open[p.id] ? <Blocks blocks={p.blocks} ctx={ctx} className="mt-3" /> : null}
            </section>
          );
        })}
        {model.extra.length ? <Blocks blocks={model.extra} ctx={ctx} /> : null}
        {note.editable && note.my_notes === null ? (
          <section id="my-notes" className="scroll-mt-4 border-t border-rule pt-4 space-y-2">
            {editing === "mynotes" ? (
              <>
                <h2 className="text-section-title font-semibold text-ink">My notes</h2>
                <EditMyNotes note={note} stem={stem} text="" onDone={done("mynotes")} />
              </>
            ) : (
              <Button variant="text" onClick={() => setEditing("mynotes")}>
                Add my notes
              </Button>
            )}
          </section>
        ) : null}
      </article>
    </TwoColumn>
  );
}

// ---- model -----------------------------------------------------------------

type Model = { parts: Part[]; highlights: HighlightsModel; extra: Block[]; subsections: Record<string, { id: string; title: string }[]> };

function buildModel(text: string): Model {
  const blocks = parseMarkdown(text);
  const sections = splitSections(blocks);
  const parts: Part[] = [];
  const extra: Block[] = [];
  let highlights: HighlightsModel = { groups: [], images: [], rest: [], total: 0, empty: true };
  const subsections: Record<string, { id: string; title: string }[]> = {};

  for (const s of sections) {
    if (!s.heading) {
      // before the first `##`: the H1 title (shown from meta), the Zotero header callouts
      const abstract = s.blocks.filter((b) => b.type === "callout" && b.kind === "abstract");
      const others = s.blocks.filter((b) => !(b.type === "heading" && b.level === 1) && !(b.type === "callout" && b.kind === "abstract"));
      const info = others.filter((b) => b.type === "callout" && b.kind === "info");
      const notes = others.filter((b) => !(b.type === "callout" && b.kind === "info"));
      if (abstract.length) parts.push({ id: "abstract", title: "Abstract", kind: "abstract", blocks: abstract.flatMap((b) => (b.type === "callout" ? b.body : [])), defaultOpen: false });
      if (info.length) parts.push({ id: "reference", title: "Reference", kind: "section", blocks: info.flatMap((b) => (b.type === "callout" ? b.body : [])), defaultOpen: false });
      if (notes.length) parts.push({ id: "zotero-notes", title: "Zotero notes", kind: "section", blocks: notes, defaultOpen: false });
      continue;
    }
    const title = stripEmoji(s.heading.text) || s.heading.text;
    const key = title.toLowerCase();
    if (key.startsWith("key takeaways")) {
      parts.push({ id: s.heading.id, title, kind: "takeaways", blocks: s.blocks, defaultOpen: true });
    } else if (key.startsWith("highlights")) {
      highlights = buildHighlights(s.blocks);
      parts.push({ id: s.heading.id, title, kind: "highlights", blocks: s.blocks, defaultOpen: true });
    } else if (key === "my notes") {
      parts.push({ id: s.heading.id, title, kind: "mynotes", blocks: s.blocks, defaultOpen: true });
    } else {
      parts.push({ id: s.heading.id, title: title.replace(/\s*&\s*/g, " and "), kind: "section", blocks: s.blocks, defaultOpen: false });
      subsections[s.heading.id] = s.blocks.filter((b) => b.type === "heading").map((b) => (b.type === "heading" ? { id: b.id, title: stripEmoji(b.text) || b.text } : { id: "", title: "" }));
    }
  }
  return { parts, highlights, extra, subsections };
}

function Contents({ model, onJump }: { model: Model; onJump: (id: string, groupId?: string) => void }) {
  return (
    <nav aria-label="On this note" className="space-y-1">
      <div className="text-label text-muted-foreground mb-2">On this note</div>
      <ul className="space-y-0.5">
        {model.parts.map((p) => (
          <li key={p.id}>
            <button type="button" onClick={() => onJump(p.id)} className="text-left text-body text-ink hover:text-link min-h-8 w-full">
              {p.title}
            </button>
            {p.kind === "highlights" && model.highlights.groups.length ? (
              <ul className="pl-3 space-y-0.5">
                {model.highlights.groups.map((g) => (
                  <li key={g.id}>
                    <button type="button" onClick={() => onJump(p.id, g.id)} className="flex items-center gap-2 w-full text-left text-body text-ink-2 hover:text-link min-h-8">
                      {g.category ? <Swatch category={g.category} /> : <span className="inline-block size-3 rounded-sm bg-control" aria-hidden />}
                      <span className="flex-1 min-w-0 truncate">{g.name}</span>
                      <span className="font-mono text-mono-small text-muted-foreground tabular">{g.count}</span>
                    </button>
                  </li>
                ))}
              </ul>
            ) : null}
            {p.kind === "section" && model.subsections[p.id]?.length ? (
              <ul className="pl-3 space-y-0.5">
                {model.subsections[p.id].map((s) => {
                  const cat = categoryFromName(s.title);
                  return (
                    <li key={s.id}>
                      <button type="button" onClick={() => onJump(p.id, s.id)} className="flex items-center gap-2 w-full text-left text-body text-ink-2 hover:text-link min-h-8">
                        {cat ? <Swatch category={cat} /> : <span className="inline-block size-3" aria-hidden />}
                        <span className="flex-1 min-w-0 truncate">{s.title}</span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            ) : null}
          </li>
        ))}
      </ul>
    </nav>
  );
}

/** Same link as `layout.cited_by_link`: Semantic Scholar redirects a DOI to the paper's page. */
function citedByUrl(doiUrl: string): string {
  const doi = doiUrl.replace(/^https?:\/\/(dx\.)?doi\.org\//i, "");
  return `https://api.semanticscholar.org/DOI:${doi.replace(/\(/g, "%28").replace(/\)/g, "%29").replace(/ /g, "%20")}#citing-papers`;
}

function formatCreated(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}

// Re-export for the Papers page's fallback rendering of unknown notes.
export { Callout, Inline };

/** Open in (Settings → Notes folder): a Linked app link, or the system's default app through the server. */
function OpenNote({ note, stem }: { note: NoteResponse; stem: string }) {
  const open = useOpenNote();
  if (note.open_url) {
    const app = linkedAppName(note.open_url);
    return (
      <Button variant="secondary" onClick={() => (window.location.href = note.open_url!)}>
        {app ? `Open in ${app}` : "Open in notes app"}
      </Button>
    );
  }
  if (!note.open_default) return null;
  return (
    <>
      <Button variant="secondary" busy={open.isPending} onClick={() => open.mutate(stem)}>
        Open in default app
      </Button>
      {open.isError ? <span className="text-label text-danger">{(open.error as Error).message}</span> : null}
    </>
  );
}
