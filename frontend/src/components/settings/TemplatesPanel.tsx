import { useRef, useState } from "react";
import { Button } from "@/components/Button";
import { CollapsibleButton } from "@/components/Collapsible";
import { SectionHeader } from "@/components/layout/SectionHeader";
import { plural } from "@/lib/format";
import { useSettings } from "@/lib/settings";
import {
  exportSettings,
  type Interest,
  type PreviewPart,
  type TemplatePart,
  type TemplatePreview,
  type TemplateSource,
  useApplyTemplate,
  usePreviewTemplate,
  useTemplates,
  useUndoTemplate,
} from "@/lib/templates";

const NOT_SETTINGS = "This file is not a LiteratureScout settings file.";

/** The module a part is used by, when that module is off: the part starts deselected (I16). */
type Module = "screened" | "notes";
const PART_MODULE: Partial<Record<TemplatePart, Module>> = {
  screening_instructions: "screened",
  scoring_prompt: "screened",
  starting_tags: "screened",
  note_prompt: "notes",
};
const MODULE_NOTE: Record<Module, string> = {
  screened: "Used only when the digest is Screened",
  notes: "Used only with Paper notes",
};

/**
 * Import and export (the last panel of Settings → General, I11 to I20): interests,
 * screening criteria, prompts and starting tags from a file or the built-in example,
 * or saved to a file. Nothing applies by itself: Preview lists every part with what it
 * replaces, the user selects the parts and clicks Import. A part for a module that is off
 * starts deselected; imported anyway, it is kept and used once the module is on. Starting
 * tags start deselected while the digests have tags of their own. Undo puts
 * back what was there; the line about the import goes once every imported part is edited.
 * No text names the file type (the files are TOML).
 */
export function ImportExportPanel() {
  const list = useTemplates();
  const settings = useSettings();
  const preview = usePreviewTemplate();
  const apply = useApplyTemplate();
  const undo = useUndoTemplate();
  const [source, setSource] = useState<TemplateSource | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const picker = useRef<HTMLInputElement>(null);
  const origin = list.data?.origin;
  const sec = settings.data?.sections;
  const off = new Set<Module>();
  if (sec && sec.scout.mode !== "model") off.add("screened");
  if (sec && !sec.notes.enabled) off.add("notes");

  const open = (src: TemplateSource) => {
    setSource(src);
    apply.reset();
    preview.mutate(src);
  };
  const load = async (f: File | undefined) => {
    if (picker.current) picker.current.value = "";
    if (!f) return;
    if (!/\.toml$/i.test(f.name)) return setLoadError(NOT_SETTINGS);
    setLoadError(null);
    open({ text: await f.text(), file_name: f.name });
  };
  const close = () => {
    setSource(null);
    preview.reset();
  };

  return (
    <section className="space-y-3 max-w-2xl">
      <SectionHeader title="Import and export" description="Copy your interests, screening criteria, prompts and tags to another computer, share them, or start from an example." />
      {origin?.template ? (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-body">
          <span className="text-ink-2">
            Imported from {origin.template}: {origin.parts.join(", ")}.
          </span>
          {origin.can_undo ? (
            <Button variant="text" busy={undo.isPending} onClick={() => undo.mutate()}>
              Undo
            </Button>
          ) : null}
        </div>
      ) : null}
      {undo.error ? <p className="text-label text-danger">{(undo.error as Error).message}</p> : null}

      <h4 className="text-label font-medium text-ink-2">Import</h4>
      <ul className="rounded-lg border border-border bg-surface divide-y divide-rule">
        <li className="flex flex-wrap sm:flex-nowrap items-start justify-between gap-x-4 gap-y-2 px-4 py-3">
          <div className="min-w-0 flex-1 basis-64">
            <div className="text-body text-ink">From a file</div>
            <p className="text-label text-ink-2">A file exported from LiteratureScout, by you or a colleague.</p>
          </div>
          <Button variant="secondary" onClick={() => picker.current?.click()}>
            Choose file
          </Button>
          <input ref={picker} type="file" accept=".toml" className="hidden" onChange={(e) => void load(e.target.files?.[0])} aria-label="Choose a file to import" />
        </li>
        {(list.data?.templates ?? []).map((t) => (
          <li key={t.id} className="flex flex-wrap sm:flex-nowrap items-start justify-between gap-x-4 gap-y-2 px-4 py-3">
            <div className="min-w-0 flex-1 basis-64">
              <div className="text-body text-ink">Example: {t.name}</div>
              {t.description || t.credit ? (
                <p className="text-label text-ink-2">
                  {[t.description, t.credit].filter(Boolean).map(sentence).join(" ")}
                </p>
              ) : null}
            </div>
            <Button variant="secondary" onClick={() => open({ id: t.id })}>
              Preview
            </Button>
          </li>
        ))}
      </ul>
      {loadError ? <p className="text-label text-danger">{loadError}</p> : null}

      {source ? (
        preview.isError ? (
          <div className="rounded-md border border-rule bg-bg px-3.5 py-3 text-body">
            <p className="text-danger">{(preview.error as Error).message}</p>
            <Button variant="secondary" className="mt-2" onClick={close}>
              Close
            </Button>
          </div>
        ) : preview.data ? (
          <Preview
            key={preview.data.template.source}
            data={preview.data}
            title={"id" in source ? `Example: ${preview.data.template.name}` : preview.data.template.source}
            off={off}
            busy={apply.isPending}
            done={apply.isSuccess}
            error={apply.error as Error | null}
            onApply={(parts) => apply.mutate({ ...source, parts })}
            onClose={close}
          />
        ) : null
      ) : null}

      <ExportRow />
    </section>
  );
}

