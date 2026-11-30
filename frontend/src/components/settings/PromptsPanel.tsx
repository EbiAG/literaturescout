import { useRef, useState } from "react";
import { Button } from "@/components/Button";
import { Working } from "@/components/Working";
import { CollapsibleButton } from "@/components/Collapsible";
import { Field, Select, TextArea } from "@/components/Form";
import { SettingsPanel, ValueRow, type useEditor } from "@/components/settings/SettingsPanel";
import { type PromptInfo, usePromptPreview, usePrompts, useSettings } from "@/lib/settings";
import { plural } from "@/lib/format";
import { useSectionDraft } from "@/lib/settingsForm";

/**
 * Settings → Language model → Prompts: the instruction
 * text of the three prompts (screening, note, tag merge), editable; the system line
 * and the answer format stay fixed. Stored as scout.prompt / notes.prompt
 * (own text) or scout.prompt_file / notes.prompt_file (a file named in the
 * config); empty means the shipped default. Long texts are collapsible.
 * "Load from file" reads a .txt/.md file in the browser into the editor,
 * "Save as file" downloads the current text; no path ever reaches the
 * server, so both work the same on every system and from any device.
 */
type Kind = "scoring" | "notes" | "tags";
type Choice = "default" | "own" | "file";
const LABEL: Record<Kind, string> = { scoring: "Screening prompt", notes: "Note prompt", tags: "Tag merge prompt" };
const FILE_NAME: Record<Kind, string> = { scoring: "screening-prompt.md", notes: "note-prompt.md", tags: "tag-merge-prompt.md" };
const IN_USE: Record<Kind, string> = { scoring: "Screening prompt in use", notes: "Note prompt in use", tags: "Tag merge prompt in use" };

