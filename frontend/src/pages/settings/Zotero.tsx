import { type ReactNode, useState } from "react";
import { Link } from "react-router-dom";
import { Button } from "@/components/Button";
import { EmptyState } from "@/components/EmptyState";
import { Working } from "@/components/Working";
import { Field, ListInput, NumberInput, Panel, Row, Segmented, SwitchNumber, SwitchRow, TextInput } from "@/components/Form";
import { SectionHeader, SettingsPage } from "@/components/layout/SectionHeader";
import { ConfirmRemove, LiveSwitch, SettingsPanel, StackedRow, ValueRow, useEditor, useLiveSetting } from "@/components/settings/SettingsPanel";
import { formatStamp, plural } from "@/lib/format";
import { type ZoteroSettings, useKeyStore, useSettings } from "@/lib/settings";
import { useSectionDraft } from "@/lib/settingsForm";
import { useZoteroRefresh, useZoteroStatus } from "@/lib/status";
import { cn } from "@/lib/utils";

/** The Highlights choice (zotero.highlights). */
const HIGHLIGHTS: Record<ZoteroSettings["highlights"], string> = { off: "Off", note: "In the note", pdf: "In the note and on the PDF" };

/**
 * Settings → Zotero. The account and the library check serve the digest badges
 * and the Papers page on their own (the Library panel too); the Workflow and
 * Paper notes panels exist for the Paper notes job and are greyed while it is off.
 */