function isOff(p: TemplatePart, off: Set<Module>): boolean {
  const mod = PART_MODULE[p];
  return mod !== undefined && off.has(mod);
}

/** A description or credit line ends with a full stop. */
function sentence(s: string): string {
  const t = s.trim();
  return /[.!?]$/.test(t) ? t : `${t}.`;
}

function Preview({
  data,
  title,
  off,
  busy,
  done,
  error,
  onApply,
  onClose,
}: {
  data: TemplatePreview;
  title: string;
  off: Set<Module>;
  busy: boolean;
  done: boolean;
  error: Error | null;
  onApply: (parts: TemplatePart[]) => void;
  onClose: () => void;
}) {
  const usable = data.parts.filter((p) => !p.problem && !p.same).map((p) => p.part);
  const unused = new Set(data.parts.filter((p) => p.unused).map((p) => p.part));
  const [picked, setPicked] = useState<Set<TemplatePart>>(() => new Set(usable.filter((p) => !isOff(p, off) && !unused.has(p))));
  const toggle = (p: TemplatePart) =>
    setPicked((s) => {
      const n = new Set(s);
      if (n.has(p)) n.delete(p);
      else n.add(p);
      return n;
    });
  const n = picked.size;
  return (
    <div className="rounded-md border border-rule bg-bg px-3.5 py-3 space-y-3">
      <div className="text-body text-ink">{title}</div>
      <p className="text-label text-muted-foreground max-w-[72ch]">Select the parts to import. Each replaces what you have now. Undo puts it back.</p>
      <ul className="space-y-3">
        {data.parts.map((p) => {
          const mod = PART_MODULE[p.part];
          return (
            <PartRow
              key={p.part}
              part={p}
              moduleNote={mod && off.has(mod) ? MODULE_NOTE[mod] : null}
              checked={picked.has(p.part)}
              onToggle={() => toggle(p.part)}
              disabled={busy || done || Boolean(p.problem) || p.same}
            />
          );
        })}
      </ul>
      <div className="flex flex-wrap items-center gap-2">
        {done ? (
          <span className="text-label text-success font-medium">Imported</span>
        ) : (
          <Button variant="primary" busy={busy} disabled={n === 0} onClick={() => onApply([...picked])}>
            {`Import ${plural(n, "part")}`}
          </Button>
        )}
        <Button variant="secondary" disabled={busy} onClick={onClose}>
          {done ? "Close" : "Cancel"}
        </Button>
        {error ? <span className="text-label text-danger">{error.message}</span> : null}
      </div>
    </div>
  );
}

function PartRow({ part, moduleNote, checked, onToggle, disabled }: { part: PreviewPart; moduleNote: string | null; checked: boolean; onToggle: () => void; disabled: boolean }) {
  const [open, setOpen] = useState(false);
  const id = `import-part-${part.part}`;
  const empty = Array.isArray(part.current) ? part.current.length === 0 : !String(part.current).trim();
  const status = part.problem ? (
    <span className="text-danger">{part.problem}</span>
  ) : part.same ? (
    "Same as yours"
  ) : part.unused ? (
    "Not used: your digests already have their own tags"
  ) : empty ? (
    part.part === "interests" || part.part === "starting_tags" ? (
      "You have none yet"
    ) : (
      "Replaces the default"
    )
  ) : (
    "Replaces yours"
  );
  return (
    <li className="space-y-1">
      <label htmlFor={id} className="flex flex-wrap items-baseline gap-x-2 text-body text-ink">
        <input id={id} type="checkbox" checked={checked && !disabled} disabled={disabled} onChange={onToggle} className="size-4 accent-[var(--accent)] self-center" />
        {part.label}
        <span className="text-label text-muted-foreground">{status}</span>
        {moduleNote && !part.problem && !part.same && !part.unused ? <span className="text-label text-muted-foreground">{moduleNote}</span> : null}
      </label>
      <div className="pl-6 text-label text-ink-2 max-w-[72ch]">
        {part.part === "interests" ? (
          (part.value as Interest[]).map((t) => t.name).join("; ")
        ) : part.part === "starting_tags" ? (
          (part.value as string[]).join(", ")
        ) : (
          <>
            <CollapsibleButton open={open} onToggle={() => setOpen((o) => !o)}>
              {`Show the text (${plural(String(part.value).split("\n").length, "line")})`}
            </CollapsibleButton>
            {open ? <pre className="mt-1 max-h-72 overflow-auto whitespace-pre-wrap rounded-md border border-rule bg-surface p-2 font-mono text-mono-small text-ink-2">{String(part.value)}</pre> : null}
          </>
        )}
      </div>
    </li>
  );
}

function ExportRow() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      await exportSettings();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <h4 className="text-label font-medium text-ink-2 pt-2">Export</h4>
      <div className="rounded-lg border border-border bg-surface px-4 py-3 flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
        <div className="min-w-0 max-w-[60ch] space-y-1">
          <p className="text-label text-ink-2">Saves your interests, screening criteria, prompts and tags as a file. Parts left at Default are not included.</p>
          {error ? <p className="text-label text-danger">{error}</p> : null}
        </div>
        <Button variant="secondary" busy={busy} onClick={() => void run()}>
          Export
        </Button>
      </div>
    </>
  );
}
