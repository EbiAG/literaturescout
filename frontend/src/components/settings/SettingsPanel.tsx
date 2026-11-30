import { type ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { Button } from "@/components/Button";
import { Working } from "@/components/Working";
import { SectionHeader } from "@/components/layout/SectionHeader";
import { Panel, Row, Segmented, Switch } from "@/components/Form";
import { plural } from "@/lib/format";
import { type SectionName, type Sections, useUpdateSection } from "@/lib/settings";
import type { DraftForm } from "@/lib/settingsForm";
import { cn } from "@/lib/utils";

/**
 * Settings panels:
 * a read view of what is stored, edited on purpose. Each panel has two
 * states. The read view lists label and value as text. Edit opens the
 * form; Save writes the changed keys and returns to the read view; Cancel
 * reverts. One panel of a page edits at a time. Actions (Test, Run now,
 * Refresh) are buttons in both states. The heading is a SectionHeader
 * (title, help as its description, Edit at the right).
 *
 * Feature switches (a job, a module, a permission) stand above the panels
 * as `LiveSwitch`: they save the moment they are flipped, and the panels
 * they govern are `disabled` while the feature is off.
 */

// ---- one editing panel per page -------------------------------------------------
export type PanelState = {
  editing: boolean;
  locked: boolean; // another panel of the page is being edited
  onEdit: () => void;
  onCancel: () => void;
  onSave: () => Promise<void>;
  saving: boolean;
  dirty: boolean;
  changed: number;
  error: string | null;
  saved: boolean; // the last Save of this panel went through
};

export function useEditor() {
  const [editing, setEditing] = useState<string | null>(null);
  const [savedId, setSavedId] = useState<string | null>(null);
  const formsRef = useRef<DraftForm[]>([]);

  // a closed tab or a reload with an open form: the browser asks first
  useEffect(() => {
    const guard = (e: BeforeUnloadEvent) => {
      if (formsRef.current.some((f) => f.dirty)) e.preventDefault();
    };
    window.addEventListener("beforeunload", guard);
    return () => window.removeEventListener("beforeunload", guard);
  }, []);

  const panel = useCallback(
    (id: string, form: DraftForm | DraftForm[]): PanelState => {
      const forms = Array.isArray(form) ? form : [form];
      const mine = editing === id;
      if (mine) formsRef.current = forms;
      return {
        editing: mine,
        locked: editing !== null && !mine,
        onEdit: () => {
          setSavedId(null);
          setEditing(id);
        },
        onCancel: () => {
          forms.forEach((f) => f.discard());
          setEditing(null);
        },
        onSave: async () => {
          const results = await Promise.all(forms.map((f) => (f.dirty ? f.save() : Promise.resolve(true))));
          if (results.every(Boolean)) {
            setEditing(null);
            setSavedId(id);
          }
        },
        saving: forms.some((f) => f.saving),
        dirty: forms.some((f) => f.dirty),
        changed: forms.reduce((n, f) => n + f.changed, 0),
        error: forms.map((f) => f.error).find(Boolean) ?? null,
        saved: savedId === id && !mine,
      };
    },
    [editing, savedId],
  );

  return { editing, panel, close: () => setEditing(null) };
}

// ---- the panel ---------------------------------------------------------------------
export function SettingsPanel({
  title,
  help,
  state,
  readView,
  children,
  actions,
  formActions,
  openWhen,
  disabled,
  disabledHint,
  canEdit = true,
  editHint,
  className,
}: {
  title: string;
  help?: ReactNode;
  state: PanelState;
  readView: ReactNode; // the rows shown when not editing
  children: ReactNode; // the form
  actions?: ReactNode; // buttons shown in both states
  formActions?: ReactNode; // buttons that act on the form (Test): beside Save and Cancel, while editing only
  openWhen?: boolean; // nothing set yet: start in the form
  disabled?: boolean; // the feature this panel belongs to is off: greyed, no Edit
  disabledHint?: ReactNode; // what to switch on, shown instead of Edit
  canEdit?: boolean;
  editHint?: ReactNode; // why Edit is missing
  className?: string;
}) {
  const editable = canEdit && !disabled;
  const auto = useRef(false);
  useEffect(() => {
    if (openWhen && !auto.current && !state.editing && !state.locked && editable) {
      auto.current = true;
      state.onEdit();
    }
  }, [openWhen, state, editable]);
  const editing = state.editing && editable;

  return (
    <section className={cn("space-y-2 max-w-2xl", disabled && "opacity-60", className)} aria-disabled={disabled || undefined}>
      <SectionHeader
        title={title}
        description={help}
        actions={
          !editing ? (
            editable ? (
              <>
                <span className="text-label text-success" aria-live="polite">
                  {state.saved ? "Saved" : ""}
                </span>
                <Button variant="secondary" onClick={state.onEdit} disabled={state.locked} title={state.locked ? "Save or cancel the open panel first" : undefined}>
                  Edit
                </Button>
              </>
            ) : disabled && disabledHint ? (
              <span className="text-label text-ink-2 max-w-[40ch] text-right">{disabledHint}</span>
            ) : editHint ? (
              <span className="text-label text-muted-foreground">{editHint}</span>
            ) : null
          ) : null
        }
      />
      {editing ? (
        <div className="rounded-lg border border-link/50 bg-surface p-4 space-y-4">
          {children}
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 pt-3 border-t border-rule" aria-live="polite">
            <Button variant="primary" onClick={() => void state.onSave()} disabled={!state.dirty} busy={state.saving}>
              Save
            </Button>
            <Button variant="secondary" onClick={state.onCancel} disabled={state.saving}>
              Cancel
            </Button>
            <span className="text-label text-muted-foreground">{state.dirty ? `${plural(state.changed, "change")} to save` : "No changes yet"}</span>
            {state.error ? <span className="text-label text-danger">Not saved: {state.error}</span> : null}
            {formActions ? <span className="ml-auto inline-flex flex-wrap items-center gap-x-3 gap-y-1">{formActions}</span> : null}
          </div>
        </div>
      ) : (
        <Panel>{readView}</Panel>
      )}
      {actions && !disabled ? <div className="flex flex-wrap items-center gap-x-3 gap-y-2 pt-1">{actions}</div> : null}
    </section>
  );
}

// ---- feature switches: saved the moment they are flipped --------------------------------
export function useLiveSetting<K extends SectionName>(section: K) {
  const update = useUpdateSection(section);
  const [state, setState] = useState<"idle" | "saving" | "saved" | "error">("idle");
  const set = useCallback(
    async (patch: Partial<Sections[K]>) => {
      setState("saving");
      try {
        await update.mutateAsync(patch);
        setState("saved");
      } catch {
        setState("error");
      }
    },
    [update],
  );
  return { set, state, error: update.isError ? (update.error as Error).message : null };
}

export type LiveState = ReturnType<typeof useLiveSetting>;

export function LiveSwitch({
  on,
  onChange,
  label,
  help,
  hint,
  live,
  disabled,
  indent,
  className,
}: {
  on: boolean;
  onChange: (on: boolean) => void;
  label: string;
  help?: ReactNode;
  hint?: ReactNode; // what the feature needs, shown under the help
  live?: Pick<LiveState, "state" | "error">;
  disabled?: boolean;
  indent?: boolean; // a sub-switch under its parent
  className?: string;
}) {
  const st = live?.state ?? "idle";
  return (
    <div className={cn("max-w-2xl", indent && "ml-3 pl-4 border-l-2 border-rule", className)}>
      <div className="flex items-center justify-between gap-4">
        <div className="text-body text-ink">{label}</div>
        <div className="flex items-center gap-2 shrink-0">
          <LiveStatus st={st} />
          <Switch on={on} onChange={onChange} label={label} disabled={disabled || st === "saving"} />
        </div>
      </div>
      {help ? <div className="text-label text-muted-foreground">{help}</div> : null}
      {hint ? <div className="text-label text-ink-2">{hint}</div> : null}
      {st === "error" && live?.error ? <div className="text-label text-danger">Not saved: {live.error}</div> : null}
    </div>
  );
}

/** A choice of a few options, saved the moment it changes (like LiveSwitch). */
export function LiveSegmented<T extends string>({
  value,
  onChange,
  options,
  label,
  help,
  hint,
  live,
  disabled,
  indent,
  className,
}: {
  value: T;
  onChange: (v: T) => void;
  options: { value: T; label: string }[];
  label: string;
  help?: ReactNode;
  hint?: ReactNode;
  live?: Pick<LiveState, "state" | "error">;
  disabled?: boolean;
  indent?: boolean; // a sub-option under a switch
  className?: string;
}) {
  const st = live?.state ?? "idle";
  // label above the control, as for every Field (Theme on General): DESIGN.md Layout, rule 4
  return (
    <div className={cn("max-w-2xl", indent && "ml-3 pl-4 border-l-2 border-rule", className)}>
      <div className="text-body text-ink mb-1">{label}</div>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <Segmented value={value} onChange={(v) => v !== value && onChange(v)} options={options} label={label} disabled={disabled || st === "saving"} />
        <LiveStatus st={st} className="text-left" />
      </div>
      {help ? <div className="text-label text-muted-foreground">{help}</div> : null}
      {hint ? <div className="text-label text-ink-2">{hint}</div> : null}
      {st === "error" && live?.error ? <div className="text-label text-danger">Not saved: {live.error}</div> : null}
    </div>
  );
}

function LiveStatus({ st, className }: { st: LiveState["state"]; className?: string }) {
  return (
    <span className={cn("text-label min-w-12 text-right", st === "saved" ? "text-success" : "text-muted-foreground", className)} aria-live="polite">
      {st === "saving" ? <Working inline>Saving</Working> : st === "saved" ? "Saved" : st === "error" ? "Not saved" : ""}
    </span>
  );
}

// ---- removing a stored secret: danger-text, then an inline confirm ----------------------------
export function ConfirmRemove({ label, busy, onRemove }: { label: string; busy: boolean; onRemove: () => void }) {
  const [confirming, setConfirming] = useState(false);
  if (!confirming) {
    return (
      <Button variant="danger-text" className="h-control" disabled={busy} onClick={() => setConfirming(true)}>
        {label}
      </Button>
    );
  }
  return (
    <span className="inline-flex flex-wrap items-center gap-2">
      <Button variant="danger" busy={busy} onClick={onRemove}>
        Remove
      </Button>
      <Button variant="secondary" disabled={busy} onClick={() => setConfirming(false)}>
        Cancel
      </Button>
    </span>
  );
}

// ---- values ---------------------------------------------------------------------------------
export const NOT_SET = <span className="text-muted-foreground">Not set</span>;

/** A stored value as text: switches read On / Off, lists are joined, empty is "Not set". */
export function fmtValue(v: unknown, opts: { on?: string; off?: string; empty?: ReactNode; unit?: string } = {}): ReactNode {
  if (typeof v === "boolean") return v ? (opts.on ?? "On") : (opts.off ?? "Off");
  if (Array.isArray(v)) return v.length ? v.join(", ") : (opts.empty ?? NOT_SET);
  if (v === null || v === undefined || v === "") return opts.empty ?? NOT_SET;
  return opts.unit ? `${String(v)} ${opts.unit}` : String(v);
}

function isEmpty(v: unknown) {
  return v === null || v === undefined || v === "" || (Array.isArray(v) && v.length === 0);
}

/**
 * A stored value in a read view (DESIGN.md Layout, rule 6). `mono` is for codes, paths and
 * tags: the empty text ("the model above") stays sans. `stacked` for a value that can wrap
 * (a path, a list, an error): it goes on its own line under the label.
 */
export function ValueRow({
  label,
  value,
  mono,
  stacked,
  on,
  off,
  empty,
  unit,
}: {
  label: string;
  value: unknown;
  mono?: boolean;
  stacked?: boolean;
  on?: string;
  off?: string;
  empty?: ReactNode;
  unit?: string;
}) {
  const text = fmtValue(value, { on, off, empty, unit });
  const m = mono && !isEmpty(value);
  return stacked && !isEmpty(value) ? <StackedRow label={label} value={text} mono={m} /> : <Row label={label} value={text} mono={m} />;
}

/** A read-view line whose value can wrap: the label, then the value on its own line, left-aligned (rule 6). */
export function StackedRow({ label, value, mono, danger, tag }: { label: ReactNode; value: ReactNode; mono?: boolean; danger?: boolean; tag?: ReactNode }) {
  return (
    <div className="px-4 py-3 space-y-0.5">
      <div className="flex items-baseline justify-between gap-4">
        <span className="text-ink min-w-0">{label}</span>
        {tag ? <span className="shrink-0">{tag}</span> : null}
      </div>
      <div className={cn("break-words min-w-0", mono && "font-mono text-mono-small", danger ? "text-danger" : "text-ink-2")}>{value}</div>
    </div>
  );
}
