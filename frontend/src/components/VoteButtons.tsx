import { ArrowBigDown, ArrowBigUp } from "lucide-react";
import { cn } from "@/lib/utils";
import { type VotePaper, useSetVote, useVoteMap, voteKey } from "@/lib/votes";

/**
 * Relevant (up) / Not relevant (down) on a paper from the feeds.
 * A second click on the chosen one takes the mark back. A paper added to
 * Zotero after it came shows Relevant already; clicking it takes that back too.
 */
export function VoteButtons(props: { paper: VotePaper; className?: string }) {
  return VOTES_SHOWN ? <VoteArrows {...props} /> : null;
}

/** The arrows are hidden until the marks change the ranking (review I21); the code stays. */
const VOTES_SHOWN = false;

function VoteArrows({ paper, className }: { paper: VotePaper; className?: string }) {
  const votes = useVoteMap();
  const setVote = useSetVote();
  const current = votes.get(voteKey(paper.doi, paper.title));
  const value = current?.vote ?? 0;
  const fromZotero = current?.source === "zotero";
  const click = (v: 1 | -1) => setVote.mutate({ ...paper, vote: value === v ? 0 : v });
  const up = fromZotero ? "Relevant: you added it to Zotero. Click to take this back" : value === 1 ? "Relevant (click again to take back)" : "Relevant";
  const down = value === -1 ? "Not relevant (click again to take back)" : "Not relevant";
  return (
    <span className={cn("inline-flex items-center gap-0.5", className)}>
      <VoteButton on={value === 1} label="Relevant" title={up} onClick={() => click(1)}>
        <ArrowBigUp aria-hidden className="size-[18px]" fill={value === 1 ? "currentColor" : "none"} />
      </VoteButton>
      <VoteButton on={value === -1} label="Not relevant" title={down} onClick={() => click(-1)}>
        <ArrowBigDown aria-hidden className="size-[18px]" fill={value === -1 ? "currentColor" : "none"} />
      </VoteButton>
      {setVote.isError ? <span className="text-label text-danger ml-1">Not saved</span> : null}
    </span>
  );
}

function VoteButton({ on, label, title, onClick, children }: { on: boolean; label: string; title: string; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      type="button"
      aria-pressed={on}
      aria-label={label}
      title={title}
      onClick={onClick}
      className={cn("inline-flex items-center justify-center size-8 rounded-sm hover:bg-neutral-soft", on ? "text-ink" : "text-muted-foreground hover:text-ink")}
    >
      {children}
    </button>
  );
}
