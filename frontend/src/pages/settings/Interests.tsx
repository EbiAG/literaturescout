import { Trash2 } from "lucide-react";
import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Button } from "@/components/Button";
import { EmptyState } from "@/components/EmptyState";
import { Working } from "@/components/Working";
import { CollapsibleButton } from "@/components/Collapsible";
import { Field, ListInput, Select, TextArea, TextInput } from "@/components/Form";
import { saveAsFile } from "@/components/settings/PromptsPanel";
import { SettingsPage } from "@/components/layout/SectionHeader";
import { SettingsPanel, StackedRow, ValueRow, useEditor } from "@/components/settings/SettingsPanel";
import { type Priority, PRIORITY_LABEL, PRIORITY_WEIGHT, type Theme, priorityOf, useEmbeddingsOptions, usePromptPreview, useScoutRubric, useSettings } from "@/lib/settings";
import { useSectionDraft } from "@/lib/settingsForm";

/**
 * Settings → Interests: the one place the research profile is written. The
 * statements drive both stages: they are embedded for the ranking, and made into
 * the screening criteria unless the criteria are Custom. Stored as
 * embeddings.themes, each with a priority (High, Normal, Low: weights of about
 * 1.15, 1 and 0.85; another weight shows as the nearest and is kept until the
 * priority is changed). The criteria are scout.rubric (Custom text; empty = made
 * from the interests); a save sends `instructions` along so the server can refuse
 * Custom criteria that are empty. Starting tags (scout.starting_tags) are the tags the
 * first screened digests prefer; once the digests have tags of their own those win, and
 * the panel says so. Load from file reads a text file in the browser
 * into the editor; Save as file downloads it. Papers you marked (VotesPanel) is
 * hidden until the marks change the ranking (I21).
 */
type Choice = "interests" | "own";
const CHOICE_LABEL: Record<Choice, string> = { interests: "Made from your interests", own: "Custom" };
const CHOICES = (Object.keys(CHOICE_LABEL) as Choice[]).map((value) => ({ value, label: CHOICE_LABEL[value] }));
const PRIORITIES = (Object.keys(PRIORITY_LABEL) as Priority[]).map((value) => ({ value, label: PRIORITY_LABEL[value] }));
const RUBRIC_MAX = 20_000;
const TAGS_UNUSED = "Not used now: your digests already have their own tags.";

