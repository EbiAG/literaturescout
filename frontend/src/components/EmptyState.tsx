import type { ReactNode } from "react";

/** DESIGN.md "Empty states": say what is missing and what to do, in a dashed border box. */
export function EmptyState({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="rounded-lg border border-dashed border-border bg-surface px-5 py-8 text-center">
      <p className="text-ink font-medium">{title}</p>
      {children ? <div className="mt-1 text-muted-foreground">{children}</div> : null}
    </div>
  );
}
