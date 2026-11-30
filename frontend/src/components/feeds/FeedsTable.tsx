import { Pencil } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/Button";
import { CollapsibleButton } from "@/components/Collapsible";
import { InlineEdit } from "@/components/InlineEdit";
import { type Column, Table, TableGroup } from "@/components/layout/Table";
import { FeedRowItem, type FeedActions } from "@/components/feeds/FeedRowItem";
import type { FeedSection } from "@/lib/feeds";
import { plural } from "@/lib/format";

/**
 * The feed list on the shared Table (DESIGN.md Layout, rule 5): Status (OK or failed ({code}))
 * and Last OK mono left, Entries and New right-aligned mono, the switch and the icon buttons in a fixed last
 * column. The Feed column takes the rest; a paused feed's "Paused" sits on its address line,
 * so the title keeps the room and the address truncates first. Rows stack below lg; on a
 * phone a feed is its name and address (with the new count) beside the actions.
 */
export const FEED_COLS: Column[] = [
  { key: "feed", label: "Feed", width: "minmax(0,1fr)" },
  { key: "status", label: "Status", width: "96px", mono: true, hideBelow: "md" },
  { key: "entries", label: "Entries", width: "56px", align: "right", mono: true, hideBelow: "md" },
  { key: "new", label: "New", width: "40px", align: "right", mono: true, hideBelow: "md" },
  { key: "seen", label: "Last OK", width: "96px", mono: true, hideBelow: "md" },
];
export const FEED_ACTIONS = "116px";

export function FeedsTable({
  sections,
  expandAll = false,
  sectionNames,
  busy,
  actions,
  onRenameSection,
}: {
  sections: FeedSection[];
  /** a filter or search is on: every section open, so no match is hidden */
  expandAll?: boolean;
  sectionNames: string[];
  busy: boolean;
  actions: FeedActions;
  onRenameSection: (oldName: string, newName: string) => void;
}) {
  const [editingSection, setEditingSection] = useState<string | null>(null);
  // sections start closed, so the panels under the list stay in reach; the ones opened are remembered
  const [opened, setOpened] = useState<Set<string>>(() => new Set(readOpened()));
  const toggle = (name: string) =>
    setOpened((prev) => {
      const next = new Set(prev);
      if (next.has(name)) next.delete(name);
      else next.add(name);
      writeOpened([...next]);
      return next;
    });
  return (
    <Table columns={FEED_COLS} actions={FEED_ACTIONS} stackBelow="lg">
      {sections.flatMap((section) => {
        const open = expandAll || opened.has(section.name);
        const paused = section.feeds.filter((f) => f.paused).length;
        const heading = (
          <TableGroup key={`section:${section.name}`}>
            {editingSection === section.name ? (
              <InlineEdit
                value={section.name}
                label={`Rename section ${section.name}`}
                busy={busy}
                onCancel={() => setEditingSection(null)}
                onSave={(v) => {
                  onRenameSection(section.name, v);
                  setEditingSection(null);
                }}
                className="max-w-sm"
              />
            ) : (
              <>
                <h2 className="text-row-title font-semibold">
                  {/* the heading's size and ink; the chevron comes from CollapsibleButton */}
                  <CollapsibleButton open={open} onToggle={() => toggle(section.name)} className="text-left text-row-title font-semibold text-ink hover:text-link hover:no-underline">
                    {section.name}
                  </CollapsibleButton>
                </h2>
                <Button variant="icon" className="size-7" aria-label={`Rename section ${section.name}`} title="Rename section" disabled={busy} onClick={() => setEditingSection(section.name)}>
                  <Pencil className="size-3.5" aria-hidden />
                </Button>
              </>
            )}
            <span className="text-label text-muted-foreground tabular">{plural(section.feeds.length, "feed")}</span>
            {section.failing ? <span className="text-label text-danger tabular">{section.failing} failed</span> : null}
            {!open && paused ? <span className="text-label text-muted-foreground">{paused} paused</span> : null}
          </TableGroup>
        );
        if (!open) return [heading];
        if (section.feeds.length === 0) {
          return [
            heading,
            <div key={`empty:${section.name}`} className="md:col-span-full px-4 py-3 text-label text-muted-foreground italic">
              Empty section.
            </div>,
          ];
        }
        return [heading, ...section.feeds.map((f) => <FeedRowItem key={f.url} feed={f} sections={sectionNames} busy={busy} actions={actions} />)];
      })}
    </Table>
  );
}

const OPENED_KEY = "feeds.openSections";

function readOpened(): string[] {
  try {
    const v = JSON.parse(localStorage.getItem(OPENED_KEY) ?? "[]");
    return Array.isArray(v) ? v.filter((x) => typeof x === "string") : [];
  } catch {
    return [];
  }
}

function writeOpened(names: string[]) {
  try {
    localStorage.setItem(OPENED_KEY, JSON.stringify(names));
  } catch {
    /* private mode: forget on reload */
  }
}
