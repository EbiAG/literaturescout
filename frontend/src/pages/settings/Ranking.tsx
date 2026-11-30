import { useState } from "react";
import { Link } from "react-router-dom";
import { Button } from "@/components/Button";
import { CollapsibleButton } from "@/components/Collapsible";
import { EmptyState } from "@/components/EmptyState";
import { PaperTitle, plainTitle } from "@/components/PaperTitle";
import { Working } from "@/components/Working";
import { Field, NumberInput, Panel, Row, Segmented, Select, SwitchNumber, SwitchRow, TextInput } from "@/components/Form";
import { SectionHeader, SettingsPage } from "@/components/layout/SectionHeader";
import { type Column, Table, TableRow } from "@/components/layout/Table";
import { KeyPanel, keyStatusText } from "@/components/settings/KeyPanel";
import { SettingsPanel, StackedRow, ValueRow, useEditor } from "@/components/settings/SettingsPanel";
import { plural } from "@/lib/format";
import {
  type EmbeddingsSettings,
  type Preview,
  useDownloadStatus,
  useEmbedTest,
  useEmbeddingsOptions,
  useKeyStatus,
  usePreview,
  useRemoveModel,
  useSettings,
  useStartDownload,
} from "@/lib/settings";
import { providerOf, useSectionDraft } from "@/lib/settingsForm";
import { cn } from "@/lib/utils";

/**
 * Settings → Ranking: the model behind the digest's ranking (an embedding
 * model, a word this page keeps to model names and Help). Where it runs
 * mirrors the Language model page: on this computer, or a cloud account. Both
 * are the `endpoint` mode, told apart by the server's address. The in-app
 * model (`local`, an add-on the installer does not offer) shows only where the
 * add-on is installed or already chosen. The Digest control is on General →
 * Modules; this page is greyed while the digest is off. Days with a map are
 * mapped from the Ranking map in Digests.
 */
type Where = "local" | "api" | "app";

const WHERE_LABEL: Record<Where, string> = { local: "On this computer", api: "Cloud account", app: "Inside the app" };

const WHERE_HELP: Record<Where | "none", string> = {
  none: "Not set up yet: choose where the ranking model runs.",
  local: "Ollama, LM Studio or any locally accessible tool.",
  api: "A cloud account with a provider such as OpenAI, using an API key.",
  app: "The app runs a model itself. Needs the local-embeddings add-on in the app's environment.",
};

/** On this computer or in the lab: a loopback, private or single-label host. */
function isLocalUrl(url: string): boolean {
  let host: string;
  try {
    host = new URL(url).hostname.replace(/^\[|\]$/g, "");
  } catch {
    return true; // not an address yet: still being typed
  }
  return (
    host === "localhost" ||
    host === "::1" ||
    !host.includes(".") ||
    host.endsWith(".local") ||
    /^127\./.test(host) ||
    /^10\./.test(host) ||
    /^192\.168\./.test(host) ||
    /^172\.(1[6-9]|2\d|3[01])\./.test(host)
  );
}

function whereOf(d: EmbeddingsSettings): Where | "none" {
  if (d.mode === "off") return "none";
  if (d.mode === "local") return "app";
  return isLocalUrl(d.base_url) ? "local" : "api";
}

const sameUrl = (a: string, b: string) => a.replace(/\/$/, "") === b.replace(/\/$/, "");

/** The model picker (DESIGN.md Layout, rule 5): size right-aligned mono; Use / Download / Remove in the fixed last column. */
const MODEL_COLS: Column[] = [
  { key: "model", label: "Model", width: "minmax(0,1fr)" },
  { key: "size", label: "Size", width: "64px", align: "right", mono: true },
  { key: "runs", label: "Runs on", width: "104px" },
];

