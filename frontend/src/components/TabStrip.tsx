import { Link } from "react-router-dom";
import { cn } from "@/lib/utils";

/**
 * The underlined view strip: Papers' List | Tags | Graph
 * and Digests' List | Embedding map | Export. Each tab is an address, so a view
 * can be linked to; the pill control (Segmented) stays for filters. The first label sits on the
 * column edge. A FilterBar directly below takes `flush` (the strip's rule is its top rule).
 */
export function TabStrip({ label, tabs, className }: { label: string; tabs: { to: string; label: string; active: boolean }[]; className?: string }) {
  return (
    <nav aria-label={label} className={cn("flex gap-x-5 border-b border-border", className)}>
      {tabs.map((t) => (
        <Link
          key={t.to}
          to={t.to}
          aria-current={t.active ? "page" : undefined}
          className={cn("inline-flex items-center h-9 -mb-px border-b-2 text-button font-medium no-underline", t.active ? "border-primary text-ink" : "border-transparent text-muted-foreground hover:text-ink")}
        >
          {t.label}
        </Link>
      ))}
    </nav>
  );
}
