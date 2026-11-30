import { useState } from "react";
import { Button } from "@/components/Button";
import { CollapsibleButton } from "@/components/Collapsible";
import { plural } from "@/lib/format";
import { type RenamePlan, useApplyRenames, useRenames } from "@/lib/papers";

/**
 * Rename notes to their citekeys. After a
 * clean-up of the Zotero library a paper's citekey can differ from its note's
 * file name; this lists those notes and renames them in one step, with their
 * links in the notes and digests and their image highlights. Shown only when
 * there is something to rename.
 */
export function useRenameNotes() {
  const plan = useRenames();
  const [open, setOpen] = useState(false);
  const relinks = plan.data?.relinks ?? [];
  const n = plan.data ? plan.data.renames.length + plan.data.skipped.length + relinks.length : 0;
  const toggle = n ? (
    <CollapsibleButton open={open} onToggle={() => setOpen((o) => !o)} controls="rename-notes">
      {plan.data!.renames.length || plan.data!.skipped.length ? `Rename notes (${plan.data!.renames.length})` : `Update links (${relinks.length})`}
    </CollapsibleButton>
  ) : null;
  const panel = n && open && plan.data ? <RenamePanel plan={plan.data} onClose={() => setOpen(false)} /> : null;
  return { toggle, panel };
}

function RenamePanel({ plan, onClose }: { plan: RenamePlan; onClose: () => void }) {
  const apply = useApplyRenames();
  const ready = plan.renames;
  const relinks = plan.relinks ?? [];
  const done = apply.data;
  return (
    <section id="rename-notes" className="rounded-md border border-rule bg-bg px-3.5 py-3 space-y-3 text-body">
      {ready.length || plan.skipped.length ? (
        <p className="text-ink-2 max-w-[72ch]">
          These notes are named after a citekey their paper no longer has in Zotero. Renaming them also updates every link to them in your notes and digests, and their image
          highlights.
        </p>
      ) : null}
      {ready.length ? (
        <ul className="space-y-1">
          {ready.map((r) => (
            <li key={r.stem} className="flex flex-wrap items-baseline gap-x-2">
              <span className="font-mono text-mono-small text-muted-foreground">{r.stem}</span>
              <span className="text-muted-foreground" aria-hidden>
                →
              </span>
              <span className="font-mono text-mono-small text-ink">{r.new}</span>
              <span className="text-label text-muted-foreground tabular">
                {[r.links ? plural(r.links, "link") : null, r.images ? plural(r.images, "image") : null].filter(Boolean).join(", ")}
              </span>
            </li>
          ))}
        </ul>
      ) : null}
      {plan.skipped.length ? (
        <div className="space-y-1">
          <p className="text-label text-muted-foreground">Not renamed now:</p>
          <ul className="space-y-1">
            {plan.skipped.map((r) => (
              <li key={r.stem} className="flex flex-wrap items-baseline gap-x-2">
                <span className="font-mono text-mono-small text-muted-foreground">{r.stem}</span>
                <span className="text-muted-foreground" aria-hidden>
                  →
                </span>
                <span className="font-mono text-mono-small text-ink-2">{r.new}</span>
                <span className="text-label text-danger">{r.problem}</span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {relinks.length ? (
        <div className="space-y-1">
          <p className="text-ink-2 max-w-[72ch]">These papers have no note, and their citekey changed in Zotero. The links to them in your notes and digests follow the new citekey.</p>
          <ul className="space-y-1">
            {relinks.map((r) => (
              <li key={r.old} className="flex flex-wrap items-baseline gap-x-2">
                <span className="font-mono text-mono-small text-muted-foreground">{r.old}</span>
                <span className="text-muted-foreground" aria-hidden>
                  →
                </span>
                <span className="font-mono text-mono-small text-ink">{r.new}</span>
                <span className="text-label text-muted-foreground tabular">{plural(r.links, "link")}</span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      <div className="flex flex-wrap items-center gap-2">
        {ready.length || relinks.length ? (
          <Button variant="primary" busy={apply.isPending} onClick={() => apply.mutate({ stems: ready.map((r) => r.stem), relinks: relinks.map((r) => r.old) })}>
            {ready.length ? `Rename ${plural(ready.length, "note")}${relinks.length ? ` and update ${plural(relinks.length, "paper's links", "papers' links")}` : ""}` : `Update ${plural(relinks.length, "paper's links", "papers' links")}`}
          </Button>
        ) : null}
        <Button variant="secondary" disabled={apply.isPending} onClick={onClose}>
          {done ? "Close" : "Cancel"}
        </Button>
        {done ? (
          <span className="text-label text-success font-medium">
            {done.renamed ? `Renamed ${plural(done.renamed, "note")}, ` : ""}
            {plural(done.links, "link")} updated
          </span>
        ) : null}
        {apply.error ? <span className="text-label text-danger">{(apply.error as Error).message}</span> : null}
      </div>
      {done?.problems.length ? (
        <ul className="text-label text-danger space-y-0.5">
          {done.problems.map((p) => (
            <li key={p}>{p}</li>
          ))}
        </ul>
      ) : null}
    </section>
  );
}