/** The preview's papers: fit right-aligned mono, the outcome in a fixed last column. */
const PREVIEW_COLS: Column[] = [
  { key: "fit", label: "Fit", width: "56px", align: "right", mono: true },
  { key: "interest", label: "Closest interest", width: "minmax(0,0.6fr)" },
  { key: "paper", label: "Paper", width: "minmax(0,1fr)" },
  { key: "outcome", label: "", width: "112px", align: "right" },
];

const DEVICES: { value: EmbeddingsSettings["device"]; label: string }[] = [
  { value: "auto", label: "Auto (GPU if it fits)" },
  { value: "cpu", label: "CPU" },
  { value: "cuda", label: "GPU" },
];

export default function RankingPage() {
  const settings = useSettings();
  const options = useEmbeddingsOptions();
  const form = useSectionDraft("embeddings", settings.data?.sections.embeddings);
  const editor = useEditor();
  const test = useEmbedTest();
  // "Custom" picked from the Provider list: the list says Custom even while the address is still a preset's
  const [customPick, setCustomPick] = useState(false);

  if (settings.isPending || options.isPending) return <Working>Loading</Working>;
  if (settings.isError) return <EmptyState title="Could not load the settings">{(settings.error as Error).message}</EmptyState>;
  if (!form.draft || !options.data) return null;
  const d = form.draft;
  const opts = options.data;
  const rankOn = settings.data.sections.scout.mode !== "fetch";
  const setUp = d.mode !== "off";
  const where = whereOf(d);
  // the in-app model only where it can run, or where it is already the choice
  const choices = (["local", "api", ...(opts.local_available || d.mode === "local" ? ["app"] : [])] as Where[]).map((w) => ({ value: w, label: WHERE_LABEL[w] }));
  const presets = Object.entries(opts.presets).filter(([, p]) => p.mode === where);
  const preset = presets.find(([, p]) => sameUrl(p.base_url, d.base_url))?.[0] ?? "custom";
  const picked = customPick ? "custom" : preset;
  const providerName = preset === "custom" ? undefined : opts.presets[preset]?.name;
  const screened = settings.data.sections.scout.mode === "model";
  const choose = (w: Where) => {
    if (w === where) return;
    setCustomPick(false);
    if (w === "app") return form.patch({ mode: "local", model: opts.catalogue[0]?.repo_id ?? d.model });
    const first = Object.values(opts.presets).find((p) => p.mode === w);
    if (first) form.patch({ mode: "endpoint", base_url: first.base_url, model: first.model });
  };
  const rankOff = (
    <>
      The Digest module is off: switch it on in Settings → <Link to="/settings/general">General</Link>.
    </>
  );

  return (
    <SettingsPage
      title="Ranking"
      description="Orders each day's papers by how well they fit your interests, and keeps the best for the digest."
    >
      <div className="space-y-3">
      <SettingsPanel
        title="Ranking model"
        help="Model used to rank the papers from your feeds."
        state={editor.panel("model", form)}
        disabled={!rankOn}
        disabledHint={rankOff}
        openWhen={rankOn && !setUp}
        readView={
          <>
            <ValueRow label="Where it runs" value={where === "none" ? "" : WHERE_LABEL[where]} empty="Not set up" />
            {where === "local" || where === "api" ? (
              providerName ? (
                <ValueRow label="Provider" value={providerName} />
              ) : (
                <Row
                  label="Provider"
                  value={
                    <>
                      Custom (<span className="font-mono text-mono-small">{d.base_url}</span>)
                    </>
                  }
                />
              )
            ) : null}
            {setUp ? <ValueRow label="Model" value={d.model} mono /> : null}
            {where === "api" ? <KeyRow baseUrl={d.base_url} envName={d.api_key_env} /> : null}
            {where === "app" ? <ValueRow label="Device" value={DEVICES.find((x) => x.value === d.device)?.label ?? d.device} /> : null}
          </>
        }
        formActions={
          setUp ? (
            <>
              <Button variant="secondary" busy={test.isPending} onClick={() => test.mutate(d)}>
                Test
              </Button>
              <span className="text-label text-muted-foreground">Test the model</span>
            </>
          ) : undefined
        }
      >
        <Field label="Where it runs" help={WHERE_HELP[where]} changed={form.isDirty("mode")}>
          <Segmented value={where} onChange={(v) => choose(v as Where)} options={choices} label="Where the ranking model runs" />
        </Field>
        {where === "local" || where === "api" ? (
          <>
            <Field label="Provider" help="Fills in the server address and a default model. For another tool, choose Custom and enter its address." changed={form.isDirty("base_url")}>
              <Select
                value={picked}
                onChange={(v) => {
                  setCustomPick(v === "custom");
                  const p = opts.presets[v];
                  if (p) form.patch({ base_url: p.base_url, model: p.model });
                }}
                options={[...presets.map(([k, p]) => ({ value: k, label: p.name })), { value: "custom", label: "Custom" }]}
                className="max-w-xs"
              />
            </Field>
            <Field label="Server address" help="Up to and including /v1." changed={form.isDirty("base_url")}>
              <TextInput value={d.base_url} onChange={(v) => form.set("base_url", v)} mono className="max-w-md" />
            </Field>
            <Field label="Model" help="The name of the embedding model used to rank papers, for example qwen3-embedding:8b or text-embedding-3-small." changed={form.isDirty("model")}>
              <TextInput value={d.model} onChange={(v) => form.set("model", v)} mono className="max-w-md" />
            </Field>
            {where === "api" ? <KeyPanel envName={d.api_key_env} onEnvName={(v) => form.set("api_key_env", v)} baseUrl={d.base_url} providerName={providerName} /> : null}
          </>
        ) : null}
        {where === "app" ? <LocalModels draft={d} onModel={(m) => form.set("model", m)} onDevice={(v) => form.set("device", v)} /> : null}
      </SettingsPanel>

      {test.data ? (
        <Panel className={cn("max-w-2xl", !test.data.ok && "border-danger-line")}>
          <Row label="Model" value={test.data.label} mono />
          {test.data.ok ? (
            <>
              <Row
                label="Time"
                value={
                  <>
                    <span className="font-mono text-mono-small tabular">{test.data.seconds} s</span> (first call includes loading)
                  </>
                }
              />
              <Row
                label="“division of labour in social insects”"
                value={
                  <>
                    ants <span className="font-mono text-mono-small tabular">{test.data.similarity_ants}</span>, lemon cake{" "}
                    <span className="font-mono text-mono-small tabular">{test.data.similarity_cake}</span>
                  </>
                }
              />
            </>
          ) : (
            <StackedRow label="Error" value={test.data.error ?? "Failed"} danger />
          )}
        </Panel>
      ) : test.isError ? (
        <p className="text-label text-danger">{(test.error as Error).message}</p>
      ) : null}
      </div>

      <SettingsPanel
        title="Papers kept"
        help={
          <>
            Settings to rank papers.
            {d.themes.length === 0 && rankOn ? <span className="block text-ink-2">No interests yet, so the ranking does not run.</span> : null}
          </>
        }
        state={editor.panel("ranking", form)}
        disabled={!rankOn}
        disabledHint={rankOff}
        className="max-w-2xl"
        readView={
          <>
            <ValueRow label="Papers kept per day" value={d.top_n} />
            <ValueRow label="Spot checks" value={d.audit_sample === 0 ? "Off" : `${d.audit_sample} per day`} />
            <ValueRow label="Never skip title-only papers" value={d.protect_title_only} />
          </>
        }
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <Field
            className="sm:col-span-2"
            label="Papers kept per day"
            help="How many papers the ranking keeps each day, best fit first. Only papers with an abstract count. In a Ranked digest, these papers are the digest. In a Screened digest, the language model reads them next."
            changed={form.isDirty("top_n")}
          >
            <NumberInput value={d.top_n} onChange={(v) => form.set("top_n", v)} min={1} step={10} />
          </Field>
          {/* greyed unless the digest is Screened: only then does the language model read papers */}
          <div className={cn("sm:col-span-2", !screened && "opacity-60")} inert={!screened} aria-disabled={!screened || undefined}>
            <SwitchNumber
              value={d.audit_sample}
              onChange={(v) => form.set("audit_sample", v)}
              label="Spot checks"
              help={
                <>
                  How many lower-ranked papers also go to the language model, to catch what the ranking misses.
                  {!screened ? <span className="block text-ink-2">Used only when the digest is Screened.</span> : null}
                </>
              }
              numberLabel="Per day"
              remember="embeddings.audit_sample"
              fallback={5}
              changed={form.isDirty("audit_sample")}
            />
          </div>
          <div className="sm:col-span-2">
            <SwitchRow
              on={d.protect_title_only}
              onChange={(v) => form.set("protect_title_only", v)}
              label="Never skip title-only papers"
              help="Without an abstract, the ranking can't judge a paper well. When this is on, these papers go through too, on top of the number above. A Ranked digest lists them. In a Screened digest, the language model judges them by their title."
            />
          </div>
        </div>
      </SettingsPanel>

      {rankOn && setUp ? <PreviewSection draft={d} storedDays={opts.stored_days} /> : null}
    </SettingsPage>
  );
}

