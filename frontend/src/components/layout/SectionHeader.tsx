import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

/**
 * Settings frame (DESIGN.md Layout, rule 7).
 *
 * SectionHeader: a section's title (h3, `row-title`), an optional description under it
 * (`label`, muted) and optional actions at the right of the title. The title row is at least
 * `h-control` high whether or not there are actions, so the description sits at the same
 * distance under every title.
 *   <SectionHeader title="Account" description="The library notes are read from." actions={<Button>Edit</Button>} />
 *
 * SettingsPage: one Settings page: title (h2, `section-title`), optional description, then
 * the sections with one fixed spacing between them (no separator rules). `wide` drops the
 * 2xl max width (a page with a table, such as Feeds). `actions` (page-level buttons) sit at
 * the right of the title, from md up in an `h-control` box level with the title row (the
 * title row is that high on every page); below md they go under the description.
 *   <SettingsPage title="Zotero" description="Where notes come from.">
 *     <section><SectionHeader title="Account" />...</section>
 *     <SettingsPanel title="Writing to Zotero" ... />
 *   </SettingsPage>
 */
export function SectionHeader({ title, description, actions, className }: { title: ReactNode; description?: ReactNode; actions?: ReactNode; className?: string }) {
  return (
    <div className={cn("grid grid-cols-[minmax(0,1fr)_auto] gap-x-4", className)}>
      <h3 className="min-h-control flex items-center text-row-title font-semibold text-ink">{title}</h3>
      {actions ? <div className="min-h-control flex items-center justify-end gap-2">{actions}</div> : <div />}
      {description ? <div className="col-span-full text-label text-muted-foreground">{description}</div> : null}
    </div>
  );
}

export function SettingsPage({
  title,
  description,
  actions,
  wide,
  children,
  className,
}: {
  title: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  wide?: boolean;
  children: ReactNode;
  className?: string;
}) {
  return (
    <div className={cn(!wide && "max-w-2xl", className)}>
      <div className="mb-5 grid grid-cols-1 md:grid-cols-[minmax(0,1fr)_auto] gap-x-4">
        <h2 className="md:col-start-1 md:row-start-1 min-h-control flex items-center text-section-title font-semibold text-ink">{title}</h2>
        {description ? <p className="md:col-span-full md:row-start-2 text-label text-muted-foreground">{description}</p> : null}
        {actions ? (
          <div className="mt-2 md:mt-0 md:col-start-2 md:row-start-1 md:h-control flex flex-wrap md:flex-nowrap items-center gap-2">{actions}</div>
        ) : null}
      </div>
      <div className="flex flex-col gap-8">{children}</div>
    </div>
  );
}
