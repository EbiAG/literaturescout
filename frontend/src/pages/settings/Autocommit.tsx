import { Button } from "@/components/Button";
import { Field, Panel, Row, SwitchRow, TextInput } from "@/components/Form";
import { SectionHeader } from "@/components/layout/SectionHeader";
import { LiveSwitch, SettingsPanel, StackedRow, ValueRow, type useEditor, useLiveSetting } from "@/components/settings/SettingsPanel";
import { type SettingsResponse, useAutocommitDryRun, useAutocommitStatus } from "@/lib/settings";
import { useSectionDraft } from "@/lib/settingsForm";

/**
 * The Autocommit panel at the bottom of Settings → Notes folder (its own page
 * until 2026-11-29; /settings/autocommit leads here). The job commits the
 * digests and notes folders to the repository the notes folder is in; the
 * repository, the folders and the message prefix are config-file settings
 * (`[autocommit] repo`, `paths`, `message_prefix`).
 */
export function AutocommitPanel({ settings, editor }: { settings: SettingsResponse; editor: ReturnType<typeof useEditor> }) {
  const status = useAutocommitStatus();
  const form = useSectionDraft("autocommit", settings.sections.autocommit);
  const live = useLiveSetting("autocommit");
  const dry = useAutocommitDryRun();
  if (!form.draft) return null;
  const d = form.draft;
  const st = status.data;
  const enabled = settings.sections.autocommit.enabled;

  return (
    <section className="space-y-3 max-w-2xl" id="autocommit">
      <SectionHeader title="Autocommit" description="Commits and pushes the digests and notes folders to their git repository on a schedule." />
      <LiveSwitch
        on={enabled}
        onChange={(v) => void live.set({ enabled: v })}
        label="Schedule the Autocommit job"
        hint={st?.git && !st.repo ? "The notes folder is not in a git repository, so there is nothing to commit." : undefined}
        live={live}
      />

      <Panel>
        {st?.git ? <StackedRow label="Git" value={st.git} mono /> : <Row label="Git" value={st ? "Git is not installed" : "Checking"} danger={Boolean(st)} />}
        {st?.repo ? (
          <StackedRow label="Repository" value={st.repo} mono />
        ) : st?.error ? (
          <StackedRow label="Repository" value={st.error} danger />
        ) : (
          <Row label="Repository" value="Checking" />
        )}
        {st?.paths?.length ? <StackedRow label="Folders committed" value={st.paths.join(", ")} mono /> : <Row label="Folders committed" value="None" />}
      </Panel>

      <SettingsPanel
        title=""
        state={editor.panel("autocommit", form)}
        disabled={!enabled}
        disabledHint="Switch on the job above."
        readView={
          <>
            <ValueRow label="Branch" value={d.branch} mono />
            <ValueRow label="Remote" value={d.remote} mono />
            <ValueRow label="Push after committing" value={d.push} />
          </>
        }
        actions={
          <Button variant="secondary" disabled={!st?.repo} busy={dry.isPending} onClick={() => dry.mutate()}>
            Show what would be committed
          </Button>
        }
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Branch" help="Commits only while this branch is checked out." changed={form.isDirty("branch")}>
            <TextInput value={d.branch} onChange={(v) => form.set("branch", v)} mono />
          </Field>
          <Field label="Remote" changed={form.isDirty("remote")}>
            <TextInput value={d.remote} onChange={(v) => form.set("remote", v)} mono disabled={!d.push} />
          </Field>
        </div>
        <SwitchRow on={d.push} onChange={(v) => form.set("push", v)} label="Push after committing" changed={form.isDirty("push")} />
      </SettingsPanel>

      {enabled && dry.isError ? <p className="text-label text-danger">{(dry.error as Error).message}</p> : null}
      {enabled && dry.data ? (
        <pre className="rounded-md bg-bg px-3.5 py-3 font-mono text-log text-ink-2 overflow-x-auto whitespace-pre">{dry.data.lines.join("\n") || "Nothing to commit."}</pre>
      ) : null}
    </section>
  );
}