/** The read view's key line, as on the Language model page. */
function KeyRow({ baseUrl, envName }: { baseUrl: string; envName: string }) {
  const provider = providerOf(baseUrl);
  const key = useKeyStatus(provider, envName);
  if (!provider) return <Row label="API key" value="No server address yet" danger />;
  return <Row label="API key" value={keyStatusText(key.data, "key", true)} danger={key.data ? !key.data.found : false} />;
}

// ---- local models ---------------------------------------------------------------

function LocalModels({ draft, onModel, onDevice }: { draft: EmbeddingsSettings; onModel: (m: string) => void; onDevice: (v: EmbeddingsSettings["device"]) => void }) {
  const options = useEmbeddingsOptions();
  const start = useStartDownload();
  const remove = useRemoveModel();
  const [custom, setCustom] = useState("");
  const [confirmRemove, setConfirmRemove] = useState<string | null>(null);
  const status = useDownloadStatus(true);
  const dl = status.data;
  const running = Boolean(dl?.running);
  const opts = options.data;
  if (!opts) return null;
  return (
    <div className="space-y-3">
      {!opts.local_available ? (
        <p className="rounded-md bg-danger-soft border border-danger-line px-3.5 py-2.5 text-body text-ink">
          The local-embeddings add-on is not installed, so a model inside the app cannot be loaded. Use “On this computer” instead, or ask whoever installed the app to add it (
          <code className="font-mono text-mono-small">uv sync --extra local-embeddings</code>).
        </p>
      ) : null}
      <p className="text-label text-muted-foreground">Use picks the model for this form; Download and Remove act on the disk at once and do not wait for Save.</p>
      <Table columns={MODEL_COLS} actions="120px" valign="start" className="bg-bg">
        {opts.catalogue.map((m) => {
          const selected = m.repo_id.toLowerCase() === draft.model.toLowerCase();
          const confirming = confirmRemove === m.repo_id;
          return (
            <TableRow
              key={m.repo_id}
              className={cn(selected && "bg-accent-soft/40")}
              cells={{
                model: (
                  <>
                    <div className="font-mono text-mono-small text-ink truncate" title={m.repo_id}>
                      {m.repo_id}
                    </div>
                    <div className="text-label text-muted-foreground">{m.installed ? "Installed" : "Not downloaded"}</div>
                    {/* the note under the name: the form is too narrow for a column of its own */}
                    {m.note ? <div className="text-label text-muted-foreground">{m.note}</div> : null}
                  </>
                ),
                size: <span className="text-ink-2">{m.size_mb >= 1000 ? `${(m.size_mb / 1000).toFixed(1)} GB` : `${m.size_mb} MB`}</span>,
                runs: <span className="text-label text-ink-2">{m.vram_gb ? `GPU with ${m.vram_gb} GB free` : "CPU"}</span>,
              }}
              actions={
                <>
                  {selected ? <span className="text-label text-ink font-medium">Selected</span> : <Button variant="text" onClick={() => onModel(m.repo_id)}>Use</Button>}
                  {m.installed ? (
                    <Button variant="danger-text" disabled={remove.isPending || confirming} onClick={() => setConfirmRemove(m.repo_id)}>
                      Remove
                    </Button>
                  ) : (
                    <Button variant="text" disabled={running} busy={start.isPending && start.variables === m.repo_id} onClick={() => start.mutate(m.repo_id)}>
                      Download
                    </Button>
                  )}
                </>
              }
              after={
                confirming ? (
                  // the confirm on a line of its own, so the actions column keeps its width
                  <div className="flex flex-wrap items-center justify-end gap-2 pt-1">
                    <Button variant="danger" busy={remove.isPending} onClick={() => remove.mutate(m.repo_id, { onSettled: () => setConfirmRemove(null) })}>
                      Remove
                    </Button>
                    <Button variant="secondary" disabled={remove.isPending} onClick={() => setConfirmRemove(null)}>
                      Cancel
                    </Button>
                  </div>
                ) : null
              }
            />
          );
        })}
      </Table>
      <div className="flex flex-wrap items-start gap-x-2 gap-y-3">
        <Field label="Custom Hugging Face id" help="For example intfloat/multilingual-e5-small." className="flex-1 min-w-64">
          <div className="flex gap-2">
            <TextInput value={custom} onChange={setCustom} mono placeholder="org/model" />
            <Button
              variant="secondary"
              disabled={!custom.includes("/") || running}
              busy={start.isPending && start.variables === custom.trim()}
              onClick={() => start.mutate(custom.trim(), { onSuccess: () => onModel(custom.trim()) })}
            >
              Download
            </Button>
          </div>
        </Field>
        <Field label="Device" className="min-w-40">
          <Select value={draft.device} onChange={onDevice} options={DEVICES} />
        </Field>
      </div>
      {dl && (dl.running || dl.done || dl.error) ? (
        <div className={cn("rounded-md px-3.5 py-2.5 text-label", dl.error ? "bg-danger-soft text-danger" : "bg-bg text-ink-2")}>
          <div className="font-medium">
            {dl.running ? <Working inline className="text-inherit">Downloading {dl.repo_id}</Working> : dl.error ? `Download of ${dl.repo_id} failed` : `Downloaded ${dl.repo_id}`}
          </div>
          {dl.lines.slice(-3).map((ln, i) => (
            <div key={i} className="font-mono text-mono-small">
              {ln}
            </div>
          ))}
          {dl.error ? <div className="font-mono text-mono-small">{dl.error}</div> : null}
        </div>
      ) : null}
      {start.isError ? <p className="text-label text-danger">{(start.error as Error).message}</p> : null}
      <p className="text-label text-muted-foreground">Models are stored under {opts.models_dir}, never in your user profile.</p>
    </div>
  );
}

