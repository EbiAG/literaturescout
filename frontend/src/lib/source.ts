/**
 * The source line under a paper title: the journal it was published in, then
 * "via" the feed it came from, under the name the user gave that feed. When
 * the journal is unknown the paper's `journal` holds the feed's RSS title
 * (`journalIsFeed`), and the feed's name stands alone.
 */
export function sourceLine(journal: string | null | undefined, feedName: string | null | undefined, journalIsFeed?: boolean): { primary: string; via: string | null } {
  const j = (journal ?? "").trim();
  const f = (feedName ?? "").trim();
  if (journalIsFeed || !j) return { primary: f || j || "Unknown feed", via: null };
  return { primary: j, via: f && f.toLowerCase() !== j.toLowerCase() ? f : null };
}
