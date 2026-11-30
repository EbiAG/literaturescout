import { ChevronDown } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

/**
 * DESIGN.md "Collapsible sections": the heading is a button whose label is
 * followed by a chevron, right when closed, down when open.
 */
export function CollapsibleButton({
  open,
  onToggle,
  children,
  className,
  controls,
}: {
  open: boolean;
  onToggle: () => void;
  children: ReactNode;
  className?: string;
  controls?: string;
}) {
  return (
    <button
      type="button"
      onClick={onToggle}
      aria-expanded={open}
      aria-controls={controls}
      className={cn(
        "inline-flex items-center gap-1 text-button font-medium text-link hover:underline rounded-sm",
        className,
      )}
    >
      {children}
      <ChevronDown
        aria-hidden
        className={cn("size-3.5 transition-transform motion-reduce:transition-none", !open && "-rotate-90")}
      />
    </button>
  );
}
