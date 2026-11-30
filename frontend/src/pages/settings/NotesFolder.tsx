import { useEffect, useState } from "react";
import { Button } from "@/components/Button";
import { EmptyState } from "@/components/EmptyState";
import { Field, Row, Segmented, SwitchRow, TextInput } from "@/components/Form";
import { Working } from "@/components/Working";
import { SettingsPage } from "@/components/layout/SectionHeader";
import { LiveSwitch, SettingsPanel, StackedRow, ValueRow, useEditor, useLiveSetting } from "@/components/settings/SettingsPanel";
import { plural } from "@/lib/format";
import { type FoldersSettings, type NotesFolderPlan, type NotesFolderRequest, useNotesFolderApply, useNotesFolderCheck, useSettings } from "@/lib/settings";
import { useSectionDraft } from "@/lib/settingsForm";
import { useReloadAfterRestart } from "@/lib/status";
import { AutocommitPanel } from "./Autocommit";

/** The move's notes (old copies that could not be removed), kept over the restart's reload. */
const LEFT_OVER = "literaturescout.notes-folder.notes";

/**
 * Settings → Notes folder: where the paper notes and the digests live (the
 * app's own folder, or one of the user's that a notes app reads), how a note
 * opens outside the app, whether the app may edit notes, and the Autocommit
 * job that commits the folder. Changing the folder moves the files and
 * restarts the app (services/notes_folder.py).
 */
export default function NotesFolderPage() {
  const settings = useSettings();
  const notes = useSectionDraft("notes", settings.data?.sections.notes);
  const live = useLiveSetting("notes");
  const editor = useEditor();

  if (settings.isPending) return <Working>Loading</Working>;
  if (settings.isError) return <EmptyState title="Could not load the settings">{(settings.error as Error).message}</EmptyState>;
  if (!notes.draft) return null;
  const n = notes.draft;
  const ro = settings.data.readonly;
  const folders = settings.data.sections.folders;
  const external = Boolean(folders.path);
  const openIn = n.open_in || (external ? "link" : "none");
  const vault = ro.paths.obsidian_vault; // the Obsidian vault the folder belongs to, when one was found
  const linkApp = linkedApp(n.open_link);

  return (
    <SettingsPage
      title="Notes folder"
      description="Where the paper notes and digests are kept. Choose a folder of your own if you want to read them in a notes app such as Obsidian."
    >
      <FolderPanel folders={folders} dataDir={ro.paths.data_dir ?? ""} editor={editor} />

      <LiveSwitch
        on={settings.data.sections.notes.allow_write}
        onChange={(v) => void live.set({ allow_write: v })}
        label="Editing notes"
        help="You can edit Key takeaways, the tags and My notes in the app. The rest comes from Zotero and the language model."
        live={live}
      />

      <SettingsPanel
        title="Open in"
        help="Adds a button to each paper that opens its note in your notes app."
        state={editor.panel("open", notes)}
        readView={
          <>
            <ValueRow label="Notes app" value={openIn === "link" && linkApp !== "other" ? LINKED[linkApp] : OPEN_IN[openIn]} />
            {openIn === "link" && linkApp === "obsidian" ? <StackedRow label="Vault" value={vault ?? "No vault found: the folder is used as the vault"} mono={Boolean(vault)} /> : null}
            {openIn === "link" && linkApp === "other" ? <StackedRow label="Link" value={n.open_link} mono /> : null}
          </>
        }
      >
        <Field label="Notes app" changed={notes.isDirty("open_in")}>
          <Segmented
            value={openIn}
            onChange={(v) => notes.set("open_in", v)}
            options={(["none", "default", "link"] as const).map((v) => ({ value: v, label: OPEN_IN[v] }))}
            label="Notes app"
          />
        </Field>
        {openIn === "link" ? (
          <Field
            label="App"
            changed={notes.isDirty("open_link")}
            help={linkApp === "obsidian" ? (vault ? `Vault found: ${vault}` : "No Obsidian vault found: the folder is used as the vault.") : undefined}
          >
            <Segmented
              value={linkApp}
              onChange={(v) => notes.set("open_link", v === "obsidian" ? "" : v === "vscode" ? VSCODE_LINK : linkApp === "other" ? n.open_link : OBSIDIAN_LINK)}
              options={(["obsidian", "vscode", "other"] as const).map((v) => ({ value: v, label: LINKED[v] }))}
              label="App"
            />
          </Field>
        ) : null}
        {openIn === "link" && linkApp === "other" ? (
          <Field label="Link" help="{file} is the note inside the folder, {path} its full path, {folder} the folder's name. Help has examples." changed={notes.isDirty("open_link")}>
            <TextInput value={n.open_link} onChange={(v) => notes.set("open_link", v)} mono />
          </Field>
        ) : null}
      </SettingsPanel>

      <AutocommitPanel settings={settings.data} editor={editor} />
    </SettingsPage>
  );
}

