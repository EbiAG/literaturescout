import { Link } from "react-router-dom";
import { EmptyState } from "@/components/EmptyState";
import { Working } from "@/components/Working";
import { Field, ListInput, Segmented, SwitchRow } from "@/components/Form";
import { LiveSegmented, LiveSwitch, SettingsPanel, ValueRow, useEditor, useLiveSetting } from "@/components/settings/SettingsPanel";
import { ControlPanel } from "@/components/settings/ControlPanel";
import { ImportExportPanel } from "@/components/settings/TemplatesPanel";
import { type ScoutSettings, useSettings } from "@/lib/settings";
import { useSectionDraft } from "@/lib/settingsForm";
import { SectionHeader, SettingsPage } from "@/components/layout/SectionHeader";
import { useHealth, useHomeStatus, useZoteroStatus } from "@/lib/status";
import { type Theme, useTheme } from "@/lib/theme";

const THEMES: { value: Theme; label: string }[] = [
  { value: "system", label: "System" },
  { value: "light", label: "Light" },
  { value: "dark", label: "Dark" },
];

/**
 * The Digest switch and, while it is on, Ranked / Screened under it: behind
 * them scout.mode fetch (off) / embeddings / model. The last of Ranked and
 * Screened is remembered in this browser, so switching back on returns to it.
 */
type DigestKind = Exclude<ScoutSettings["mode"], "fetch">;
const DIGEST_KINDS: { value: DigestKind; label: string }[] = [
  { value: "embeddings", label: "Ranked" },
  { value: "model", label: "Screened" },
];
const KIND_KEY = "settings.digestKind";

function lastKind(): DigestKind {
  const v = typeof localStorage !== "undefined" ? localStorage.getItem(KIND_KEY) : null;
  return v === "embeddings" || v === "model" ? v : "model";
}

function rememberKind(v: DigestKind) {
  try {
    localStorage.setItem(KIND_KEY, v);
  } catch {
    /* storage blocked: the default is used next time */
  }
}

/**
 * Settings → General: Modules (Digest with Ranked / Screened, behind them scout.mode, and
 * Paper notes, notes.enabled, both saved the moment they change; Feeds are always fetched),
 * Appearance, Papers list, Import and export, and Control last (Start when you sign in, Restart,
 * Quit, Reset, Uninstall; on About until 2026-11-29). Feed history and Look-ups are on
 * Settings → Feeds (since 2026-11-29).
 */
