import { Check, Clock, Loader2, X } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "@/lib/utils";
import { OUTCOME } from "@/lib/outcomes";

/**
 * The one badge vocabulary from DESIGN.md "Components > Badges".
 * Bucket badges (Kept / Maybe, words from lib/outcomes) are 600; status badges are 500.
 */
export type BadgeKind =
  | "keep"
  | "maybe"
  | "title-only"
  | "in-zotero"
  | "queued"
  | "in-progress"
  | "has-note"
  | "no-summary"
  | "failed"
  | "paused"
  | "correctable";

const LOOK: Record<BadgeKind, { className: string; label: string; icon?: ReactNode; bucket?: boolean }> = {
  keep: { className: "bg-accent-soft text-accent-ink", label: OUTCOME.keep.label, bucket: true },
  maybe: { className: "bg-neutral-soft text-ink-2", label: OUTCOME.maybe.label, bucket: true },
  "title-only": { className: "border border-dashed border-faint text-muted-foreground", label: "Title only" },
  "in-zotero": { className: "border border-control text-ink-2", label: "In Zotero" },
  queued: { className: "border border-faint text-ink-2", label: "Queued", icon: <Clock className="size-3" aria-hidden /> },
  "in-progress": {
    className: "border border-link text-link",
    label: "In progress",
    icon: <Loader2 className="size-3 animate-spin" aria-hidden />,
  },
  "has-note": {
    className: "border border-success text-success",
    label: "Has note",
    icon: <Check className="size-3" aria-hidden />,
  },
  "no-summary": { className: "border border-faint text-muted-foreground", label: "No summary" },
  failed: {
    className: "bg-danger-soft border border-danger-line text-danger",
    label: "Failed",
    icon: <X className="size-3" aria-hidden />,
    bucket: true,
  },
  paused: { className: "bg-neutral-soft text-ink-2", label: "Paused" },
  correctable: { className: "border border-faint text-ink-2", label: "Correctable" },
};

export function Badge({
  kind,
  children,
  className,
  dim,
  title,
}: {
  kind: BadgeKind;
  children?: ReactNode;
  className?: string;
  /** greyed, e.g. when the Zotero cache is stale */
  dim?: boolean;
  title?: string;
}) {
  const look = LOOK[kind];
  return (
    <span
      title={title}
      className={cn(
        "inline-flex items-center gap-1 rounded-sm px-1.5 text-badge whitespace-nowrap",
        look.bucket ? "font-semibold tracking-[0.02em]" : "font-medium",
        look.className,
        dim && "opacity-60",
        className,
      )}
    >
      {look.icon}
      {children ?? look.label}
    </span>
  );
}
