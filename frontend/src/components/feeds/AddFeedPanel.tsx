import { useId, useState } from "react";
import { Button } from "@/components/Button";
import { CollapsibleButton } from "@/components/Collapsible";
import { inputClass, selectClass } from "@/components/Form";
import { SectionHeader } from "@/components/layout/SectionHeader";
import { Working } from "@/components/Working";
import { type FeedCandidate, crossrefIssn, feedAddress, useDiscover, useFeedEdit } from "@/lib/feeds";
import { formatStamp, plural } from "@/lib/format";
import { cn } from "@/lib/utils";

// block: an inline field leaves line-height space under it, and the buttons beside it would sit lower
const fieldClass = cn(inputClass, "block");
const selectFieldClass = cn(selectClass, "block");
const NEW = "__new__";

/**
 * DESIGN.md "Add feed": paste a feed address
 * or any journal page. Find feed tries the address as a feed, then the
 * page's feed links and the publisher's known patterns, and lists what
 * answered: pick one, name it, choose a section, Add. Inline panel under
 * the page header, not an overlay.
 */
export function AddFeedPanel({ sections, onClose }: { sections: string[]; onClose: () => void }) {
  const [url, setUrl] = useState("");
  const [picked, setPicked] = useState<string | null>(null);
  const [title, setTitle] = useState("");
  const [section, setSection] = useState(sections[0] ?? NEW);
  const [newSection, setNewSection] = useState("");
  const find = useDiscover();
  const add = useFeedEdit<{ url: string; section: string; name?: string }>("/feeds");

  const runFind = () => {
    const u = url.trim();
    if (!u) return;
    setPicked(null);
    find.mutate(u, {
      onSuccess: (r) => {
        const good = r.candidates.filter((c) => c.test?.ok);
        if (good.length >= 1) {
          setPicked(good[0].url);
          setTitle(good[0].test?.title ?? r.page_title ?? "");
        } else if (r.page_title) {
          setTitle(r.page_title);
        }
      },
    });
  };
  const choose = (c: FeedCandidate) => {
    setPicked(c.url);
    if (c.test?.title) setTitle(c.test.title);
  };

  const r = find.data;
  const feedUrl = picked ?? (r?.kind === "feed" ? r.url : null);
  const targetSection = section === NEW ? newSection.trim() : section;
  const canAdd = Boolean(feedUrl) && /^https?:\/\//i.test(feedUrl ?? "") && targetSection.length > 0 && !add.isPending;

  return (
    <form
      className="rounded-lg border border-border bg-surface p-4 space-y-4"
      onSubmit={(e) => {
        e.preventDefault();
        if (!canAdd || !feedUrl) return;
        add.mutate({ url: feedUrl, section: targetSection, name: title.trim() || undefined }, { onSuccess: onClose });
      }}
    >
      <SectionHeader title="Add feed" />
      <div className="flex flex-wrap gap-3 items-end">
        <label className="block flex-1 min-w-64">
          <span className="block text-label text-muted-foreground mb-1">Feed address, the journal's web page, or its ISSN</span>
          <input
            type="text"
            inputMode="url"
            autoFocus
            className={cn(fieldClass, "font-mono text-mono-small")}
            placeholder="https://www.nature.com/ncomms, or an ISSN such as 1545-2069"
            value={url}
            onChange={(e) => {
              setUrl(e.target.value);
              setPicked(null);
              find.reset();
            }}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                runFind();
              }
            }}
          />
        </label>
        <Button variant="secondary" onClick={runFind} disabled={!url.trim()} busy={find.isPending}>
          Find feed
        </Button>
      </div>

      {find.isPending ? <Working className="text-label">Searching for feeds</Working> : null}

      {r ? <Results r={r} picked={feedUrl} onPick={choose} /> : find.isError ? <p className="text-label text-danger">{(find.error as Error).message}</p> : null}

      <div className="flex flex-wrap gap-3 items-end">
        <label className="block flex-1 min-w-56">
          <span className="block text-label text-muted-foreground mb-1">Name</span>
          <input className={fieldClass} value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Fetched title, or your own" />
        </label>
        <label className="block min-w-48">
          <span className="block text-label text-muted-foreground mb-1">Section</span>
          <select className={selectFieldClass} value={section} onChange={(e) => setSection(e.target.value)}>
            {sections.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
            <option value={NEW}>New section</option>
          </select>
        </label>
        {section === NEW ? (
          <label className="block min-w-48">
            <span className="block text-label text-muted-foreground mb-1">New section name</span>
            <input className={fieldClass} value={newSection} onChange={(e) => setNewSection(e.target.value)} placeholder="for example Neuroscience" />
          </label>
        ) : null}
        <div className="flex items-end gap-3">
          <Button variant="primary" type="submit" disabled={!canAdd} busy={add.isPending} title={feedUrl ? undefined : "Find a feed first"}>
            Add
          </Button>
          <Button variant="secondary" disabled={add.isPending} onClick={onClose}>
            Cancel
          </Button>
        </div>
      </div>
      {feedUrl && r?.kind !== "feed" ? (
        <p className="text-label text-muted-foreground">
          Adding{" "}
          {crossrefIssn(feedUrl) ? <span className="text-ink-2">{feedAddress(feedUrl)}</span> : <code className="font-mono text-mono-small text-ink-2 break-all">{feedUrl}</code>}
        </p>
      ) : null}
      {add.isError ? <p className="text-label text-danger">{(add.error as Error).message}</p> : null}
    </form>
  );
}

