import { type ReactNode, useEffect, useRef, useState } from "react";
import { cn } from "@/lib/utils";

/**
 * Form parts for the Settings pages (DESIGN.md "Settings": label-above
 * inputs, `button-primary` for Save, `button-text` for secondary actions,
 * segmented controls). Inputs, selects, the segmented box and buttons share one
 * height, `h-control` (34 px, index.css); `control` outline, `surface` fill.
 * `inputClass` is every text, number and search input; `selectClass` every native
 * <select> (append a width such as `max-w-[16rem]` with cn()).
 */

export const inputClass = "h-control w-full rounded-md border border-control bg-surface px-2.5 text-body text-ink disabled:opacity-50";
export const selectClass = `${inputClass} pr-8`;

export function Field({ label, help, children, className, htmlFor, changed }: { label: string; help?: ReactNode; children: ReactNode; className?: string; htmlFor?: string; changed?: boolean }) {
  return (
    <div className={cn("block min-w-0", className)}>
      <label htmlFor={htmlFor} className="block text-label text-muted-foreground mb-1">
        {label}
        {changed ? <span className="ml-1.5 text-link" title="Changed, not saved yet">●</span> : null}
      </label>
      {children}
      {help ? <div className="mt-1 text-label text-muted-foreground max-w-[64ch]">{help}</div> : null}
    </div>
  );
}

export function TextInput({
  value,
  onChange,
  mono,
  className,
  ...rest
}: Omit<React.InputHTMLAttributes<HTMLInputElement>, "value" | "onChange"> & { value: string; onChange: (v: string) => void; mono?: boolean }) {
  return <input {...rest} value={value} onChange={(e) => onChange(e.target.value)} className={cn(inputClass, mono && "font-mono text-mono-small", className)} />;
}

/** Comma-separated values. The parsed list goes out on every change, so a
 *  comma that was just typed is not parsed away: the text stays as typed until
 *  the field loses focus, and follows the list when that changes from outside
 *  (Reset, another tab). */
export function ListInput({
  value,
  onChange,
  parse = parseList,
  ...rest
}: Omit<React.InputHTMLAttributes<HTMLInputElement>, "value" | "onChange"> & {
  value: string[];
  onChange: (v: string[]) => void;
  mono?: boolean;
  /** How the text splits into values; default: commas. */
  parse?: (s: string) => string[];
}) {
  const joined = value.join(", ");
  const [text, setText] = useState(joined);
  useEffect(() => {
    setText((t) => (parse(t).join(", ") === joined ? t : joined));
  }, [joined, parse]);
  return (
    <TextInput
      {...rest}
      value={text}
      onChange={(v) => {
        setText(v);
        onChange(parse(v));
      }}
      onBlur={() => setText(parse(text).join(", "))}
    />
  );
}

/** One value per line, kept as typed while focused (like ListInput), so Enter
 *  can start a new line. */
export function LinesInput({
  value,
  onChange,
  ...rest
}: Omit<React.TextareaHTMLAttributes<HTMLTextAreaElement>, "value" | "onChange"> & { value: string[]; onChange: (v: string[]) => void }) {
  const joined = value.join("\n");
  const [text, setText] = useState(joined);
  useEffect(() => {
    setText((t) => (parseLines(t).join("\n") === joined ? t : joined));
  }, [joined]);
  return (
    <TextArea
      {...rest}
      value={text}
      onChange={(v) => {
        setText(v);
        onChange(parseLines(v));
      }}
      onBlur={() => setText(parseLines(text).join("\n"))}
    />
  );
}

function parseLines(s: string): string[] {
  return s
    .split("\n")
    .map((x) => x.trim())
    .filter(Boolean);
}

export function parseList(s: string): string[] {
  return s
    .split(",")
    .map((x) => x.trim())
    .filter(Boolean);
}

