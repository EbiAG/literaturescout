import { useState } from "react";
import { Link } from "react-router-dom";
import { Loader2 } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/Button";
import { PaperTitle } from "@/components/PaperTitle";
import { plural } from "@/lib/format";
import {
  type Candidate,
  MAX_PICKS,
  MINUTES_PER_PAPER,
  type PaperRow,
  type WriteState,
  useWriteCheck,
  useWriteNotes,
} from "@/lib/papers";
import { useZoteroRefresh } from "@/lib/status";
import { cn } from "@/lib/utils";

/**
 * Write notes on the Papers page. Show No note lists the papers
 * of the Zotero library that are not on the list; ticking one checks it with
 * Zotero and picks it; Write notes beside Search starts Paper notes for the
 * picks. The run's papers then show on the list with their badges.
 */

const LOG = "/settings/jobs?log=papernotes";

/** The picks, kept across searches, and the check each tick runs first. */
export function useWritePicks() {
  const [picks, setPicks] = useState<Candidate[]>([]);
  // key -> true while Zotero is asked, else why the paper cannot be picked
  const [checks, setChecks] = useState<Record<string, true | string>>({});
  const check = useWriteCheck();
  const settle = (key: string, reason: string | null) =>
    setChecks((s) => {
      const next = { ...s };
      if (reason) next[key] = reason;
      else delete next[key];
      return next;
    });
  const toggle = (c: Candidate) => {
    if (picks.some((p) => p.key === c.key)) {
      setPicks((ps) => ps.filter((p) => p.key !== c.key));
      return;
    }
    setChecks((s) => ({ ...s, [c.key]: true }));
    check
      .mutateAsync([c.key])
      .then(([r]) => {
        settle(
          c.key,
          r?.ok ? null : (r?.reason ?? "Could not check this paper"),
        );
        if (r?.ok)
          setPicks((ps) =>
            ps.length >= MAX_PICKS || ps.some((p) => p.key === c.key)
              ? ps
              : [...ps, c],
          );
      })
      .catch((e: Error) => settle(c.key, e.message));
  };
  return { picks, checks, toggle, clear: () => (setPicks([]), setChecks({})) };
}

/** Beside Search: Write notes (n) for the picks, or the running run (what ticking does is the note on Search's label). */
export function WriteAction({
  write,
  picks,
  onStarted,
}: {
  write: WriteState | null;
  picks: Candidate[];
  onStarted: () => void;
}) {
  const start = useWriteNotes();
  const [started, setStarted] = useState(false); // a run started from this page: its outcome shows here when it ends
  const [ticked, setHighlights] = useState<boolean | null>(null); // Highlight the PDF, for this run; the Highlights setting is the default
  if (!write?.available) return null;
  const box = highlightBox(write);
  const highlights = ticked ?? write.pdf_highlights;
  const wrap =
    "flex flex-wrap items-center gap-x-3 gap-y-1 min-h-control text-label max-sm:basis-full"; // under Search on a phone
  if (write.running) {
    return (
      <div className={wrap}>
        <span className="inline-flex items-center gap-1.5 text-muted-foreground">
          <Loader2 className="size-3.5 animate-spin" aria-hidden />
          Paper notes is running
        </span>
        <LogLink />
      </div>
    );
  }
  if (picks.length) {
    return (
      <div className={wrap}>
        <Button
          variant="primary"
          busy={start.isPending}
          onClick={() =>
            start.mutate(
              {
                keys: picks.map((p) => p.key),
                highlights: box ? highlights : undefined,
              },
              {
                onSuccess: () => {
                  setStarted(true);
                  onStarted();
                },
              },
            )
          }
        >
          Write notes ({picks.length})
        </Button>
        <span className="text-muted-foreground tabular">
          about {picks.length * MINUTES_PER_PAPER} min
        </span>
        {box ? <HighlightPdf on={highlights} onChange={setHighlights} /> : null}
        {start.error ? (
          <span className="text-danger">{(start.error as Error).message}</span>
        ) : null}
      </div>
    );
  }
  const run = write.run;
  if (started && run?.finished) {
    const written = run.items.filter((i) => i.state === "written").length;
    const failed = run.items.filter((i) => i.state === "failed").length;
    return (
      <div className={wrap}>
        {written ? (
          <span className="text-success font-medium">
            {plural(written, "note")} written
          </span>
        ) : null}
        {failed ? (
          <span className="text-danger font-medium">{failed} failed</span>
        ) : null}
        <LogLink />
      </div>
    );
  }
  return null;
}

/** Highlight the PDF is offered unless the Highlights setting is Off (review P7); an older server says only `pdf_highlights`. */
export function highlightBox(write: WriteState): boolean {
  return write.highlights ? write.highlights !== "off" : write.pdf_highlights;
}

/** Highlight the PDF: an option of this run (DESIGN.md: a checkbox, never a setting). Ticked when Highlights is
 *  In the note and on the PDF, unticked when In the note; hidden when Off. */
