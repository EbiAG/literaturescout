/**
 * The outcome words: what happened to a fetched paper. This file is the only
 * place that spells them; badges, filters, the map, Home and Feeds import
 * from here, and docs/help.md ("Results") uses the same words
 * (backend/tests/test_vocabulary.py checks both).
 *
 * The keys are the stored values (contracts/pool.md) and never change; only
 * the words do. A spot check (stored as `audit`) is not an outcome: the API
 * shows it under the model's verdict with `spot_check` set.
 */
export type Outcome = "fetched" | "kept" | "keep" | "maybe" | "drop" | "cut" | "unscored" | "audit";

export const OUTCOME: Record<Outcome, { label: string; meaning: string }> = {
  fetched: { label: "New", meaning: "Not ranked yet: the digest is off or has not run." },
  kept: { label: "Kept", meaning: "Ranked among the best: in the digest." },
  keep: { label: "Kept", meaning: "The language model scored it 7 or more: in the digest." },
  maybe: { label: "Maybe", meaning: "The language model scored it 5 or 6: in the digest." },
  drop: { label: "Dropped", meaning: "The language model scored it below 5." },
  cut: { label: "Skipped", meaning: "Ranked below the papers kept." },
  unscored: { label: "No answer", meaning: "Sent to the language model, but its answer could not be read." },
  audit: { label: "Spot check", meaning: "Ranked lower, but sent to the language model anyway to check the ranking." },
};

/** The mark beside a verdict for a paper that reached the model as a spot check. */
export const SPOT_CHECK = OUTCOME.audit;

/** The heading of the outcome filter and column. */
export const RESULT = "Result";

/** "7 kept", "105 dropped", "262 new", "5 spot checks". */
export function outcomeCount(n: number, o: Outcome): string {
  if (o === "audit") return `${n} spot check${n === 1 ? "" : "s"}`;
  return `${n} ${OUTCOME[o].label.toLowerCase()}`;
}
