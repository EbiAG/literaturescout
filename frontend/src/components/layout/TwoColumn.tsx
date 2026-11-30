import { type ReactNode, useId, useState } from "react";
import { CollapsibleButton } from "@/components/Collapsible";
import { cn } from "@/lib/utils";

/**
 * The one two-column layout (DESIGN.md Layout, rule 2): a wrapping flex row, side column
 * `flex: 1 1 280px` (max 360), main column `flex: 999 1 600px`, 28 px between them.
 *   side               the side column's content (an <aside>)
 *   sidePosition       "left" for navigation (calendar, note contents, help contents),
 *                      "right" for status (Home); either way the side goes above on phones
 *   sideLabel          the aside's accessible name
 *   collapsibleOnPhone a label ("Calendar", "Contents"): below md the side sits behind a
 *                      CollapsibleButton with that label, closed until opened
 *   children           the main column
 *   <TwoColumn side={<Calendar />} sideLabel="Digest calendar" collapsibleOnPhone="Calendar">
 *     <DayHeader /> ...
 *   </TwoColumn>
 */
export function TwoColumn({
  side,
  sidePosition = "left",
  sideLabel,
  collapsibleOnPhone,
  children,
  className,
  sideClassName,
  mainClassName,
}: {
  side: ReactNode;
  sidePosition?: "left" | "right";
  sideLabel?: string;
  collapsibleOnPhone?: string;
  children: ReactNode;
  className?: string;
  sideClassName?: string;
  mainClassName?: string;
}) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const aside = (
    <aside className={cn("flex-[1_1_var(--spacing-side)] max-w-side-max min-w-0", collapsibleOnPhone && "space-y-2 md:space-y-0", sideClassName)} aria-label={sideLabel}>
      {collapsibleOnPhone ? (
        <>
          <div className="md:hidden">
            <CollapsibleButton open={open} onToggle={() => setOpen(!open)} controls={id} className="min-h-touch">
              {collapsibleOnPhone}
            </CollapsibleButton>
          </div>
          <div id={id} className={cn(!open && "hidden", "md:block")}>
            {side}
          </div>
        </>
      ) : (
        side
      )}
    </aside>
  );
  const main = <div className={cn("flex-[999_1_600px] min-w-0", mainClassName)}>{children}</div>;
  // right: main first in the source, and wrap-reverse puts the wrapped side on the line above
  return sidePosition === "left" ? (
    <div className={cn("flex flex-wrap gap-x-column-gap gap-y-5", className)}>
      {aside}
      {main}
    </div>
  ) : (
    <div className={cn("flex flex-wrap-reverse gap-x-column-gap gap-y-5", className)}>
      {main}
      {aside}
    </div>
  );
}
