import { Loader2 } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

/** Something still running: a spinner before a fixed word ("Loading", "Embedding 12 of 40 papers").
 *  The app's one way to say "busy" in text; the Button's `busy` is the same spinner on a button. */
export function Working({ children, className, inline }: { children: ReactNode; className?: string; inline?: boolean }) {
  const Tag = inline ? "span" : "p";
  return (
    <Tag className={cn("inline-flex items-center gap-1.5 text-muted-foreground", className)} role="status">
      <Loader2 className="size-3.5 animate-spin shrink-0" aria-hidden />
      <span>{children}</span>
    </Tag>
  );
}