const OPEN_IN = { none: "None", default: "Default app", link: "Linked app" } as const;
const LINKED = { obsidian: "Obsidian", vscode: "VS Code", other: "Other" } as const;
// config.py: an empty link is Obsidian with the vault found by the server; Other starts from Obsidian's own pattern
const OBSIDIAN_LINK = "obsidian://open?vault={folder}&file={file}";
const VSCODE_LINK = "vscode://file/{path}";

function linkedApp(link: string): keyof typeof LINKED {
  return !link ? "obsidian" : link === VSCODE_LINK ? "vscode" : "other";
}

type Draft = { where: "app" | "external"; path: string; notes: string; digests: string; move: boolean };

function FolderPanel({ folders, dataDir, editor }: { folders: FoldersSettings; dataDir: string; editor: ReturnType<typeof useEditor> }) {
  const current: Draft = { where: folders.path ? "external" : "app", path: folders.path ?? "", notes: folders.notes, digests: folders.digests, move: true };
  const [d, setD] = useState<Draft>(current);
  const [plan, setPlan] = useState<NotesFolderPlan | null>(null);
  const check = useNotesFolderCheck();
  const apply = useNotesFolderApply();
  const restarting = Boolean(apply.data?.restarting);
  useReloadAfterRestart(restarting);
  // old copies that could not be removed: from this move, or from the one before the restart
  const [leftOver] = useState<string[]>(() => {
    try {
      return JSON.parse(sessionStorage.getItem(LEFT_OVER) ?? "[]") as string[];
    } catch {
      return [];
    }
  });
  useEffect(() => sessionStorage.removeItem(LEFT_OVER), []);
  const notesOut = apply.data?.notes.length ? apply.data.notes : leftOver;
  const doApply = () =>
    apply.mutate(body(), {
      onSuccess: (r) => {
        if (r.notes.length) sessionStorage.setItem(LEFT_OVER, JSON.stringify(r.notes));
      },
    });

  const external = d.where === "external";
  const changed =
    Number(d.where !== current.where) +
    (external ? Number(d.path.trim() !== current.path) + Number(d.notes.trim() !== current.notes) + Number(d.digests.trim() !== current.digests) : 0);
  const body = (): NotesFolderRequest => ({ path: external ? d.path.trim() : null, notes: d.notes.trim(), digests: d.digests.trim(), move: d.move });
  const set = (patch: Partial<Draft>) => {
    setD((x) => ({ ...x, ...patch }));
    setPlan(null); // a change invalidates the summary
    check.reset();
    apply.reset();
  };

  const base = editor.panel("folder", []);
  const error = check.error ? (check.error as Error).message : (check.data?.problems[0] ?? null);
  const state = {
    ...base,
    dirty: changed > 0,
    changed,
    saving: check.isPending,
    error,
    onEdit: () => {
      setD(current);
      setPlan(null);
      check.reset();
      apply.reset();
      base.onEdit();
    },
    onCancel: () => {
      setD(current);
      setPlan(null);
      base.onCancel();
    },
    onSave: async () => {
      const p = await check.mutateAsync(body()).catch(() => null);
      if (p && !p.problems.length) setPlan(p);
    },
  };

  if (restarting) {
    return (
      <section className="space-y-2 max-w-2xl">
        <Working>Moved. Restarting the app</Working>
        <LeftOver notes={notesOut} />
      </section>
    );
  }

  return (
    <SettingsPanel
      title="Folder"
      state={state}
      readView={
        <>
          <Row label="Where" value={folders.path ? "A folder of your own" : "In the app"} />
          <StackedRow label="Folder" value={folders.path ?? dataDir} mono />
          <Row label="Digests" value={folders.path ? folders.digests : "digests"} mono indent />
          <Row label="Paper notes" value={folders.path ? folders.notes : "notes"} mono indent />
          {apply.data && !apply.data.restarting ? <Row label="Changed" value="restart the app to use it" /> : null}
          {notesOut.length ? (
            <div className="px-4 py-3">
              <LeftOver notes={notesOut} />
            </div>
          ) : null}
        </>
      }
    >
      <Field label="Where" changed={d.where !== current.where}>
        <Segmented
          value={d.where}
          onChange={(v) => set({ where: v })}
          options={[
            { value: "app", label: "In the app" },
            { value: "external", label: "A folder of your own" },
          ]}
          label="Where"
        />
      </Field>
      {external ? (
        <>
          <Field label="Folder" help="The full path." changed={d.path.trim() !== current.path}>
            <TextInput value={d.path} onChange={(v) => set({ path: v })} mono placeholder="D:\Notes" />
          </Field>
          <div className="ml-6 grid gap-4 sm:grid-cols-2">
            <Field label="Digests subfolder" changed={d.digests.trim() !== current.digests}>
              <TextInput value={d.digests} onChange={(v) => set({ digests: v })} mono />
            </Field>
            <Field label="Paper notes subfolder" changed={d.notes.trim() !== current.notes}>
              <TextInput value={d.notes} onChange={(v) => set({ notes: v })} mono />
            </Field>
          </div>
        </>
      ) : null}
      {changed > 0 ? (
        <SwitchRow
          on={d.move}
          onChange={(v) => set({ move: v })}
          label="Move the current notes and digests to the new folder"
          help="Switch off if the new folder already has them, for example because you copied them there yourself."
        />
      ) : null}
      {plan ? <Confirm plan={plan} busy={apply.isPending} error={apply.error ? (apply.error as Error).message : null} onApply={doApply} onBack={() => setPlan(null)} /> : null}
    </SettingsPanel>
  );
}

