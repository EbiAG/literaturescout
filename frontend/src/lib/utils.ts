import { clsx, type ClassValue } from "clsx";
import { extendTailwindMerge } from "tailwind-merge";

/**
 * The app's own type scale (index.css `--text-*`). Plain twMerge does not know
 * these names, takes `text-button` / `text-label` for colours, and drops them
 * when a colour such as `text-ink` follows: the element then shows at the base
 * size. Registered here as font sizes, so size and colour classes coexist.
 */
const TEXT_SIZES = [
  "page-title",
  "note-title",
  "section-title",
  "card-title",
  "row-title",
  "group-title",
  "body",
  "body-strong",
  "reading",
  "reading-relaxed",
  "relevance",
  "label",
  "button",
  "badge",
  "mono",
  "mono-small",
  "log",
];

/** The app's named spacing (index.css `--spacing-*`): registered so `h-control` replaces `h-9` and the other way round. */
const SPACING = ["control", "touch", "header", "side", "side-max", "column-gap", "page-max", "reading-max"];

const twMerge = extendTailwindMerge({ extend: { theme: { text: TEXT_SIZES, spacing: SPACING } } });

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}