// ---- preview --------------------------------------------------------------------

function PreviewSection({ draft, storedDays }: { draft: EmbeddingsSettings; storedDays: string[] }) {
  const preview = usePreview();
  const [date, setDate] = useState<string>("latest");
  const [showAll, setShowAll] = useState(false);
  const p = preview.data;
  const run = () =>
    preview.mutate({
      themes: draft.themes,
      top_n: draft.top_n,
      date: date === "latest" ? undefined : date,
      overrides: { mode: draft.mode, model: draft.model, base_url: draft.base_url, device: draft.device, api_key_env: draft.api_key_env },
    });
  return (
    <section className="space-y-3">
      <SectionHeader
        title="Preview on a past day"
        description="Ranks a past day's papers again with your current interests and settings, without changing anything. Useful to test changes."
        actions={
          storedDays.length ? (
            <Button variant="secondary" disabled={draft.themes.length === 0} busy={preview.isPending} onClick={run}>
              Preview ranking
            </Button>
          ) : null
        }
      />
      {storedDays.length ? (
        <Field label="Day" className="max-w-48">
          <Select value={date} onChange={setDate} options={[{ value: "latest", label: "Latest" }, ...[...storedDays].reverse().map((d) => ({ value: d, label: d }))]} />
        </Field>
      ) : (
        <p className="text-body text-ink-2">No day to preview yet: days appear here after the digest has run.</p>
      )}
      {preview.isError ? <p className="text-label text-danger">{(preview.error as Error).message}</p> : null}
      {p ? (
        <div className="space-y-4">
          <p className="text-label text-ink-2 tabular">
            {summary(p)}
            {p.model_mismatch ? <span className="text-ink-2"> · That day was mapped with {p.stored_model}, so the results mix two models.</span> : null}
          </p>
          <div className="grid gap-6 lg:grid-cols-2">
            <Histogram p={p} />
            <Scatter p={p} />
          </div>
          <Table columns={PREVIEW_COLS}>
            {(showAll ? p.rows : p.rows.slice(0, p.kept + 10)).map((r, i) => (
              <TableRow
                key={`${r.doi ?? r.title}-${i}`}
                className={cn(!r.kept && "bg-bg")}
                cells={{
                  fit: <span className="text-ink-2">{r.score.toFixed(3)}</span>,
                  interest: (
                    <div className="text-label text-ink-2 truncate" title={Object.entries(r.fits).map(([k, v]) => `${k}: ${v.toFixed(3)}`).join("\n")}>
                      {r.best_theme}
                    </div>
                  ),
                  paper: (
                    <div className="text-body text-ink truncate" title={plainTitle(r.title)}>
                      {r.doi ? (
                        <a href={`https://doi.org/${r.doi}`} target="_blank" rel="noreferrer" className="text-ink no-underline hover:text-link hover:underline">
                          <PaperTitle title={r.title} />
                        </a>
                      ) : (
                        <PaperTitle title={r.title} />
                      )}
                      {r.title_only ? <span className="text-label italic text-muted-foreground"> · Title only</span> : null}
                    </div>
                  ),
                  outcome: (
                    <span className="text-label">
                      {r.kept ? <span className="text-ink font-medium">{r.protected ? "Kept (title only)" : "Kept"}</span> : r.near_miss ? <span className="text-muted-foreground">Just below</span> : <span className="text-muted-foreground">Skipped</span>}
                    </span>
                  ),
                }}
              />
            ))}
            {p.rows.length > p.kept + 10 ? (
              <div className="md:col-span-full px-4 py-2">
                <CollapsibleButton open={showAll} onToggle={() => setShowAll((s) => !s)}>
                  All {p.rows.length} papers
                </CollapsibleButton>
              </div>
            ) : null}
          </Table>
        </div>
      ) : null}
    </section>
  );
}