/** The old folders a move could not remove completely (the copies are complete): they need tidying by hand. */
function LeftOver({ notes }: { notes: string[] }) {
  if (!notes.length) return null;
  return (
    <div className="space-y-1">
      {notes.map((t) => (
        <p key={t} className="text-label text-danger break-words">
          {t}
        </p>
      ))}
    </div>
  );
}

function Confirm({ plan, busy, error, onApply, onBack }: { plan: NotesFolderPlan; busy: boolean; error: string | null; onApply: () => void; onBack: () => void }) {
  const parts = plan.parts.filter((p) => p.changes).sort((a, b) => Number(a.what === "notes") - Number(b.what === "notes")); // digests first, as in the read view
  return (
    <div className="rounded-md border border-rule bg-bg px-3.5 py-3 space-y-3">
      <ul className="space-y-2 text-body text-ink">
        {parts.map((p) => (
          <li key={p.what}>
            {p.what === "notes" ? "Paper notes" : "Digests"}: {plan.move ? `${plural(p.files, "file")} move to` : "from now on in"}{" "}
            <span className="font-mono text-mono-small break-all">{p.new}</span>
            {!plan.move && p.new_files ? ` (${plural(p.new_files, "file")} there)` : ""}
          </li>
        ))}
        {plan.lists_to_app ? <li>The feed list moves into the app folder.</li> : null}
      </ul>
      <p className="text-label text-muted-foreground">Jobs wait until the app has restarted.</p>
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="primary" busy={busy} onClick={onApply}>
          {plan.move ? "Move and restart" : "Switch and restart"}
        </Button>
        <Button variant="secondary" disabled={busy} onClick={onBack}>
          Cancel
        </Button>
        {error ? <span className="text-label text-danger">{error}</span> : null}
      </div>
    </div>
  );
}
