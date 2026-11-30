import { ArrowBigDown, ArrowBigUp } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Button } from "@/components/Button";
import { Panel } from "@/components/Form";
import { PaperTitle } from "@/components/PaperTitle";
import { SectionHeader } from "@/components/layout/SectionHeader";
import { formatDayShort } from "@/lib/format";
import { type Vote, useSetVote, useVotes } from "@/lib/votes";

const FIRST = 20;

/**
 * Settings → Interests → Papers you marked: every
 * paper marked Relevant or Not relevant, newest first, each with Undo. The
 * papers added to Zotero after they came from the feeds are here too, as Relevant.
 */
export function VotesPanel() {
  const votes = useVotes();
  const [all, setAll] = useState(false);
  const data = votes.data;
  const list = data?.votes ?? [];
  const shown = all ? list : list.slice(0, FIRST);
  const fromZotero = data?.from_zotero ? ` (${data.from_zotero === data.up ? "all" : data.from_zotero} from Zotero)` : "";
  const summary = data && list.length ? `${data.up} relevant${fromZotero}, ${data.down} not relevant.` : "";
  return (
    <section className="space-y-2 max-w-2xl">
      <SectionHeader
        title="Papers you marked"
        description={
          <>
            Mark a paper Relevant or Not relevant with the arrows beside it in Digests, Feeds or the map. Papers from your feeds that you add to Zotero count as Relevant. {summary}
          </>
        }
      />
      {votes.isError ? (
        <p className="text-label text-danger">Could not load the marked papers: {(votes.error as Error).message}</p>
      ) : !data ? null : list.length === 0 ? (
        <Panel>
          <p className="px-4 py-3 text-body text-muted-foreground">No papers marked yet.</p>
        </Panel>
      ) : (
        <>
          <Panel>
            {shown.map((v) => (
              <VoteRow key={v.key} v={v} />
            ))}
          </Panel>
          {list.length > FIRST ? (
            <Button variant="text" onClick={() => setAll((a) => !a)}>
              {all ? "Show fewer" : `Show all ${list.length}`}
            </Button>
          ) : null}
        </>
      )}
    </section>
  );
}

function VoteRow({ v }: { v: Vote }) {
  const setVote = useSetVote();
  const href = v.doi ? `https://doi.org/${v.doi}` : v.link || undefined;
  const Icon = v.vote === 1 ? ArrowBigUp : ArrowBigDown;
  const when = v.at ? formatDayShort(v.at.slice(0, 10)) : null;
  return (
    <div className="grid grid-cols-[1.25rem_minmax(0,1fr)_auto] items-start gap-x-3 px-4 py-2.5">
      <Icon aria-hidden className="size-[18px] mt-0.5 text-ink-2" fill="currentColor" />
      <div className="min-w-0">
        <div className="text-body text-ink">
          {href ? (
            <a href={href} target="_blank" rel="noreferrer" className="text-ink no-underline hover:text-link hover:underline">
              <PaperTitle title={v.title} />
            </a>
          ) : (
            v.title
          )}
        </div>
        <div className="text-label text-muted-foreground flex flex-wrap gap-x-3">
          <span className="text-ink-2">{v.vote === 1 ? "Relevant" : "Not relevant"}</span>
          {v.journal ? <span>{v.journal}</span> : null}
          {v.day ? (
            <Link to={`/feeds/${v.day}`} className="text-muted-foreground no-underline hover:text-link hover:underline">
              Fetched {formatDayShort(v.day)}
            </Link>
          ) : null}
          {v.source === "zotero" ? <span>Added to Zotero{when ? ` ${when}` : ""}</span> : when ? <span>Marked {when}</span> : null}
        </div>
      </div>
      <Button variant="text" busy={setVote.isPending} onClick={() => setVote.mutate({ title: v.title, doi: v.doi, journal: v.journal, link: v.link, day: v.day, vote: 0 })}>
        Undo
      </Button>
    </div>
  );
}