export function NumberInput({
  value,
  onChange,
  className,
  ...rest
}: Omit<React.InputHTMLAttributes<HTMLInputElement>, "value" | "onChange"> & { value: number; onChange: (v: number) => void }) {
  return (
    <input
      type="number"
      {...rest}
      value={Number.isFinite(value) ? value : ""}
      onChange={(e) => onChange(e.target.value === "" ? 0 : Number(e.target.value))}
      className={cn(inputClass, "tabular max-w-[10rem]", className)}
    />
  );
}

export function TextArea({
  value,
  onChange,
  className,
  rows = 3,
  ...rest
}: Omit<React.TextareaHTMLAttributes<HTMLTextAreaElement>, "value" | "onChange"> & { value: string; onChange: (v: string) => void }) {
  return (
    <textarea
      {...rest}
      rows={rows}
      value={value}
      onChange={(e) => onChange(e.target.value)}
      className={cn("w-full rounded-md border border-control bg-surface px-2.5 py-2 text-body text-ink leading-normal disabled:opacity-50", className)}
    />
  );
}

export function Select<T extends string>({
  value,
  onChange,
  options,
  className,
  ...rest
}: Omit<React.SelectHTMLAttributes<HTMLSelectElement>, "value" | "onChange"> & { value: T; onChange: (v: T) => void; options: { value: T; label: string; disabled?: boolean }[] }) {
  return (
    <select {...rest} value={value} onChange={(e) => onChange(e.target.value as T)} className={cn(selectClass, className)}>
      {options.map((o) => (
        <option key={o.value} value={o.value} disabled={o.disabled}>
          {o.label}
        </option>
      ))}
    </select>
  );
}

/** DESIGN.md "segmented": radio group of equal buttons, selected = primary. The one
 *  control for a choice among a few options (settings, "Show" filters, the theme).
 *  `label` per option may be text, a count ("All 15") or an icon; an icon-only option
 *  needs `title` (tooltip and accessible name). The outer box is `h-control` and the options
 *  fill it; `size="sm"` keeps its own, smaller height for tight spots (the header). */
export function Segmented<T extends string>({
  value,
  onChange,
  options,
  label,
  disabled,
  size = "md",
  className,
}: {
  value: T;
  onChange: (v: T) => void;
  options: { value: T; label: ReactNode; title?: string }[];
  label: string;
  disabled?: boolean;
  size?: "md" | "sm";
  className?: string;
}) {
  // a box too wide for a phone scrolls sideways: keep the chosen option in sight
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = box.current;
    const on = el?.querySelector<HTMLElement>('[aria-checked="true"]');
    if (el && on && el.scrollWidth > el.clientWidth) el.scrollLeft = on.offsetLeft - (el.clientWidth - on.offsetWidth) / 2;
  }, [value, options.map((o) => (typeof o.label === "string" ? o.label : o.value)).join("|")]); // also when a count widens a label
  return (
    <div ref={box} role="radiogroup" aria-label={label} className={cn("inline-flex items-stretch rounded-md border border-control bg-surface p-0.5 max-w-full overflow-x-auto [scrollbar-width:none]", size === "md" && "h-control", className)}>
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          role="radio"
          aria-checked={value === o.value}
          aria-label={o.title}
          title={o.title}
          disabled={disabled}
          onClick={() => onChange(o.value)}
          className={cn(
            "inline-flex shrink-0 items-center gap-1 rounded-[3px] text-button font-medium whitespace-nowrap tabular disabled:opacity-50",
            size === "sm" ? "h-7 px-2" : "px-3",
            value === o.value ? "bg-primary text-primary-foreground" : "text-ink hover:bg-neutral-soft",
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

/** DESIGN.md "switch": 36 × 20, accent when on. */
export function Switch({ on, disabled, onChange, label }: { on: boolean; disabled?: boolean; onChange: (on: boolean) => void; label: string }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={on}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!on)}
      className={cn(
        "relative inline-flex h-5 w-9 shrink-0 items-center rounded-full border transition-colors motion-reduce:transition-none disabled:opacity-50",
        on ? "bg-link border-link" : "bg-control border-control",
      )}
    >
      <span className={cn("inline-block size-4 rounded-full bg-surface shadow-sm transition-transform motion-reduce:transition-none", on ? "translate-x-[18px]" : "translate-x-0.5")} />
    </button>
  );
}

