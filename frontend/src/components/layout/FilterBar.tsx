import type { CSSProperties, ReactNode } from "react";
import { cn } from "@/lib/utils";

/**
 * The one filter bar (DESIGN.md Layout, rule 4): labelled controls in one wrapping row
 * between border rules, the label above every control (segmented controls and switches
 * too), each control `h-control` high and bottom-aligned.
 *   FilterBar   flush: no top rule, for a bar directly under a TabStrip (its rule is enough)
 *   FilterField label (omit for a text button such as "Reset view": it gets the control
 *               height and lines up with the controls); `grow` for the search field (fills
 *               the rest of the row; the only field that grows); `width` the field's fixed
 *               width ("14rem"), kept when it wraps; without either it is as wide as its control. `group`
 *               when the control is not one input (Segmented, Switch, a set of buttons):
 *               the label is then not a <label>, and the control names itself. `note`: a short
 *               instruction on the label's line (Papers, Show No note: what ticking does).
 *   ShowingLine "Showing N of M", plus "Clear filters" when `onClear` is given; below the bar.
 *   <FilterBar flush>
 *     <FilterField label="Show" group><Segmented label="Show" ... /></FilterField>
 *     <FilterField label="Journal or feed" width="14rem"><select className={selectClass} /></FilterField>
 *     <FilterField label="Search" grow><input type="search" className={inputClass} /></FilterField>
 *   </FilterBar>
 *   <ShowingLine shown={12} total={40} onClear={filtered ? clear : undefined} />
 */
export function FilterBar({ flush, children, className }: { flush?: boolean; children: ReactNode; className?: string }) {
  return <div className={cn("border-b border-border py-3 flex flex-wrap items-end gap-x-4 gap-y-3", !flush && "border-t", className)}>{children}</div>;
}

export function FilterField({
  label,
  children,
  grow,
  width,
  group,
  note,
  className,
}: {
  label?: string;
  children: ReactNode;
  grow?: boolean;
  width?: string;
  group?: boolean;
  note?: ReactNode;
  className?: string;
}) {
  const style: CSSProperties | undefined = width && !grow ? { flex: `0 0 ${width}`, width } : undefined;
  const cls = cn("block min-w-0 max-w-full", grow ? "flex-[1_1_12rem] min-w-[12rem]" : !width && "flex-none", className); // max-w-full: a wide Segmented scrolls inside the bar on a phone
  const head = !label ? null : note ? (
    <span className="flex flex-wrap items-baseline gap-x-3 text-label mb-1">
      <span className="text-muted-foreground">{label}</span>
      <span className="text-ink-2">{note}</span>
    </span>
  ) : (
    <span className="block text-label text-muted-foreground mb-1">{label}</span>
  );
  const body = <span className="flex h-control items-center">{children}</span>;
  return group || !label ? (
    <div className={cls} style={style}>
      {head}
      {body}
    </div>
  ) : (
    <label className={cls} style={style}>
      {head}
      {body}
    </label>
  );
}

export function ShowingLine({ shown, total, onClear, className }: { shown: number; total: number; onClear?: () => void; className?: string }) {
  return (
    <div className={cn("flex items-center gap-4 text-label text-muted-foreground tabular", className)}>
      <span>
        Showing {shown} of {total}
      </span>
      {onClear ? (
        <button type="button" className="text-link hover:underline" onClick={onClear}>
          Clear filters
        </button>
      ) : null}
    </div>
  );
}
