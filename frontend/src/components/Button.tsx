import { Loader2 } from "lucide-react";
import type { ButtonHTMLAttributes } from "react";
import { cn } from "@/lib/utils";

type Variant = "primary" | "secondary" | "danger" | "text" | "icon" | "danger-text";

/** DESIGN.md button-primary / button-secondary / button-text / button-icon.
 *  `danger`: a destructive action at panel level, and the confirm of every destructive step
 *  (secondary shape, danger text and border). `danger-text`: a destructive action inside a row,
 *  always followed by an inline confirm.
 *  `busy`: the action is running; the label stays, the button is disabled and a spinner sits before the text.
 *  Primary, secondary and danger are `h-control` (34 px, the height of inputs and the segmented box).
 *  Text buttons have no side padding, so one that starts a row sits on the column edge; in a control
 *  row give them `className="h-control"` to centre them on the controls. */
export function Button({
  variant = "secondary",
  className,
  type = "button",
  busy = false,
  disabled,
  children,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; busy?: boolean }) {
  return (
    <button
      type={type}
      className={cn(
        "inline-flex items-center justify-center gap-1.5 text-button font-medium rounded-md whitespace-nowrap",
        "disabled:opacity-50 disabled:pointer-events-none",
        variant === "primary" && "h-control px-3.5 bg-primary text-primary-foreground hover:opacity-90",
        variant === "secondary" && "h-control px-3.5 bg-surface text-ink border border-control hover:bg-neutral-soft",
        variant === "danger" && "h-control px-3.5 bg-surface text-danger border border-danger-line hover:bg-danger-soft",
        variant === "text" && "text-link hover:underline min-h-8",
        variant === "danger-text" && "text-danger hover:underline min-h-8",
        variant === "icon" && "size-[34px] text-muted-foreground hover:text-ink hover:bg-neutral-soft",
        className,
      )}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
      {...props}
    >
      {busy ? <Loader2 className="size-3.5 animate-spin shrink-0" aria-hidden /> : null}
      {children}
    </button>
  );
}
