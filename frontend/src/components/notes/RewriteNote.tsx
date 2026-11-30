import { useEffect, useState } from "react";
import { Loader2 } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/Button";
import { CollapsibleButton } from "@/components/Collapsible";
import { HighlightPdf, LogLink, highlightBox } from "@/components/papers/WriteNotes";
import { plural } from "@/lib/format";
import { MINUTES_PER_PAPER, type NoteResponse, type WriteItem, type WriteState, useWriteNotes, useWriteState } from "@/lib/papers";

/**
 * On a note's page, the Paper notes run for this paper (the run of Write
 * notes): Rewrite note writes the model's summary again (`rewrite`; My notes
 * is carried over, the old file kept in the app folder); Write summary, on
 * a note made from the reader's highlights alone, writes it into the note
 * (what the reader wrote goes under My notes). Shown when the paper is in
 * Zotero and notes can be written from the app.
 */
/** The sections the language model writes, as the note page names them (Key takeaways apart: the reader can keep it on a rewrite). */
const MODEL = ["What the paper reports", "Critical assessment", "Keywords and References"];
/** "The Key takeaways, What the paper reports and Critical assessment sections" (review P21) */
const sections = (names: string[]) => `The ${names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}` : names[0]} section${names.length > 1 ? "s" : ""}`;

export function useRewriteNote(note: NoteResponse, stem: string) {
  const key = note.zotero_key;
  const rewrite = note.meta.summary; // a note without the summary gets Write summary
  const write = useWriteState(Boolean(key) && !note.meta.reading_file); // an older `_reading` file is not rewritten
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [startedHere, setStartedHere] = useState(false); // the outcome shows for a run started on this page
  const w = write.data;
  const run = w?.run;
  // this page's kind of run for this paper (a Write summary run started here stays this page's once the note has the summary)
  const mine = Boolean(run && (run.rewrite === rewrite || startedHere) && run.items.some((i) => i.key === key));
  const mode = startedHere && run ? run.rewrite : rewrite;
  const finished = mine ? run?.finished : null;
  // the run ended: the note on the page is the new one
  useEffect(() => {
    if (!finished) return;
    void qc.invalidateQueries({ queryKey: ["note", stem] });
    void qc.invalidateQueries({ queryKey: ["papers"] });
  }, [finished, stem, qc]);

  if (!key || note.meta.reading_file || !w?.available) return { toggle: null, panel: null };
  if (mine && run && !run.finished) {
    return {
      toggle: (
        <span className="inline-flex items-center gap-x-3 gap-y-1 flex-wrap text-label">
          <span className="inline-flex items-center gap-1.5 text-muted-foreground">
            <Loader2 className="size-3.5 animate-spin" aria-hidden />
            {mode ? "Rewriting this note" : "Writing the summary"}
          </span>
          <LogLink />
        </span>
      ),
      panel: null,
    };
  }
  const toggle = (
    <CollapsibleButton open={open} onToggle={() => setOpen((o) => !o)} controls="rewrite-note">
      {mode ? "Rewrite note" : "Write summary"}
    </CollapsibleButton>
  );
  const outcome = startedHere && mine && run?.finished ? run.items.find((i) => i.key === key) : undefined;
  const close = () => {
    setOpen(false);
    setStartedHere(false);
  };
  const panel = open ? <RewritePanel write={w} zoteroKey={key} rewrite={mode} mine={mine} done={outcome} onStarted={() => setStartedHere(true)} onClose={close} /> : null;
  return { toggle, panel };
}

function RewritePanel({
  write,
  zoteroKey,
  rewrite,
  mine,
  done,
  onStarted,
  onClose,
}: {
  write: WriteState;
  zoteroKey: string;
  /** Rewrite note (the note has the summary); else Write summary */
  rewrite: boolean;
  mine: boolean;
  done: WriteItem | undefined;
  onStarted: () => void;
  onClose: () => void;
}) {
  const start = useWriteNotes();
  const [ticked, setHighlights] = useState<boolean | null>(null); // Highlight the PDF, for this run; the Highlights setting is the default
  const box = highlightBox(write);
  const highlights = ticked ?? write.pdf_highlights;
  const [keepEdits, setKeepEdits] = useState(false); // Keep the Key takeaways section and the tags (both editable on this page)
  const busyElsewhere = write.running && !mine;
  const rows: [string, string][] = rewrite
    ? [
        ["Replaced", keepEdits ? `${sections(MODEL)}, and the language model's highlights` : `${sections(["Key takeaways", ...MODEL])}, the tags, and the language model's highlights`],
        ["Kept", keepEdits ? `${sections(["My notes", "Key takeaways"])}, the tags, and your highlights and comments` : `${sections(["My notes"])}, and your highlights and comments`],
      ]
    : [
        ["Added", `${sections(["Key takeaways", ...MODEL])}, the tags, and the language model's highlights`],
        ["Kept", "Your highlights and comments, and anything you wrote in this note, in the My notes section"],
      ];
  const verb = rewrite ? "Rewrite the note" : "Write the summary";
  return (
    <section id="rewrite-note" className="rounded-md border border-rule bg-bg px-3.5 py-3 space-y-3 text-body">
      <p className="text-ink-2">
        {rewrite ? "The language model writes this note again from the PDF" : "The language model writes the summary into this note from the PDF"}, in about {plural(MINUTES_PER_PAPER, "minute")}.
      </p>
      <dl className="grid grid-cols-[6.5rem_minmax(0,1fr)] gap-x-3 gap-y-1 max-w-[72ch]">
        {rows.map(([dt, dd]) => (
          <div key={dt} className="contents">
            <dt className="text-label text-muted-foreground pt-0.5">{dt}</dt>
            <dd className="text-ink-2">{dd}</dd>
          </div>
        ))}
      </dl>
      {!done ? (
        <div className="space-y-1.5">
          {rewrite ? (
            <label className="flex items-center gap-2 text-label text-ink">
              <input type="checkbox" checked={keepEdits} disabled={start.isPending} onChange={(e) => setKeepEdits(e.target.checked)} className="size-4 accent-[var(--accent)]" />
              Keep the Key takeaways section and the tags as they are
            </label>
          ) : null}
          {box ? (
            <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
              <HighlightPdf on={highlights} onChange={setHighlights} disabled={start.isPending} />
              <span className="text-label text-muted-foreground">
                {!highlights
                  ? "The PDF keeps the highlights it has."
                  : rewrite
                    ? "Replaces the language model's highlights on the PDF that have no comment."
                    : "The language model's highlights go on the PDF beside yours."}
              </span>
            </div>
          ) : null}
        </div>
      ) : null}
      <p className="text-label text-muted-foreground">A copy of the note as it is now is kept for 30 days.</p>
      <div className="flex flex-wrap items-center gap-2">
        {!done ? (
          <Button
            variant="primary"
            busy={start.isPending}
            disabled={busyElsewhere}
            onClick={() =>
              start.mutate(
                { keys: [zoteroKey], rewrite: rewrite || undefined, keep_edits: rewrite ? keepEdits : undefined, highlights: box ? highlights : undefined },
                { onSuccess: onStarted },
              )
            }
          >
            {rewrite ? "Rewrite note" : "Write summary"}
          </Button>
        ) : null}
        <Button variant="secondary" disabled={start.isPending} onClick={onClose}>
          {done ? "Close" : "Cancel"}
        </Button>
        {busyElsewhere ? <span className="text-label text-muted-foreground">Paper notes is running. {verb} once it has finished.</span> : null}
        {done?.state === "written" ? <span className="text-label text-success font-medium">{rewrite ? "Rewritten" : "Written"}</span> : null}
        {done?.state === "failed" ? <span className="text-label text-danger">{done.reason ?? (rewrite ? "Not rewritten" : "Not written")}</span> : null}
        {done ? <LogLink /> : null}
        {start.error ? <span className="text-label text-danger">{(start.error as Error).message}</span> : null}
      </div>
    </section>
  );
}