/** RK21: "{date}: {n} papers. Kept {k}: the best {top} and {t} title-only. Skipped {s}. Lowest fit kept {x}." */
function summary(p: Preview): string {
  const titleOnly = p.rows.filter((r) => r.kept && r.protected).length;
  const kept = titleOnly ? `Kept ${p.kept}: the best ${p.kept - titleOnly} and ${titleOnly} title-only.` : `Kept ${p.kept}.`;
  return `${p.date}: ${plural(p.pool, "paper")}. ${kept} Skipped ${p.cut}. Lowest fit kept ${p.cutoff ?? "–"}.`;
}

function Histogram({ p }: { p: Preview }) {
  const max = Math.max(1, ...p.histogram.map((b) => b.count));
  return (
    <figure className="space-y-1">
      <figcaption className="text-label text-muted-foreground">Fit of the day's papers. Scores in blue are kept; the dashed line is the lowest fit kept.</figcaption>
      <div className="relative h-28 flex items-end gap-px rounded-md bg-bg px-2 pt-2">
        {p.histogram.map((b, i) => {
          const cutoffHere = p.cutoff != null && b.from <= p.cutoff && p.cutoff < b.to;
          return (
            <div key={i} className="relative flex-1 flex flex-col justify-end h-full" title={`${b.from.toFixed(3)} to ${b.to.toFixed(3)}: ${b.count} (${b.kept} kept)`}>
              <div className="w-full bg-control rounded-t-xs" style={{ height: `${(b.count / max) * 100}%` }}>
                <div className="w-full bg-link rounded-t-xs" style={{ height: `${b.count ? (b.kept / b.count) * 100 : 0}%` }} />
              </div>
              {cutoffHere ? <div className="absolute inset-y-0 left-0 border-l-2 border-dashed border-ink-2" aria-hidden /> : null}
            </div>
          );
        })}
      </div>
      <div className="flex justify-between font-mono text-mono-small text-muted-foreground tabular">
        <span>{p.histogram[0]?.from.toFixed(2)}</span>
        <span>{p.histogram[p.histogram.length - 1]?.to.toFixed(2)}</span>
      </div>
    </figure>
  );
}