export default function ZoteroPage() {
  const zotero = useZoteroStatus();
  const refresh = useZoteroRefresh();
  const settings = useSettings();
  const form = useSectionDraft("zotero", settings.data?.sections.zotero);
  const notes = useSectionDraft("notes", settings.data?.sections.notes);
  const live = useLiveSetting("zotero");
  const editor = useEditor();
  const z = zotero.data;
  const d = form.draft;
  const n = notes.draft;
  const notesOn = Boolean(settings.data?.sections.notes.enabled);
  const zs = settings.data?.sections.zotero;
  // runs a day: the Paper notes run times
  const runsPerDay = settings.data ? (settings.data.sections.jobs.schedule.papernotes ?? []).length : null;
  const paceOf = (perRun: number) => (z?.available ? pace(z.counts.queued, perRun, runsPerDay) : null);
  const notesOff = (
    <>
      The Paper notes module is off: switch it on in Settings → <Link to="/settings/general">General</Link>.
    </>
  );

  return (
    <SettingsPage title="Zotero" description="Shows which papers are already in your library, and finds the papers you tag for notes.">
      <section>
        {zotero.isPending ? (
          <Working>Loading</Working>
        ) : zotero.isError ? (
          <EmptyState title="Could not load the Zotero status">{(zotero.error as Error).message}</EmptyState>
        ) : z && !z.available ? (
          <p className="text-body text-ink-2">
            Not connected: enter your Zotero user ID and API key below. Both are on{" "}
            <a href="https://www.zotero.org/settings/keys" target="_blank" rel="noreferrer">
              zotero.org → Settings → Security → Applications
            </a>
            .
          </p>
        ) : z ? (
          <div className="space-y-3">
            <Panel className="max-w-2xl">
              <Row label="Library" value={`${plural(z.items, "paper")}${z.excluded ? ` (${z.excluded} in excluded collections left out)` : ""}`} />
              <Row
                label="Last checked"
                value={
                  z.refreshing ? (
                    <Working inline>Checking</Working>
                  ) : z.fetched ? (
                    <>
                      <span className="font-mono text-mono-small tabular mono-words">{formatStamp(z.fetched)}</span>
                      {z.source === "local" ? ", from Zotero on this computer" : z.source === "web" ? ", from zotero.org" : ""}
                      {z.stale ? " (out of date)" : ""}
                    </>
                  ) : (
                    "Not checked yet"
                  )
                }
              />
              <Row label="Note queue" value={`${z.counts.queued} queued, ${z.counts.in_progress} in progress, ${z.counts.failed} failed, ${z.counts.done} with a note`} />
              {z.error ? <StackedRow label="Last error" value={z.error} danger /> : null}
            </Panel>
            <div className="flex flex-wrap items-center gap-2">
              <Button variant="secondary" busy={refresh.isPending || z.refreshing} onClick={() => refresh.mutate(false)}>
                Check now
              </Button>
              <Button variant="secondary" disabled={refresh.isPending || z.refreshing} onClick={() => refresh.mutate(true)}>
                Reload the whole library
              </Button>
            </div>
            {zs ? (
              <LiveSwitch
                on={zs.local_api}
                onChange={(v) => void live.set({ local_api: v })}
                label="Read from Zotero on this computer"
                help="Reads your library from the Zotero app while it is open, which is faster than connecting via zotero.org."
                hint={
                  zs.local_api && z.local_answers === false
                    ? "Zotero on this computer does not answer: in Zotero, under Settings → Advanced, turn on Allow other applications on this computer to communicate with Zotero."
                    : undefined
                }
                live={live}
              />
            ) : null}
          </div>
        ) : null}
      </section>

      {d ? <CredentialsPanel userIdEnv={d.user_id_env} apiKeyEnv={d.api_key_env} connected={Boolean(z?.available)} /> : null}

      {d ? (
        <SettingsPanel
          title="Workflow"
          help="How Paper notes uses your Zotero tags. Tag a paper with the Queued tag and the next Paper notes run writes its note. The app doesn't touch other tags."
          state={editor.panel("workflow", form)}
          disabled={!notesOn}
          disabledHint={notesOff}
          className="max-w-2xl"
          readView={
            <>
              <ValueRow label="Queued" value={d.tag_queue} mono />
              <ValueRow label="Move the workflow tags" value={d.write_tags} />
              <Row label="In progress" value={d.tag_claimed} mono indent />
              <Row label="Has note" value={d.tag_done} mono indent />
              <Row label="Failed" value={d.tag_failed} mono indent />
              <ValueRow label="Highlights" value={HIGHLIGHTS[d.highlights]} />
              {d.highlights === "pdf" ? <Row label="Highlight tag" value={d.highlight_tag} mono indent /> : null}
            </>
          }
        >
          <Field label="Queued" changed={form.isDirty("tag_queue")} className="max-w-xs">
            <TextInput value={d.tag_queue} onChange={(v) => form.set("tag_queue", v)} mono />
          </Field>
          <SwitchRow
            on={d.write_tags}
            onChange={(v) => form.set("write_tags", v)}
            label="Move the workflow tags"
            help={`${d.tag_queue} → ${d.tag_claimed} while writing, then ${d.tag_done} or ${d.tag_failed}. When off, the app changes no tags and the papers stay queued.`}
            changed={form.isDirty("write_tags")}
          />
          <Under off={!d.write_tags}>
            <div className="grid gap-4 sm:grid-cols-3">
              <Field label="In progress" changed={form.isDirty("tag_claimed")}>
                <TextInput value={d.tag_claimed} onChange={(v) => form.set("tag_claimed", v)} mono disabled={!d.write_tags} />
              </Field>
              <Field label="Has note" changed={form.isDirty("tag_done")}>
                <TextInput value={d.tag_done} onChange={(v) => form.set("tag_done", v)} mono disabled={!d.write_tags} />
              </Field>
              <Field label="Failed" changed={form.isDirty("tag_failed")}>
                <TextInput value={d.tag_failed} onChange={(v) => form.set("tag_failed", v)} mono disabled={!d.write_tags} />
              </Field>
            </div>
          </Under>
          <Field label="Highlights" help="Passages the language model picks from the paper. On the PDF also adds them to the PDF in Zotero." changed={form.isDirty("highlights")}>
            <Segmented
              value={d.highlights}
              onChange={(v) => form.set("highlights", v)}
              options={(["off", "note", "pdf"] as const).map((v) => ({ value: v, label: HIGHLIGHTS[v] }))}
              label="Highlights"
            />
          </Field>
          <Under off={d.highlights !== "pdf"}>
            <Field
              label="Highlight tag"
              help="The tag on the highlights the language model adds to the PDF. Changing it here does not rename the tag in Zotero."
              changed={form.isDirty("highlight_tag")}
              className="max-w-xs"
            >
              <TextInput value={d.highlight_tag} onChange={(v) => form.set("highlight_tag", v)} mono disabled={d.highlights !== "pdf"} />
            </Field>
          </Under>
        </SettingsPanel>
      ) : null}

      {d ? (
        <SettingsPanel
          title="Library"
          state={editor.panel("library", form)}
          className="max-w-2xl"
          readView={
            <>
              <ValueRow label="Excluded collections" value={d.excluded_collections} stacked empty="None" />
              <ValueRow label="Automatic check" value={d.refresh_minutes === 0 ? "Off" : `Every ${d.refresh_minutes} min`} />
            </>
          }
        >
          <Field
            label="Excluded collections"
            help="Papers that are only in these collections never get notes and never appear in the app. A paper also in another collection still does. For example Teaching or Projects/Old. If more than one, give a comma-separated list."
            changed={form.isDirty("excluded_collections")}
          >
            <ListInput value={d.excluded_collections} onChange={(v) => form.set("excluded_collections", v)} />
          </Field>
          <SwitchNumber
            value={d.refresh_minutes}
            onChange={(v) => form.set("refresh_minutes", v)}
            label="Automatic check"
            numberLabel="Every (minutes)"
            remember="zotero.refresh_minutes"
            fallback={15}
            step={5}
            changed={form.isDirty("refresh_minutes")}
          />
        </SettingsPanel>
      ) : null}

      {n ? (
        <SettingsPanel
          title="Paper notes"
          help="Works through the queue newest first, so new papers go before an older backlog."
          state={editor.panel("notes", notes)}
          disabled={!notesOn}
          disabledHint={notesOff}
          className="max-w-2xl"
          readView={
            <>
              <ValueRow label="Notes per run" value={n.max_per_run} />
              {paceOf(n.max_per_run) ? <StackedRow label="Time to clear the queue" value={paceOf(n.max_per_run)} /> : null}
              <ValueRow label="Failure limit" value={n.max_fails} />
              <ValueRow label="Paper length sent (tokens)" value={n.max_paper_tokens} />
            </>
          }
        >
          <div className="grid gap-4 sm:grid-cols-2">
            <Field
              label="Notes per run"
              help={
                <>
                  The most notes a run writes. The rest wait for the next run. {paceOf(n.max_per_run)}
                </>
              }
              changed={notes.isDirty("max_per_run")}
            >
              <NumberInput value={n.max_per_run} onChange={(v) => notes.set("max_per_run", v)} min={1} step={1} />
            </Field>
            <Field label="Failure limit" help={`After this many failures the paper is tagged ${d?.tag_failed ?? "failed"}.`} changed={notes.isDirty("max_fails")}>
              <NumberInput value={n.max_fails} onChange={(v) => notes.set("max_fails", v)} min={1} step={1} />
            </Field>
            <Field
              label="Paper length sent (tokens)"
              help="Longer papers are shortened. The reference list goes first, then the end, which usually holds acknowledgements and funding. Set this about 8,000 tokens below the language model's context window."
              changed={notes.isDirty("max_paper_tokens")}
            >
              <NumberInput value={n.max_paper_tokens} onChange={(v) => notes.set("max_paper_tokens", v)} min={4000} step={2000} />
            </Field>
          </div>
        </SettingsPanel>
      ) : null}
    </SettingsPage>
  );
}

