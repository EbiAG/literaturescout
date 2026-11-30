import { Check, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { cn } from "@/lib/utils";

/**
 * Inline rename (DESIGN.md "Feeds table"): input + save/cancel, Enter saves,
 * Escape cancels. The parent decides when it is shown.
 */
export function InlineEdit({
  value,
  onSave,
  onCancel,
  label,
  className,
  busy,
}: {
  value: string;
  onSave: (next: string) => void;
  onCancel: () => void;
  label: string;
  className?: string;
  busy?: boolean;
}) {
  const [draft, setDraft] = useState(value);
  const ref = useRef<HTMLInputElement>(null);
  useEffect(() => {
    ref.current?.focus();
    ref.current?.select();
  }, []);
  const save = () => {
    const next = draft.trim();
    if (!next || next === value) onCancel();
    else onSave(next);
  };
  return (
    <form
      className={cn("inline-flex items-center gap-1 max-w-full", className)}
      onSubmit={(e) => {
        e.preventDefault();
        save();
      }}
    >
      <input
        ref={ref}
        aria-label={label}
        value={draft}
        disabled={busy}
        onChange={(e) => setDraft(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Escape") onCancel();
        }}
        className="h-8 min-w-0 flex-1 rounded-md border border-control bg-surface px-2 text-body text-ink"
      />
      <button type="submit" aria-label="Save" disabled={busy} className="size-8 inline-flex items-center justify-center rounded-md text-success hover:bg-neutral-soft">
        <Check className="size-4" aria-hidden />
      </button>
      <button type="button" aria-label="Cancel" onClick={onCancel} className="size-8 inline-flex items-center justify-center rounded-md text-muted-foreground hover:bg-neutral-soft">
        <X className="size-4" aria-hidden />
      </button>
    </form>
  );
}