/** Download `text` as a markdown file through the browser. */
export function saveAsFile(name: string, text: string) {
  const url = URL.createObjectURL(new Blob([text], { type: "text/markdown;charset=utf-8" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function describe(info: PromptInfo, prompt: string, file: string): string {
  if (prompt.trim()) return info.changed_lines ? `Custom (${plural(info.changed_lines, "line")} changed)` : "Custom";
  if (file) return `From the file ${file}`;
  return "Default";
}

export function PromptsPanel({ editor, disabled, disabledHint }: { editor: ReturnType<typeof useEditor>; disabled?: boolean; disabledHint?: React.ReactNode }) {
  const settings = useSettings();
  const prompts = usePrompts();
  const scout = useSectionDraft("scout", settings.data?.sections.scout);
  const notes = useSectionDraft("notes", settings.data?.sections.notes);
  const tags = useSectionDraft("tags", settings.data?.sections.tags);
  if (!scout.draft || !notes.draft || !tags.draft || !prompts.data) return null;
  const state = editor.panel("prompts", [scout, notes, tags]);
  const sd = scout.draft;
  const nd = notes.draft;
  const td = tags.draft;
  const files = { scoring: settings.data?.sections.scout.prompt_file ?? "", notes: settings.data?.sections.notes.prompt_file ?? "", tags: settings.data?.sections.tags.merge_prompt_file ?? "" };

  return (
    <div className="space-y-3">
      <SettingsPanel
        title="Prompts"
        help="Instructions for screening, notes and tag merges. The screening prompt includes your screening criteria from Interests. You can change everything except the first line and the answer format."
        state={state}
        disabled={disabled}
        disabledHint={disabledHint}
        readView={
          <>
            <ValueRow label={LABEL.scoring} value={describe(prompts.data.scoring, sd.prompt, sd.prompt_file)} />
            <ValueRow label={LABEL.notes} value={describe(prompts.data.notes, nd.prompt, nd.prompt_file)} />
            <ValueRow label={LABEL.tags} value={describe(prompts.data.tags, td.merge_prompt, td.merge_prompt_file)} />
          </>
        }
      >
        <PromptEditor kind="scoring" info={prompts.data.scoring} prompt={sd.prompt} file={sd.prompt_file} configFile={files.scoring} changed={scout.isDirty("prompt") || scout.isDirty("prompt_file")} onChange={(p) => scout.patch(p)} />
        <PromptEditor kind="notes" info={prompts.data.notes} prompt={nd.prompt} file={nd.prompt_file} configFile={files.notes} changed={notes.isDirty("prompt") || notes.isDirty("prompt_file")} onChange={(p) => notes.patch(p)} />
        <PromptEditor
          kind="tags"
          info={prompts.data.tags}
          prompt={td.merge_prompt}
          file={td.merge_prompt_file}
          configFile={files.tags}
          changed={tags.isDirty("merge_prompt") || tags.isDirty("merge_prompt_file")}
          onChange={(p) => tags.patch({ ...(p.prompt !== undefined ? { merge_prompt: p.prompt } : {}), ...(p.prompt_file !== undefined ? { merge_prompt_file: p.prompt_file } : {}) })}
        />
      </SettingsPanel>
      {disabled ? null : (
        <div className="max-w-2xl space-y-2">
          <InUse kind="scoring" text={state.editing && sd.prompt.trim() ? sd.prompt : undefined} />
          <InUse kind="notes" text={state.editing && nd.prompt.trim() ? nd.prompt : undefined} />
          <InUse kind="tags" text={state.editing && td.merge_prompt.trim() ? td.merge_prompt : undefined} />
          <Fixed info={prompts.data} />
        </div>
      )}
    </div>
  );
}

function PromptEditor({
  kind,
  info,
  prompt,
  file,
  configFile,
  changed,
  onChange,
}: {
  kind: Kind;
  info: PromptInfo;
  prompt: string;
  file: string;
  configFile: string;
  changed: boolean;
  onChange: (patch: { prompt?: string; prompt_file?: string }) => void;
}) {
  const [open, setOpen] = useState(true);
  const picker = useRef<HTMLInputElement>(null);
  const choice: Choice = prompt.trim() ? "own" : file ? "file" : "default";
  const current = choice === "own" ? prompt : info.text;
  const load = async (f: File | undefined) => {
    if (picker.current) picker.current.value = "";
    if (!f) return;
    const text = await f.text();
    if (text.trim()) {
      onChange({ prompt: text });
      setOpen(true);
    }
  };
  const choices: { value: Choice; label: string }[] = [
    { value: "default", label: "Default" },
    { value: "own", label: "Custom" },
    ...(configFile ? [{ value: "file" as const, label: `From the file ${configFile}` }] : []),
  ];
  const choose = (c: Choice) => {
    if (c === "default") onChange({ prompt: "", prompt_file: "" });
    else if (c === "file") onChange({ prompt: "", prompt_file: configFile });
    else onChange({ prompt: prompt.trim() || info.text, prompt_file: file });
  };
  return (
    <div className="space-y-3">
      <Field label={LABEL[kind]} changed={changed}>
        <Select value={choice} onChange={choose} options={choices} className="max-w-sm" />
      </Field>
      <div className="space-y-2">
        <div className="flex flex-wrap items-center gap-x-4">
          {choice === "own" ? (
            <>
              <CollapsibleButton open={open} onToggle={() => setOpen((o) => !o)}>
                Show text
              </CollapsibleButton>
              <Button variant="text" onClick={() => onChange({ prompt: info.default })} disabled={prompt === info.default}>
                Reset to default
              </Button>
            </>
          ) : null}
          <Button variant="text" onClick={() => picker.current?.click()}>
            Load from file
          </Button>
          <Button variant="text" onClick={() => saveAsFile(FILE_NAME[kind], current)}>
            Save as file
          </Button>
          <input ref={picker} type="file" accept=".txt,.md,.markdown,text/plain,text/markdown" className="hidden" onChange={(e) => void load(e.target.files?.[0])} aria-label={`Load ${LABEL[kind]} from a file`} />
        </div>
        {choice === "own" && open ? (
          <Field
            label=""
            help={`Keep the placeholders ${info.placeholders.map((p) => `{${p}}`).join(", ")}: the app fills them in.${kind === "scoring" ? " In the screening prompt, {criteria} is where your screening criteria go." : ""} Write {{ or }} to include braces.`}
          >
            <TextArea value={prompt} onChange={(v) => onChange({ prompt: v })} rows={18} className="font-mono text-mono-small" aria-label={`${LABEL[kind]} text`} />
          </Field>
        ) : null}
      </div>
    </div>
  );
}

/** The prompt as the language model will receive it, built on request from the latest day's papers or a sample paper. */
function InUse({ kind, text }: { kind: Kind; text?: string }) {
  const [open, setOpen] = useState(false);
  const preview = usePromptPreview();
  const toggle = () => {
    const next = !open;
    setOpen(next);
    if (next) preview.mutate({ kind, text });
  };
  return (
    <div>
      <CollapsibleButton open={open} onToggle={toggle}>
        {IN_USE[kind]}
      </CollapsibleButton>
      {open ? (
        preview.isPending ? (
          <Working className="mt-2 text-label">Building</Working>
        ) : preview.isError ? (
          <p className="mt-2 text-label text-danger">{(preview.error as Error).message}</p>
        ) : preview.data ? (
          <div className="mt-2 space-y-2">
            <Button variant="text" onClick={() => preview.mutate({ kind, text })}>
              Rebuild
            </Button>
            <pre className="rounded-md bg-bg px-3.5 py-3 font-mono text-mono-small text-ink-2 whitespace-pre-wrap max-h-[32rem] overflow-y-auto">{preview.data.system + "\n\n" + preview.data.text}</pre>
          </div>
        ) : null
      ) : null}
    </div>
  );
}

function Fixed({ info }: { info: { scoring: PromptInfo; notes: PromptInfo; tags: PromptInfo } }) {
  const [open, setOpen] = useState(false);
  return (
    <div>
      <CollapsibleButton open={open} onToggle={() => setOpen((o) => !o)}>
        What stays fixed
      </CollapsibleButton>
      {open ? (
        <div className="mt-2 grid gap-3">
          <p className="text-label text-muted-foreground">The first line and the answer format of each prompt. You can't change these, because the app needs the answer in this format.</p>
          <pre className="rounded-md bg-bg px-3.5 py-3 font-mono text-mono-small text-muted-foreground whitespace-pre-wrap max-h-[24rem] overflow-y-auto">{"Screening prompt\n\n" + info.scoring.fixed}</pre>
          <pre className="rounded-md bg-bg px-3.5 py-3 font-mono text-mono-small text-muted-foreground whitespace-pre-wrap max-h-[24rem] overflow-y-auto">{"Note prompt\n\n" + info.notes.fixed}</pre>
          <pre className="rounded-md bg-bg px-3.5 py-3 font-mono text-mono-small text-muted-foreground whitespace-pre-wrap max-h-[24rem] overflow-y-auto">{"Tag merge prompt\n\n" + info.tags.fixed}</pre>
        </div>
      ) : null}
    </div>
  );
}
