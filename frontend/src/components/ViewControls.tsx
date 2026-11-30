import type { CSSProperties, KeyboardEvent, ReactNode } from "react";
import { Button } from "@/components/Button";
import { CollapsibleButton } from "@/components/Collapsible";
import { Switch, TextInput } from "@/components/Form";
import { cn } from "@/lib/utils";

/** gap-x-4 at the 14 px root */
const GAP = 14;

/**
 * The grid of a control row (DESIGN.md Layout, rules 3 and 4): `columns` equal tracks that
 * fill the row; where they would be narrower than 9rem, as many 9rem tracks as fit (so a
 * field moves to the next line with its neighbours, not alone). The 0.5px keeps rounding
 * from losing a track. Shared by the map's and Export's controls, so Days sits in the same
 * place on both tabs.
 */
export function controlGrid(columns: number): CSSProperties {
  return { gridTemplateColumns: `repeat(auto-fill, minmax(max(9rem, calc((100% - ${(columns - 1) * GAP}px) / ${columns} - 0.5px)), 1fr))` };
}

/**
 * The controls above a drawing (Papers → Graph, Digests → Ranking map), one layout for both,
 * flush under the view strip (its rule is the top rule): the number and choice fields on a grid
 * of `columns` equal tracks filling the row (count a `wide` field as two), labels above; then a
 * second row on the same tracks: the switch in the first track, Search across the middle ones,
 * Reset view in the last, on the row's right edge.
 */
export function ViewControls({
  children,
  toggle,
  search,
  onReset,
  columns = 6,
  fields,
}: {
  children: ReactNode;
  toggle?: ReactNode;
  search: ReactNode;
  onReset: () => void;
  /** tracks of the first row: the fields, a wide one counting two */
  columns?: number;
  /** the fields behind a toggle of their own (the Graph's Layout, review P38): shown only while open */
  fields?: { label: string; open: boolean; onToggle: () => void };
}) {
  const grid = controlGrid(columns);
  return (
    <div className="border-b border-border py-3 space-y-3">
      {fields ? (
        <CollapsibleButton open={fields.open} onToggle={fields.onToggle}>
          {fields.label}
        </CollapsibleButton>
      ) : null}
      {!fields || fields.open ? (
        <div className="grid grid-flow-row-dense gap-x-4 gap-y-3 items-end" style={grid}>
          {children}
        </div>
      ) : null}
      <div className="grid gap-x-4 gap-y-3 items-end" style={grid}>
        {toggle ? <div className="col-start-1 min-w-0">{toggle}</div> : null}
        <div className={cn("min-w-0", toggle ? "col-[2/-2]" : "col-[1/-2]")}>{search}</div>
        <div className="col-[-2/-1] justify-self-end">
          <Button variant="text" className="h-control" onClick={onReset}>
            Reset view
          </Button>
        </div>
      </div>
    </div>
  );
}

/** A field of the grid, label above; `wide` spans two tracks (a segmented choice), `group` for a control that is not one input. */
export function ViewField({ label, children, wide, group, className }: { label: string; children: ReactNode; wide?: boolean; group?: boolean; className?: string }) {
  const cls = cn("block min-w-0", wide && "col-span-2", className);
  const head = <span className="block text-label text-muted-foreground mb-1">{label}</span>;
  const body = <span className="flex h-control items-center">{children}</span>;
  return group ? (
    <div className={cls}>
      {head}
      {body}
    </div>
  ) : (
    <label className={cls}>
      {head}
      {body}
    </label>
  );
}

/** The switch of the second row, its label above like every other control's. */
export function ViewSwitch({ label, on, onChange }: { label: string; on: boolean; onChange: (on: boolean) => void }) {
  return (
    <div className="block min-w-0">
      <span className="block text-label text-muted-foreground mb-1" aria-hidden>
        {label}
      </span>
      <span className="flex h-control items-center">
        <Switch on={on} onChange={onChange} label={label} />
      </span>
    </div>
  );
}

/** Search, filling its cell of the second row. */
export function ViewSearch({
  value,
  onChange,
  placeholder,
  title,
  mono,
  onEnter,
}: {
  value: string;
  onChange: (v: string) => void;
  placeholder: string;
  title: string;
  mono?: boolean;
  onEnter: () => void;
}) {
  return (
    <label className="block min-w-0">
      <span className="block text-label text-muted-foreground mb-1">Search</span>
      <TextInput
        type="search"
        value={value}
        onChange={onChange}
        mono={mono}
        placeholder={placeholder}
        title={title}
        onKeyDown={(e: KeyboardEvent<HTMLInputElement>) => {
          if (e.key === "Enter") onEnter();
        }}
      />
    </label>
  );
}
