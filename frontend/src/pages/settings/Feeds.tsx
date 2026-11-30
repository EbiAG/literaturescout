import { History, Plus } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Button } from "@/components/Button";
import { Working } from "@/components/Working";
import { EmptyState } from "@/components/EmptyState";
import { Field, NumberInput, Segmented, SwitchNumber, TextInput, inputClass } from "@/components/Form";
import { FilterBar, FilterField, ShowingLine } from "@/components/layout/FilterBar";
import { SectionHeader, SettingsPage } from "@/components/layout/SectionHeader";
import { SettingsPanel, ValueRow, useEditor } from "@/components/settings/SettingsPanel";
import { AddFeedPanel } from "@/components/feeds/AddFeedPanel";
import { FeedPapersDrawer } from "@/components/feeds/FeedPapersDrawer";
import { FeedsTable } from "@/components/feeds/FeedsTable";
import { HistoryDrawer } from "@/components/feeds/HistoryDrawer";
import { useFeedEdit, useFeeds, type FeedRow, type FeedsOverview } from "@/lib/feeds";
import { formatStamp, plural } from "@/lib/format";
import { useSettings } from "@/lib/settings";
import { useSectionDraft } from "@/lib/settingsForm";
import { cn } from "@/lib/utils";

type Show = "all" | "failing" | "paused";

/**
 * Settings → Feeds: the feed list the scout reads, with health from the last run,
 * editing, Add feed and History; then Feed history (how long the Feeds tab keeps a
 * day) and Look-ups, which moved here from General on 2026-11-29. The papers the
 * feeds bring are on the Feeds tab.
 */
export default function FeedListPage() {
  const feeds = useFeeds();
  const [show, setShow] = useState<Show>("all");
  const [q, setQ] = useState("");
  const [adding, setAdding] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [papersFor, setPapersFor] = useState<string | null>(null);

  const pause = useFeedEdit<{ url: string }>("/feeds/pause");
  const resume = useFeedEdit<{ url: string }>("/feeds/resume");
  const remove = useFeedEdit<{ url: string }>("/feeds/remove");
  const rename = useFeedEdit<{ url: string; name: string }>("/feeds/rename");
  const move = useFeedEdit<{ url: string; section: string }>("/feeds/move");
  const renameSection = useFeedEdit<{ old: string; new: string }>("/feeds/sections/rename");
  const mutations = [pause, resume, remove, rename, move, renameSection];
  const busy = mutations.some((m) => m.isPending);
  const lastError = mutations.find((m) => m.isError)?.error as Error | undefined;

  const data = feeds.data;
  const filtered = useMemo(() => (data ? filterSections(data, show, q) : []), [data, show, q]);
  const allRows = useMemo(() => (data ? data.sections.flatMap((s) => s.feeds) : []), [data]);
  const nameFor = (url: string) => allRows.find((f) => f.url === url)?.name ?? url;

  if (!data) {
    if (feeds.isError) return <Frame><EmptyState title="Could not load feeds">{(feeds.error as Error).message}</EmptyState></Frame>;
    return <Frame><Working>Loading feeds</Working></Frame>;
  }
  if (!data.path) {
    return (
      <Frame>
        <EmptyState title="No feed list found">
          Check the folders in Settings → <Link to="/settings/notes-folder">Notes folder</Link>.
        </EmptyState>
      </Frame>
    );
  }

  const t = data.totals;
  const r = data.report;
  const actions = {
    pause: (url: string) => pause.mutate({ url }),
    resume: (url: string) => resume.mutate({ url }),
    remove: (url: string) => remove.mutate({ url }),
    rename: (url: string, name: string) => rename.mutate({ url, name }),
    move: (url: string, section: string) => move.mutate({ url, section }),
    papers: (url: string) => setPapersFor(url),
  };
  const shownCount = filtered.reduce((n, s) => n + s.feeds.length, 0);
  const filteredOn = Boolean(q) || show !== "all";
  const clear = () => {
    setQ("");
    setShow("all");
  };

  return (
    <SettingsPage
      title="Feeds"
      wide
      className="max-w-4xl"
      actions={
        <>
          <Button variant="secondary" onClick={() => setHistoryOpen(true)}>
            <History className="size-4" aria-hidden /> History
          </Button>
          <Button variant="primary" onClick={() => setAdding((a) => !a)}>
            <Plus className="size-4" aria-hidden /> Add feed
          </Button>
        </>
      }
      description={
        <span className="tabular">
          {plural(t.feeds, "feed")}.{" "}
          {r ? (
            <>
              Last run {formatStamp(r.started)}: {t.ok ?? 0} OK, <span className={cn(t.failing ? "text-danger font-medium" : "")}>{t.failing ?? 0} failed</span>, {t.paused ?? 0} paused.
              {r.new_papers != null ? ` ${plural(r.new_papers, "new paper")}.` : ""}
            </>
          ) : (
            <>{t.paused ?? 0} paused.</>
          )}
        </span>
      }
    >
      <section className="space-y-3">
        <SectionHeader title="Feed list" />
        {adding ? <AddFeedPanel sections={data.section_names} onClose={() => setAdding(false)} /> : null}

        <div>
          <FilterBar>
            <FilterField label="Show" group>
              <Segmented
                value={show}
                onChange={setShow}
                label="Show"
                options={[
                  { value: "all", label: `All ${t.feeds}` },
                  { value: "failing", label: `Failing ${t.failing ?? 0}` },
                  { value: "paused", label: `Paused ${t.paused ?? 0}` },
                ]}
              />
            </FilterField>
            <FilterField label="Search" grow>
              <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Name, section or address" aria-label="Search feeds" className={inputClass} />
            </FilterField>
          </FilterBar>
          <ShowingLine shown={shownCount} total={allRows.length} onClear={filteredOn ? clear : undefined} className="pt-2" />
        </div>

        {lastError ? <p className="text-label text-danger">{lastError.message}</p> : null}

        {shownCount === 0 && filteredOn ? (
          <EmptyState title="No feeds match">
            <Button variant="text" onClick={clear}>
              Clear filters
            </Button>
          </EmptyState>
        ) : shownCount === 0 ? (
          <EmptyState title="The feed list is empty">Add a feed to get started.</EmptyState>
        ) : (
          <FeedsTable sections={filtered} expandAll={show !== "all" || q.trim() !== ""} sectionNames={data.section_names} busy={busy} actions={actions} onRenameSection={(o, n) => renameSection.mutate({ old: o, new: n })} />
        )}
      </section>

      <FetchSettings />

      <HistoryDrawer open={historyOpen} onClose={() => setHistoryOpen(false)} nameFor={nameFor} />
      <FeedPapersDrawer url={papersFor} name={papersFor ? nameFor(papersFor) : ""} onClose={() => setPapersFor(null)} />
    </SettingsPage>
  );
}