/** Fields that belong to the control above them: inset, greyed while it is off. */
function Under({ off, children }: { off: boolean; children: ReactNode }) {
  return (
    <div className={cn("ml-3 pl-4 border-l-2 border-rule", off && "opacity-60")} aria-disabled={off || undefined}>
      {children}
    </div>
  );
}

/**
 * How long the queue takes at this pace. A run writes at most `perRun` notes
 * (papers skipped without the model do not count, so it is an estimate).
 */
function pace(queued: number, perRun: number, runsPerDay: number | null): ReactNode {
  if (!queued) return "Nothing queued.";
  const head = `${plural(queued, "paper")} queued`;
  if (queued <= perRun) return `${head}: all in the next run.`;
  const runs = Math.ceil(queued / perRun);
  if (runsPerDay === 0)
    return (
      <>
        {head}. Paper notes is not scheduled: add a run time in Settings → <Link to="/settings/jobs">Jobs</Link>.
      </>
    );
  if (!runsPerDay) return `${head}: about ${plural(runs, "run")} at ${perRun} per run.`;
  const days = Math.ceil(runs / runsPerDay);
  return `${head}: ${days === 1 ? "within a day" : `about ${days} days`} at ${perRun} per run, ${plural(runsPerDay, "run")} a day.`;
}

