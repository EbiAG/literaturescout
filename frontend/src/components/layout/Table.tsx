import { type CSSProperties, type ReactNode, createContext, useContext } from "react";
import { cn } from "@/lib/utils";

/**
 * The one table (DESIGN.md Layout, rule 5). One CSS grid owns the column tracks; the header
 * and every row are subgrids of it, so headers sit over their cells on every row.
 *   columns   { key, label, width, align?, mono? }: `width` is a CSS track ("minmax(0,2fr)",
 *             "96px"); never `auto` or a bare `fr`. align "right" for numbers and counts
 *             (with mono); dates and times are mono, left. The rows' 16 px side padding is
 *             taken from the first and last track.
 *   actions   width of a fixed last column for row actions ("96px"); its header is empty
 *   minWidth  in the grid layout the grid keeps this width and the panel scrolls sideways ("880px")
 *   valign    "start" when cells wrap to several lines (counts then sit on the first line)
 *   stackBelow "md" (default) or "lg": below it the rows stack; "lg" for a table in the
 *             Settings column, so it never scrolls sideways between md and lg
 *   Column.hideBelow "md" | "lg": the column is left out of the stacked layout below that
 *             width (the grid always shows it; "lg" acts as "md" in a table that stacks below md)
 * TableRow: one row; `cells` maps column keys to content (any ReactNode), `actions` fills the
 * actions column, `tint="danger"` for a failed row, `after` spans the full width under the
 * cells (a log tail, an open editor). TableGroup: a full-width group heading row (a Section).
 * Below `stackBelow` each row stacks: the first column is the title line (with the actions at its
 * right), every other column a "label: value" line (no label when the column's label is "").
 *   <Table columns={[{ key: "job", label: "Job", width: "minmax(0,1.2fr)" },
 *       { key: "took", label: "Took", width: "70px", align: "right", mono: true }]} actions="110px">
 *     <TableRow cells={{ job: "Fetch feeds", took: "2 min" }} actions={<Button variant="text">Edit</Button>} />
 *   </Table>
 */
export type Column = {
  key: string;
  label: string;
  width: string;
  align?: "left" | "right";
  mono?: boolean;
  /** hidden in the stacked layout below this width (never in the grid) */
  hideBelow?: "md" | "lg";
};

type Stack = "md" | "lg";

// the grid's classes per breakpoint, written out so Tailwind sees them
const AT = {
  md: {
    panel: "md:overflow-x-auto",
    grid: "md:grid md:grid-cols-[var(--table-cols)] md:min-w-[var(--table-min)]",
    header: "hidden md:grid md:grid-cols-subgrid md:col-span-full",
    row: "md:grid-cols-subgrid md:col-span-full",
    placed: "md:col-start-auto md:row-start-auto",
    one: "md:col-span-1",
    prefix: "md:hidden",
    right: "md:text-right",
    full: "md:col-span-full",
  },
  lg: {
    panel: "lg:overflow-x-auto",
    grid: "lg:grid lg:grid-cols-[var(--table-cols)] lg:min-w-[var(--table-min)]",
    header: "hidden lg:grid lg:grid-cols-subgrid lg:col-span-full",
    row: "lg:grid-cols-subgrid lg:col-span-full",
    placed: "lg:col-start-auto lg:row-start-auto",
    one: "lg:col-span-1",
    prefix: "lg:hidden",
    right: "lg:text-right",
    full: "lg:col-span-full",
  },
} as const;

type Ctx = { columns: Column[]; hasActions: boolean; valign: "center" | "start"; stack: Stack };
const TableContext = createContext<Ctx>({ columns: [], hasActions: false, valign: "center", stack: "md" });

const ROW = "px-4 gap-x-4";

export function Table({
  columns,
  actions,
  minWidth,
  valign = "center",
  stackBelow = "md",
  children,
  className,
}: {
  columns: Column[];
  actions?: string;
  minWidth?: string;
  valign?: "center" | "start";
  stackBelow?: Stack;
  children: ReactNode;
  className?: string;
}) {
  const tracks = [...columns.map((c) => c.width), ...(actions ? [actions] : [])].join(" ");
  const style = { "--table-cols": tracks, "--table-min": minWidth ?? "0px" } as CSSProperties;
  const at = AT[stackBelow];
  return (
    <TableContext.Provider value={{ columns, hasActions: Boolean(actions), valign, stack: stackBelow }}>
      <div className={cn("rounded-lg border border-border bg-surface", at.panel, className)}>
        <div style={style} className={cn(at.grid, "gap-x-4 divide-y divide-rule")}>
          <div className={cn(at.header, "h-10 items-center text-label text-muted-foreground", ROW)}>
            {columns.map((c) => (
              <div key={c.key} className={cn("min-w-0 truncate", c.align === "right" && "text-right")}>
                {c.label}
              </div>
            ))}
            {actions ? <div /> : null}
          </div>
          {children}
        </div>
      </div>
    </TableContext.Provider>
  );
}

export function TableRow({
  cells,
  actions,
  tint,
  after,
  className,
}: {
  cells: Record<string, ReactNode>;
  actions?: ReactNode;
  tint?: "danger";
  after?: ReactNode;
  className?: string;
}) {
  const { columns, hasActions, valign, stack } = useContext(TableContext);
  const at = AT[stack];
  const [first, ...rest] = columns;
  return (
    <div
      className={cn(
        "grid grid-cols-[minmax(0,1fr)_auto] gap-y-1 py-3",
        at.row,
        valign === "center" ? "items-center" : "items-start",
        ROW,
        tint === "danger" && "bg-danger-soft",
        className,
      )}
    >
      {first ? (
        <div className={cn("min-w-0 col-start-1 row-start-1", at.placed, !hasActions && cn("col-span-2", at.one), cellClass(first, stack))}>
          {cells[first.key]}
        </div>
      ) : null}
      {rest.map((c) => (
        <div key={c.key} className={cn("min-w-0 col-span-2", at.one, cellClass(c, stack))}>
          {c.label ? <span className={cn(at.prefix, "text-label text-muted-foreground font-sans")}>{c.label}: </span> : null}
          {cells[c.key]}
        </div>
      ))}
      {hasActions ? (
        <div className={cn("min-w-0 col-start-2 row-start-1 flex items-center justify-end gap-1", at.placed)}>{actions}</div>
      ) : null}
      {after ? <div className="col-span-full min-w-0">{after}</div> : null}
    </div>
  );
}

/** A full-width heading row inside the table (a Section of the Feeds table). */
export function TableGroup({ children, className }: { children: ReactNode; className?: string }) {
  const { stack } = useContext(TableContext);
  return <div className={cn(AT[stack].full, "flex flex-wrap items-center gap-3 min-h-11 pt-3 pb-1.5", ROW, className)}>{children}</div>;
}

function cellClass(c: Column, stack: Stack) {
  // a column hidden below lg in a table that is a grid from md would leave a hole: hide it below md only
  const hide = c.hideBelow === "lg" && stack === "lg" ? "max-lg:hidden" : c.hideBelow ? "max-md:hidden" : null;
  return cn(c.mono && "font-mono text-mono-small tabular mono-words", c.align === "right" && AT[stack].right, hide);
}