/** Feed history and Look-ups (G12 to G20): two panels on scout settings, one draft. */
function FetchSettings() {
  const settings = useSettings();
  const scout = useSectionDraft("scout", settings.data?.sections.scout);
  const editor = useEditor();
  if (settings.isPending) return <Working>Loading</Working>;
  if (settings.isError) return <EmptyState title="Could not load the settings">{(settings.error as Error).message}</EmptyState>;
  if (!scout.draft) return null;
  const s = scout.draft;
  return (
    <>
      <SettingsPanel
        title="Feed history"
        help="How long the Feeds tab keeps each day's papers."
        state={editor.panel("pool", scout)}
        className="max-w-2xl"
        readView={<ValueRow label="Feed history" value={s.pool_days} unit="days" />}
      >
        <Field label="Feed history (days)" changed={scout.isDirty("pool_days")}>
          <NumberInput value={s.pool_days} onChange={(v) => scout.set("pool_days", v)} min={1} max={3650} className="w-24" />
        </Field>
      </SettingsPanel>

      <SettingsPanel
        title="Look-ups"
        help="How the app fills in information missing from the feeds."
        state={editor.panel("lookups", scout)}
        className="max-w-2xl"
        readView={
          <>
            <ValueRow label="Contact e-mail" value={s.contact_email} />
            <ValueRow label="Wait for a look-up" value={s.lookup_timeout} unit="s" />
            <ValueRow label="Give up on slow services" value={s.lookup_skip_after === 0 ? "Off" : `After ${plural(s.lookup_skip_after, "failure")} in a row`} />
          </>
        }
      >
        <Field label="Contact e-mail" help="Sent with each request to Europe PMC and OpenAlex for a missing abstract. Optional, but recommended." changed={scout.isDirty("contact_email")}>
          <TextInput type="email" value={s.contact_email} onChange={(v) => scout.set("contact_email", v)} className="max-w-sm" />
        </Field>
        <Field
          label="Wait for a look-up (seconds)"
          help="How long to wait for Crossref, Europe PMC or OpenAlex to answer before giving up. Feeds and publisher pages always get 20 seconds."
          changed={scout.isDirty("lookup_timeout")}
        >
          <NumberInput value={s.lookup_timeout} onChange={(v) => scout.set("lookup_timeout", v)} min={2} max={120} className="w-24" />
        </Field>
        <SwitchNumber
          value={s.lookup_skip_after}
          onChange={(v) => scout.set("lookup_skip_after", v)}
          label="Give up on slow services"
          help="After this many failures in a row, the app stops using that service for the rest of the run. The next run tries it again. Off: the app keeps trying every service for every paper."
          numberLabel="Failures in a row"
          numberHidden
          remember="scout.lookup_skip_after"
          fallback={3}
          max={50}
          changed={scout.isDirty("lookup_skip_after")}
        />
      </SettingsPanel>
    </>
  );
}

function Frame({ children }: { children: React.ReactNode }) {
  return (
    <SettingsPage title="Feeds" wide className="max-w-4xl">
      {children}
    </SettingsPage>
  );
}

function filterSections(data: FeedsOverview, show: Show, q: string) {
  const needle = q.trim().toLowerCase();
  const keep = (f: FeedRow) => {
    if (show === "failing" && !(f.in_report && !f.paused && !f.ok)) return false;
    if (show === "paused" && !f.paused) return false;
    if (needle && !f.name.toLowerCase().includes(needle) && !f.url.toLowerCase().includes(needle) && !f.section.toLowerCase().includes(needle)) return false;
    return true;
  };
  return data.sections
    .map((s) => ({ ...s, feeds: s.feeds.filter(keep) }))
    .filter((s) => s.feeds.length > 0 || (show === "all" && !needle));
}