type KeyStatus = { found: boolean; source: string; env_name: string; store_available?: boolean } | undefined;

/** User ID and API key, kept in the system credential store; an environment variable with the configured name wins when set. Values are never shown again. */
function CredentialsPanel({ userIdEnv, apiKeyEnv, connected }: { userIdEnv: string; apiKeyEnv: string; connected: boolean }) {
  const uid = useKeyStore("zotero:user_id", userIdEnv);
  const key = useKeyStore("zotero:api_key", apiKeyEnv);
  const [uidText, setUidText] = useState("");
  const [keyText, setKeyText] = useState("");
  // the same lines, in the same order, as the API key status on Ranking
  const describe = (s: KeyStatus, what: string, env: string) =>
    !s ? "Checking" : !s.found ? `No ${what} yet: store one below or set ${env}.` : s.source === "env" ? `From the environment variable ${s.env_name}.` : "Stored on this computer.";
  return (
    <section className="space-y-2">
      <SectionHeader title="Account" description="Store saves your user ID and API key in your computer's password store, not in the app's files." />
      <div className="rounded-lg border border-border bg-surface p-4 max-w-2xl space-y-4">
        <p className={connected ? "text-label text-success" : "text-label text-muted-foreground"}>{connected ? "Connected" : "Not connected"}</p>
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-2">
            <Field label="User ID" help={describe(uid.status.data, "user ID", userIdEnv)}>
              <div className="flex gap-2">
                <TextInput value={uidText} onChange={setUidText} mono placeholder="1234567" autoComplete="off" />
                <Button variant="secondary" disabled={!uidText.trim()} busy={uid.set.isPending} onClick={() => uid.set.mutate(uidText.trim(), { onSuccess: () => setUidText("") })}>
                  Store
                </Button>
              </div>
            </Field>
            {uid.status.data?.source === "store" ? <ConfirmRemove label="Remove user ID" busy={uid.remove.isPending} onRemove={() => uid.remove.mutate()} /> : null}
          </div>
          <div className="space-y-2">
            <Field label="API key" help={describe(key.status.data, "API key", apiKeyEnv)}>
              <div className="flex gap-2">
                <TextInput type="password" value={keyText} onChange={setKeyText} mono autoComplete="off" />
                <Button variant="secondary" disabled={!keyText.trim()} busy={key.set.isPending} onClick={() => key.set.mutate(keyText.trim(), { onSuccess: () => setKeyText("") })}>
                  Store
                </Button>
              </div>
            </Field>
            {key.status.data?.source === "store" ? <ConfirmRemove label="Remove API key" busy={key.remove.isPending} onRemove={() => key.remove.mutate()} /> : null}
          </div>
        </div>
        {uid.status.data && !uid.status.data.store_available ? (
          <p className="text-label text-danger">
            This computer has no credential store: set the environment variables {userIdEnv} and {apiKeyEnv} manually instead.
          </p>
        ) : null}
        {uid.set.isError || key.set.isError ? <p className="text-label text-danger">{((uid.set.error ?? key.set.error) as Error).message}</p> : null}
      </div>
    </section>
  );
}
