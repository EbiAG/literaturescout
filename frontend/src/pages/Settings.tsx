import { NavLink, Outlet } from "react-router-dom";
import { PageHeader } from "@/components/PageHeader";
import { cn } from "@/lib/utils";
import type { Health } from "@/lib/api";
import { useHealth } from "@/lib/status";

/**
 * Settings is a section with pages: a left list on
 * desktop, a scrolling row of links on phones, the page beside or below.
 */
export const SETTINGS_PAGES = [
  // in the order a paper meets them: what comes in, how it is ranked and screened, notes, then housekeeping
  { to: "general", label: "General" },
  { to: "feeds", label: "Feeds" },
  { to: "interests", label: "Interests" },
  { to: "ranking", label: "Ranking" },
  { to: "llm", label: "Language model" },
  { to: "zotero", label: "Zotero" },
  { to: "email", label: "E-mail" },
  { to: "notes-folder", label: "Notes folder" }, // with the Autocommit panel (its own page until 2026-11-29)
  { to: "jobs", label: "Jobs" },
  { to: "about", label: "About" },
];

/** Pages for features that are switched off: still listed, greyed. */
function unused(health: Health | undefined): Set<string> {
  const m = health?.modules;
  if (!m) return new Set();
  const out = new Set<string>();
  if (m.scout === "fetch") out.add("interests").add("ranking");
  if (m.scout !== "model" && !m.notes) out.add("llm");
  if (!m.notes) out.add("zotero");
  return out;
}

export default function SettingsPage() {
  const off = unused(useHealth().data);
  return (
    <div className="space-y-6">
      <PageHeader title="Settings" />
      <div className="md:grid md:grid-cols-[200px_1fr] md:gap-10">
        <nav aria-label="Settings pages" className="mb-5 md:mb-0 flex md:flex-col gap-0.5 overflow-x-auto md:overflow-visible md:sticky md:top-[calc(var(--spacing-header)+1.5rem)] md:self-start">
          {SETTINGS_PAGES.map((p) => (
            <NavLink
              key={p.to}
              to={p.to}
              className={({ isActive }) =>
                cn(
                  "px-3 min-h-touch md:min-h-9 flex items-center rounded-md text-body no-underline whitespace-nowrap",
                  isActive ? "bg-neutral-soft text-ink font-medium" : off.has(p.to) ? "text-faint hover:text-ink hover:bg-neutral-soft/60" : "text-muted-foreground hover:text-ink hover:bg-neutral-soft/60",
                )
              }
            >
              {p.label}
            </NavLink>
          ))}
        </nav>
        <div className="min-w-0 space-y-8">
          <Outlet />
        </div>
      </div>
    </div>
  );
}