export function SwitchRow({
  on,
  onChange,
  label,
  help,
  disabled,
  changed,
}: {
  on: boolean;
  onChange: (on: boolean) => void;
  label: string;
  help?: ReactNode;
  disabled?: boolean;
  changed?: boolean;
}) {
  return (
    <div className="flex items-start justify-between gap-4">
      <div>
        <div className="text-body text-ink">
          {label}
          {changed ? <span className="ml-1.5 text-link" title="Changed, not saved yet">●</span> : null}
        </div>
        {help ? <div className="text-label text-muted-foreground max-w-[60ch]">{help}</div> : null}
      </div>
      <Switch on={on} onChange={onChange} label={label} disabled={disabled} />
    </div>
  );
}

/** A stored number where 0 means off, shown as a switch with the number below it
 *  while on. Off stores 0; on restores the last number used (kept in this browser
 *  under `remember`), else `fallback`. */
export function SwitchNumber({
  value,
  onChange,
  label,
  help,
  numberLabel,
  numberHidden,
  remember,
  fallback,
  min = 1,
  max,
  step = 1,
  changed,
}: {
  value: number;
  onChange: (v: number) => void;
  label: string;
  help?: ReactNode;
  numberLabel: string;
  numberHidden?: boolean; // the number field has no visible label; numberLabel is its screen-reader name
  remember: string;
  fallback: number;
  min?: number;
  max?: number;
  step?: number;
  changed?: boolean;
}) {
  // the switch holds its own state so that clearing the field to type a new number does not switch it off
  const [on, setOn] = useState(value > 0);
  useEffect(() => {
    if (value > 0) setOn(true);
  }, [value]);
  const key = `settings.last.${remember}`;
  const last = () => {
    const v = Number(typeof localStorage !== "undefined" ? localStorage.getItem(key) : null);
    return Number.isFinite(v) && v >= min ? v : fallback;
  };
  const keep = (v: number) => {
    try {
      if (v >= min) localStorage.setItem(key, String(v));
    } catch {
      /* storage blocked: the fallback is used next time */
    }
  };
  return (
    <div className="space-y-3">
      <SwitchRow
        on={on}
        onChange={(v) => {
          setOn(v);
          if (v) {
            onChange(value > 0 ? value : last());
          } else {
            keep(value);
            onChange(0);
          }
        }}
        label={label}
        help={help}
        changed={changed}
      />
      {on ? (
        <div className="ml-3 pl-4 border-l-2 border-rule">
          {numberHidden ? (
            <NumberInput
              value={value}
              onChange={onChange}
              onBlur={() => (value >= min ? keep(value) : onChange(last()))}
              min={min}
              max={max}
              step={step}
              aria-label={numberLabel}
              className="w-24"
            />
          ) : (
            <Field label={numberLabel}>
              <NumberInput
                value={value}
                onChange={onChange}
                onBlur={() => (value >= min ? keep(value) : onChange(last()))}
                min={min}
                max={max}
                step={step}
                className="w-24"
              />
            </Field>
          )}
        </div>
      ) : null}
    </div>
  );
}

/** A label/value line inside a panel. `indent`: a part of the row above (a subfolder under its folder), inset with its rule. */
export function Row({ label, value, mono, danger, tag, indent }: { label: string; value: ReactNode; mono?: boolean; danger?: boolean; tag?: ReactNode; indent?: boolean }) {
  return (
    <div className={cn("flex items-start justify-between gap-4 px-4 py-3", indent && "ml-6")}>
      <span className="text-ink shrink-0">{label}</span>
      <span className="flex items-baseline justify-end gap-3 min-w-0 text-right">
        <span className={cn("break-words min-w-0", mono ? "font-mono text-mono-small tabular" : "", danger ? "text-danger" : "text-ink-2")}>{value}</span>
        {tag ? <span className="shrink-0">{tag}</span> : null}
      </span>
    </div>
  );
}

export function Panel({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cn("rounded-lg border border-border bg-surface divide-y divide-rule", className)}>{children}</div>;
}