export function HighlightPdf({
  on,
  onChange,
  disabled,
}: {
  on: boolean;
  onChange: (on: boolean) => void;
  disabled?: boolean;
}) {
  return (
    <label
      className="inline-flex items-center gap-2 text-label text-ink"
      title="Adds the language model's passages to the PDF in Zotero. Deselected, they are in the note only."
    >
      <input
        type="checkbox"
        checked={on}
        disabled={disabled}
        onChange={(e) => onChange(e.target.checked)}
        className="size-4 accent-[var(--accent)]"
      />
      Highlight the PDF
    </label>
  );
}

export function LogLink() {
  return (
    <Link to={LOG} className="text-link no-underline hover:underline">
      Log
    </Link>
  );
}

/** Show No note: the Zotero library's papers that are not on the list, picks first
 *  (a pick stays when the search changes, so a second search adds to the picks). */
export function ZoteroList({
  items,
  picks,
  checks,
  running,
  onToggle,
}: {
  items: Candidate[];
  picks: Candidate[];
  checks: Record<string, true | string>;
  running: boolean;
  onToggle: (c: Candidate) => void;
}) {
  const picked = new Set(picks.map((p) => p.key));
  const shown = [...picks, ...items.filter((c) => !picked.has(c.key))];
  const full = picks.length >= MAX_PICKS;
  return (
    <div
      className="rounded-lg border border-border bg-surface divide-y divide-rule"
      aria-label="Papers in your Zotero library without a note"
    >
      {shown.map((c) => {
        const on = picked.has(c.key);
        const state = checks[c.key];
        const meta = [c.authors_short, c.year ? String(c.year) : null]
          .filter(Boolean)
          .join(" · ");
        return (
          <article
            key={c.key}
            className={cn(
              "long-row px-4 py-3.5 grid grid-cols-1 md:grid-cols-[1fr_auto] gap-x-6 gap-y-1",
              on && "bg-accent-soft/40",
            )}
          >
            <div className="min-w-0 space-y-1">
              <div className="flex items-start gap-2">
                <input
                  type="checkbox"
                  checked={on}
                  disabled={running || state === true || (!on && full)}
                  onChange={() => onToggle(c)}
                  aria-label={`Pick ${c.title} for a note`}
                  className="size-4 mt-1 shrink-0 accent-[var(--accent)]"
                />
                <h2 className="text-card-title font-semibold text-ink min-w-0">
                  {c.doi ? (
                    <a
                      href={`https://doi.org/${c.doi}`}
                      target="_blank"
                      rel="noreferrer"
                      className="text-ink no-underline hover:text-link hover:underline"
                    >
                      <PaperTitle title={c.title} />
                    </a>
                  ) : (
                    <PaperTitle title={c.title} />
                  )}
                </h2>
              </div>
              <div className="flex flex-wrap items-baseline gap-x-2 text-label text-muted-foreground pl-6">
                {meta ? <span className="text-ink-2">{meta}</span> : null}
                {c.citekey ? (
                  <span className="font-mono text-mono-small">{c.citekey}</span>
                ) : null}
              </div>
            </div>
            <div className="text-label md:text-right pl-6 md:pl-0">
              {state === true ? (
                <span className="inline-flex items-center gap-1.5 text-muted-foreground">
                  <Loader2 className="size-3.5 animate-spin" aria-hidden />
                  Checking with Zotero
                </span>
              ) : state ? (
                <span className="text-danger">{state}</span>
              ) : null}
            </div>
          </article>
        );
      })}
    </div>
  );
}

/** Nothing on the list and nothing in Zotero: a paper added a moment ago needs Zotero's sync, then a check. */
export function NothingMatches() {
  const refresh = useZoteroRefresh();
  const qc = useQueryClient();
  return (
    <>
      Added it a moment ago? Wait for Zotero to sync, then{" "}
      <Button
        variant="text"
        className="min-h-0"
        busy={refresh.isPending}
        onClick={() =>
          refresh.mutate(false, {
            onSuccess: () => {
              void qc.invalidateQueries({ queryKey: ["papers-candidates"] });
              void qc.invalidateQueries({ queryKey: ["papers"] });
            },
          })
        }
      >
        Check now
      </Button>
      .
      {refresh.data?.error ? (
        <span className="block text-danger">{refresh.data.error}</span>
      ) : null}
    </>
  );
}

/** Write note on a Queued or Failed row: the same check, then a run for that paper. */
export function RowWriteNote({
  row,
  write,
}: {
  row: PaperRow;
  write: WriteState | null;
}) {
  const start = useWriteNotes();
  // a note made from the reader's highlights: the summary goes into it (an older `_reading` file is combined first)
  const own = row.kind === "note" && !row.summary && !row.reading_file && row.in_zotero;
  if (!write?.available || write.running || !row.zotero_key || !(own || (!row.stem && (row.queued || row.failed)))) return null;
  return (
    <>
      <Button
        variant="text"
        className="min-h-0"
        busy={start.isPending}
        onClick={() => start.mutate({ keys: [row.zotero_key!] })}
      >
        {own ? "Write summary" : "Write note"}
      </Button>
      {start.error ? (
        <span className="text-danger">{(start.error as Error).message}</span>
      ) : null}
    </>
  );
}