function Scatter({ p }: { p: Preview }) {
  const pts = p.scatter.points;
  if (!pts.length) {
    return (
      <figure className="space-y-1">
        <figcaption className="text-label text-muted-foreground">Fit against the language model's score: no screened papers for this day yet.</figcaption>
        <div className="h-28 rounded-md bg-bg" />
      </figure>
    );
  }
  const xs = pts.map((q) => q.embed_score);
  const x0 = Math.min(...xs);
  const x1 = Math.max(...xs);
  const W = 320;
  const H = 150;
  const pad = 22;
  const sx = (x: number) => pad + ((x - x0) / Math.max(x1 - x0, 1e-6)) * (W - pad - 8);
  const sy = (y: number) => H - pad - ((y - 1) / 9) * (H - pad - 8);
  return (
    <figure className="space-y-1">
      <figcaption className="text-label text-muted-foreground">
        Fit (across) against the language model's score (up) for the papers it read{p.scatter.model ? ` with ${p.scatter.model}` : ""}.
        {p.scatter.misses != null ? ` Spot checks: ${p.scatter.misses} of ${p.scatter.audit?.length ?? 0} would have been kept.` : ""}
      </figcaption>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full max-w-[420px] rounded-md bg-bg text-muted-foreground" role="img" aria-label="Fit against the language model's score">
        <line x1={pad} y1={H - pad} x2={W - 4} y2={H - pad} stroke="currentColor" strokeWidth="1" />
        <line x1={pad} y1={4} x2={pad} y2={H - pad} stroke="currentColor" strokeWidth="1" />
        {[1, 5, 7, 10].map((y) => (
          <text key={y} x={pad - 4} y={sy(y) + 3} textAnchor="end" fontSize="9" fill="currentColor" fontFamily="var(--font-mono)">
            {y}
          </text>
        ))}
        <line x1={pad} y1={sy(7)} x2={W - 4} y2={sy(7)} stroke="currentColor" strokeWidth="0.5" strokeDasharray="3 3" />
        {pts.map((q, i) => (
          <circle key={i} cx={sx(q.embed_score)} cy={sy(q.score)} r="3.5" className={q.bucket === "keep" ? "fill-link" : q.bucket === "maybe" ? "fill-ink-2" : "fill-control"} opacity="0.85">
            <title>
              {q.title} · fit {q.embed_score.toFixed(3)} · score {q.score}
            </title>
          </circle>
        ))}
        <text x={W - 4} y={H - 6} textAnchor="end" fontSize="9" fill="currentColor" fontFamily="var(--font-mono)">
          {x1.toFixed(2)}
        </text>
        <text x={pad} y={H - 6} textAnchor="start" fontSize="9" fill="currentColor" fontFamily="var(--font-mono)">
          {x0.toFixed(2)}
        </text>
      </svg>
    </figure>
  );
}