export default function GeneralPage() {
  const settings = useSettings();
  const papers = useSectionDraft("papers", settings.data?.sections.papers);
  const liveDigest = useLiveSetting("scout");
  const liveKind = useLiveSetting("scout");
  const liveNotes = useLiveSetting("notes");
  const zotero = useZoteroStatus();
  const home = useHomeStatus();
  const editor = useEditor();
  const [theme, setTheme] = useTheme();
  const health = useHealth();

  if (settings.isPending) return <Working>Loading</Working>;
  if (settings.isError) return <EmptyState title="Could not load the settings">{(settings.error as Error).message}</EmptyState>;
  if (!papers.draft) return null;

  const sec = settings.data.sections;
  const mode = sec.scout.mode;
  const notesOn = sec.notes.enabled;
  const embeddingsReady = sec.embeddings.mode !== "off";
  const zoteroOn = Boolean(zotero.data?.available);
  // as Home's setup list: set up once the model has answered a Test (unknown while loading: no line)
  const llm = home.data?.setup?.llm;
  const llmMissing = Boolean(llm) && !(llm!.tested && (llm!.mode !== "api" || Boolean(llm!.key_found)));
  const pp = papers.draft;

  return (
    <SettingsPage title="General">
      <section className="space-y-3">
        <SectionHeader title="Modules" description="LiteratureScout has three modules: Feeds, Digest and Paper notes. Feeds is always on." />
        <div className="space-y-3">
          <LiveSwitch
            on={mode !== "fetch"}
            onChange={(v) => {
              if (!v && mode !== "fetch") rememberKind(mode);
              void liveDigest.set({ mode: v ? lastKind() : "fetch" });
            }}
            label="Digest"
            help="Shortlists the papers from your feeds by how well they fit your interests."
            hint={
              mode !== "fetch" && !embeddingsReady ? (
                <>
                  Needs the ranking model: set it up in Settings → <Link to="/settings/ranking">Ranking</Link>. Until then there is no digest.
                </>
              ) : undefined
            }
            live={liveDigest}
          />
          {mode !== "fetch" ? (
            <LiveSegmented
              value={mode}
              onChange={(v) => {
                rememberKind(v);
                void liveKind.set({ mode: v });
              }}
              options={DIGEST_KINDS}
              label="Kind of digest"
              indent
              help={
                mode === "embeddings"
                  ? "Each day's papers are ordered by how well they fit your interests, and the best form the daily digest."
                  : "After ranking, a language model reads the best papers' abstracts and marks each Kept, Maybe or Dropped, with a reason. The daily digest has the Kept and Maybe papers."
              }
              hint={
                mode === "model" && llmMissing ? (
                  <>
                    Needs the language model: set it up in Settings → <Link to="/settings/llm">Language model</Link>.
                  </>
                ) : undefined
              }
              live={liveKind}
            />
          ) : null}
        </div>
        <LiveSwitch
          on={notesOn}
          onChange={(v) => void liveNotes.set({ enabled: v })}
          label="Paper notes"
          help="Writes a note for each paper you tag in Zotero, using a language model. The note has a summary, an assessment and highlights."
          hint={
            zoteroOn ? undefined : (
              <>
                Needs Zotero: connect it in Settings → <Link to="/settings/zotero">Zotero</Link>.
              </>
            )
          }
          live={liveNotes}
        />
      </section>

      <section className="space-y-2 max-w-2xl">
        <SectionHeader title="Appearance" />
        <Field label="Theme">
          <Segmented value={theme} onChange={setTheme} options={THEMES} label="Theme" />
        </Field>
      </section>

      <SettingsPanel
        title="Papers list"
        state={editor.panel("papers", papers)}
        disabled={!notesOn}
        disabledHint={
          <>
            For the Papers tab: switch on Paper notes above.
          </>
        }
        className="max-w-2xl"
        readView={
          <>
            <ValueRow label="Tags shown" value={pp.tags === "topics" ? "Tags only" : "Tags and Zotero tags"} />
            <ValueRow label="Zotero tags never shown" value={pp.hidden_zotero_tags} mono stacked empty="None" />
            <ValueRow label="Read ⭐ tags as a rating" value={pp.stars} />
          </>
        }
      >
        <Field
          label="Tags shown"
          help={pp.tags === "topics" ? "The app's tags, written by Paper notes (edit them on Papers → Tags)." : "The app's tags and your Zotero tags."}
          changed={papers.isDirty("tags")}
        >
          <Segmented
            value={pp.tags}
            onChange={(v) => papers.set("tags", v)}
            options={[
              { value: "topics", label: "Tags only" },
              { value: "both", label: "Tags and Zotero tags" },
            ]}
            label="Tags shown"
          />
        </Field>
        <Field
          label="Zotero tags never shown"
          help={
            <>
              Tags to hide, for example 'unread'. If more than one, give a comma-separated list. The app's own workflow tags are always hidden.
            </>
          }
          changed={papers.isDirty("hidden_zotero_tags")}
        >
          <ListInput value={pp.hidden_zotero_tags} onChange={(v) => papers.set("hidden_zotero_tags", v)} mono className="max-w-md" />
        </Field>
        <SwitchRow on={pp.stars} onChange={(v) => papers.set("stars", v)} label="Read ⭐ tags as a rating" help="A Zotero tag made only of stars, such as ⭐⭐⭐, shows as a star rating, and you can filter by it." />
      </SettingsPanel>

      <ImportExportPanel />

      {health.data ? <ControlPanel h={health.data} /> : null}
    </SettingsPage>
  );
}