function Results({ r, picked, onPick }: { r: import("@/lib/feeds").DiscoveryResult; picked: string | null; onPick: (c: FeedCandidate) => void }) {
  const [showBad, setShowBad] = useState(false);
  const badId = useId();
  const good = r.candidates.filter((c) => c.test?.ok);
  const bad = r.candidates.filter((c) => !c.test?.ok);
  const heading =
    r.kind === "feed"
      ? "One feed found."
      : r.kind === "blocked"
        ? `The page answered HTTP ${r.status}.`
        : r.kind === "error"
          ? "The page could not be reached."
          : r.kind === "issn" && !good.length
            ? "Crossref has no journal with this ISSN."
            : good.length
            ? `${good.length === 1 ? "One feed" : `${good.length} feeds`} found for ${r.page_title ? `“${r.page_title}”` : "this page"}.`
            : `No working feed found for ${r.page_title ? `“${r.page_title}”` : "this page"}.`;

  return (
    <div className={cn("rounded-md px-3.5 py-3 text-body space-y-2", good.length ? "bg-bg" : "bg-danger-soft border border-danger-line")}>
      <p className={cn("text-label", good.length ? "text-ink" : "text-danger")}>
        {heading}
        {r.note ? <span className={cn("block mt-1", good.length ? "text-muted-foreground" : "text-danger")}>{r.note}</span> : null}
      </p>
      {good.length ? (
        <ul className="space-y-1.5" role="radiogroup" aria-label="Feeds found">
          {good.map((c) => (
            <CandidateRow key={c.url} c={c} picked={picked === c.url} onPick={() => onPick(c)} single={r.kind === "feed"} />
          ))}
        </ul>
      ) : null}
      {bad.length ? (
        <div className="text-label text-muted-foreground">
          <CollapsibleButton open={showBad} onToggle={() => setShowBad((o) => !o)} controls={badId}>
            {bad.length} tried and failed
          </CollapsibleButton>
          {showBad ? (
            <ul id={badId} className="mt-1 space-y-0.5">
              {bad.map((c) => (
                <li key={c.url} className="flex flex-wrap gap-x-2">
                  <code className="font-mono text-mono-small break-all">{c.url}</code>
                  <span>{c.test?.status ? `HTTP ${c.test.status}` : ""} {c.test?.error ?? ""}</span>
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

function CandidateRow({ c, picked, onPick, single }: { c: FeedCandidate; picked: boolean; onPick: () => void; single: boolean }) {
  const t = c.test!;
  if (c.source === "crossref") return <CrossrefRow c={c} picked={picked} onPick={onPick} single={single} />;
  return (
    <li>
      <label className={cn("flex items-start gap-2.5 rounded-md px-2 py-1.5 cursor-pointer", picked ? "bg-surface ring-1 ring-link" : "hover:bg-surface")}>
        {!single ? <input type="radio" name="feed-candidate" checked={picked} onChange={onPick} className="mt-1 accent-[color:var(--color-link)]" /> : null}
        <span className="min-w-0 flex-1">
          <span className="block text-body text-ink font-medium truncate" title={t.title ?? c.url}>
            {t.title ?? c.url}
          </span>
          <span className="flex flex-wrap gap-x-4 gap-y-0.5 text-label text-muted-foreground tabular">
            <span className="text-ink-2">{plural(t.entries, "entry", "entries")}</span>
            {t.newest ? <span>newest {formatStamp(t.newest)}</span> : null}
          </span>
          <code className="block font-mono text-mono-small text-muted-foreground break-all">{c.url}</code>
          {t.sample_titles.length ? (
            <span className="block mt-0.5 text-label text-ink-2 truncate" title={t.sample_titles.join(" · ")}>
              {t.sample_titles.slice(0, 2).join(" · ")}
            </span>
          ) : null}
        </span>
      </label>
    </li>
  );
}

/** A journal through Crossref: its name and its papers of the last 60 days (the first fetch). */
function CrossrefRow({ c, picked, onPick, single }: { c: FeedCandidate; picked: boolean; onPick: () => void; single: boolean }) {
  const t = c.test!;
  return (
    <li>
      <label className={cn("flex items-start gap-2.5 rounded-md px-2 py-1.5 cursor-pointer", picked ? "bg-surface ring-1 ring-link" : "hover:bg-surface")}>
        {!single ? <input type="radio" name="feed-candidate" checked={picked} onChange={onPick} className="mt-1 accent-[color:var(--color-link)]" /> : null}
        <span className="min-w-0 flex-1">
          <span className="block text-body text-ink font-medium truncate" title={t.title ?? c.url}>
            Crossref: {t.title ?? feedAddress(c.url)}
          </span>
          <span className="block text-label text-ink-2 tabular">{plural(t.entries, "paper")} in the last 60 days.</span>
          {t.sample_titles.length ? (
            <span className="block mt-0.5 text-label text-ink-2 truncate" title={t.sample_titles.join(" · ")}>
              {t.sample_titles.slice(0, 2).join(" · ")}
            </span>
          ) : null}
        </span>
      </label>
    </li>
  );
}