export default function InterestsPage() {
  const settings = useSettings();
  const options = useEmbeddingsOptions();
  const emb = useSectionDraft("embeddings", settings.data?.sections.embeddings);
  const scout = useSectionDraft("scout", settings.data?.sections.scout);
  const editor = useEditor();
  const rubric = useScoutRubric();
  const prompt = usePromptPreview();
  const [examplesOpen, setExamplesOpen] = useState(false);
  const [sentOpen, setSentOpen] = useState(false);
  const picker = useRef<HTMLInputElement>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  if (settings.isPending || options.isPending) return <Working>Loading</Working>;
  if (settings.isError) return <EmptyState title="Could not load the settings">{(settings.error as Error).message}</EmptyState>;
  if (!emb.draft || !scout.draft || !options.data) return null;
  const d = emb.draft;
  const sc = scout.draft;
  const opts = options.data;
  const screened = settings.data.sections.scout.mode === "model";
  const stored: Choice = settings.data.sections.scout.rubric.trim() ? "own" : "interests";
  const choice: Choice = sc.instructions ?? stored;
  const ownTags = (rubric.data?.digest_tags.length ?? 0) > 0;
  const choose = (c: Choice) => {
    setLoadError(null);
    if (c === "interests") scout.patch({ instructions: c, rubric: "", rubric_file: "" });
    else scout.patch({ instructions: c, rubric: sc.rubric.trim() ? sc.rubric : (rubric.data?.from_interests ?? "") });
  };
  const load = async (f: File | undefined) => {
    if (picker.current) picker.current.value = "";
    if (!f) return;
    if (!/\.(md|txt)$/i.test(f.name)) return setLoadError("Choose a .md or .txt file");
    const text = await f.text();
    if (!text.trim()) return setLoadError("The file is empty");
    if (text.length > RUBRIC_MAX) return setLoadError("The file is over 20,000 characters");
    setLoadError(null);
    scout.patch({ instructions: "own", rubric: text });
  };

  const setTheme = (i: number, patch: Partial<Theme>) => emb.set("themes", d.themes.map((t, j) => (j === i ? { ...t, ...patch } : t)));
  const removeTheme = (i: number) => emb.set("themes", d.themes.filter((_, j) => j !== i));
  const addTheme = () => emb.set("themes", [...d.themes, { name: "", text: "", weight: 1 }]);

  return (
    <SettingsPage title="Interests" description="Add your research interests, a sentence or two each. The app uses them to rank and screen the papers for the daily digest.">
      <SettingsPanel
        title="Your interests"
        state={editor.panel("topics", emb)}
        openWhen={d.themes.length === 0}
        readView={
          d.themes.length === 0 ? (
            <StackedRow label="No interests yet" value="The digest waits until you add some." />
          ) : (
            d.themes.map((t, i) => {
              const p = priorityOf(t.weight);
              return (
                <StackedRow
                  key={i}
                  label={t.name || `Interest ${i + 1}`}
                  tag={p !== "normal" ? <span className="text-label text-muted-foreground">{PRIORITY_LABEL[p]} priority</span> : null}
                  value={t.text}
                />
              );
            })
          )
        }
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <CollapsibleButton open={examplesOpen} onToggle={() => setExamplesOpen((o) => !o)}>
            Examples from other fields
          </CollapsibleButton>
          <Button variant="secondary" onClick={addTheme}>
            Add an interest
          </Button>
        </div>
        {examplesOpen ? (
          <div className="rounded-lg border border-border bg-bg px-3.5 py-3 space-y-3 max-w-[72ch]">
            <p className="text-label text-muted-foreground">A short name and what it covers, per interest.</p>
            <dl className="space-y-2.5">
              {opts.interest_examples.map((x) => (
                <div key={x.name}>
                  <dt className="text-body text-ink">
                    {x.name} <span className="text-label text-muted-foreground">({x.field})</span>
                  </dt>
                  <dd className="text-body text-ink-2">{x.text}</dd>
                </div>
              ))}
            </dl>
          </div>
        ) : null}
        {d.themes.length === 0 ? (
          <p className="text-body text-ink-2">
            No interests yet. Add one (the examples above show how they are written), or import them in Settings → <Link to="/settings">General</Link>.
          </p>
        ) : (
          <ol className="space-y-3">
            {d.themes.map((t, i) => {
              const p = priorityOf(t.weight);
              return (
                <li key={i} className="rounded-lg border border-border bg-bg p-3 grid gap-2 sm:grid-cols-[minmax(160px,1fr)_3fr_auto_auto]">
                  <Field label="Name" htmlFor={`interest-${i}-name`}>
                    <TextInput id={`interest-${i}-name`} value={t.name} onChange={(v) => setTheme(i, { name: v })} placeholder="Short name" />
                  </Field>
                  <Field label="Statement" htmlFor={`interest-${i}-text`}>
                    <TextArea id={`interest-${i}-text`} value={t.text} onChange={(v) => setTheme(i, { text: v })} rows={2} placeholder="What it covers: a sentence, or a list of terms" />
                  </Field>
                  <Field label="Priority" htmlFor={`interest-${i}-priority`}>
                    {/* a weight other than 1.15, 1 or 0.85 shows as the nearest and is kept until changed */}
                    <Select id={`interest-${i}-priority`} value={p} onChange={(v) => v !== p && setTheme(i, { weight: PRIORITY_WEIGHT[v] })} options={PRIORITIES} className="w-auto" />
                  </Field>
                  <Button variant="icon" onClick={() => removeTheme(i)} aria-label={`Remove interest ${t.name || i + 1}`} title="Remove interest" className="justify-self-end sm:mt-5">
                    <Trash2 className="size-4" aria-hidden />
                  </Button>
                </li>
              );
            })}
          </ol>
        )}
      </SettingsPanel>

      <div className="space-y-3">
        <SettingsPanel
          title="Screening criteria"
          help="What the language model looks for when it screens papers for the digest."
          state={editor.panel("rubric", scout)}
          disabled={!screened}
          disabledHint="Used only when the digest is Screened."
          className="max-w-2xl"
          readView={
            <>
              <ValueRow label="Criteria" value={CHOICE_LABEL[stored]} />
              <ValueRow label="Starting tags" value={settings.data.sections.scout.starting_tags} stacked empty="None" />
              {ownTags ? <p className="px-4 py-2.5 text-label text-muted-foreground">{TAGS_UNUSED}</p> : null}
            </>
          }
        >
          <Field label="Criteria" changed={scout.isDirty("rubric") || scout.isDirty("rubric_file")}>
            <Select value={choice} onChange={choose} options={CHOICES} className="max-w-sm" aria-label="Criteria" />
          </Field>
          {choice === "own" ? (
            <div className="space-y-2">
              <div className="flex flex-wrap items-center gap-x-4">
                <Button variant="text" onClick={() => picker.current?.click()}>
                  Load from file
                </Button>
                <Button variant="text" onClick={() => saveAsFile("screening-criteria.md", sc.rubric)} disabled={!sc.rubric.trim()}>
                  Save as file
                </Button>
                <input ref={picker} type="file" accept=".md,.txt" className="hidden" onChange={(e) => void load(e.target.files?.[0])} aria-label="Load custom criteria from a file" />
                {loadError ? <span className="text-label text-danger">{loadError}</span> : null}
              </div>
              <TextArea value={sc.rubric} onChange={(v) => scout.patch({ instructions: "own", rubric: v })} rows={14} className="font-mono text-mono-small" aria-label="Custom criteria" />
              {sc.rubric.length > RUBRIC_MAX ? <p className="text-label text-danger">Over 20,000 characters</p> : null}
            </div>
          ) : null}
          <Field
            label="Starting tags"
            help={
              <>
                Topic tags for the first digests, for example division-of-labour. If more than one, give a comma-separated list. Once your digests have tags of their own, those are used instead. Paper notes have their own tags.
                {ownTags ? <span className="block text-ink-2">{TAGS_UNUSED}</span> : null}
              </>
            }
            changed={scout.isDirty("starting_tags")}
          >
            <ListInput value={sc.starting_tags} onChange={(v) => scout.patch({ starting_tags: v })} mono className="max-w-md" />
          </Field>
        </SettingsPanel>
        {screened ? (
          <div className="max-w-2xl">
            {/* the full text the language model gets, with the saved criteria (I27), as on Language model → Prompts */}
            <CollapsibleButton
              open={sentOpen}
              onToggle={() => {
                const next = !sentOpen;
                setSentOpen(next);
                if (next) prompt.mutate({ kind: "scoring" });
              }}
            >
              Screening prompt in use
            </CollapsibleButton>
            {sentOpen ? (
              prompt.isPending ? (
                <Working className="mt-2 text-label">Building</Working>
              ) : prompt.isError ? (
                <p className="mt-2 text-label text-danger">{(prompt.error as Error).message}</p>
              ) : prompt.data ? (
                <pre className="mt-2 rounded-md bg-bg px-3.5 py-3 font-mono text-mono-small text-ink-2 whitespace-pre-wrap max-h-[32rem] overflow-y-auto">{`${prompt.data.system}\n\n${prompt.data.text}`}</pre>
              ) : null
            ) : null}
          </div>
        ) : null}
      </div>
    </SettingsPage>
  );
}
