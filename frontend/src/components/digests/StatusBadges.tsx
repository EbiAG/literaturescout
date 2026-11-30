import { Link } from "react-router-dom";
import { Badge } from "@/components/Badge";
import type { ZoteroBadges } from "@/lib/api";
import { formatStamp } from "@/lib/format";
import { useZoteroStatus } from "@/lib/status";

/**
 * Status badges at the end of a digest title line (DESIGN.md "Badges"):
 * In Zotero, Queued, In progress, Failed from the Zotero index; Has note
 * from the vault. Greyed when the index is stale or unavailable.
 */
export function StatusBadges({
  zotero,
  noteStem,
  state,
  titleOnly,
}: {
  zotero?: ZoteroBadges;
  noteStem?: string;
  state: "ok" | "stale" | "unavailable";
  titleOnly?: boolean;
}) {
  const dim = state !== "ok";
  const stale = useStaleLine(state === "stale");
  const hint = state === "stale" ? stale : state === "unavailable" ? "Zotero unavailable" : undefined;
  if (!zotero && !noteStem && !titleOnly) return null;
  return (
    <span className="flex flex-wrap items-center gap-1.5 pt-0.5">
      {zotero ? (
        <a href={`zotero://select/library/items/${zotero.key}`} className="no-underline" title="Open in Zotero">
          <Badge kind="in-zotero" dim={dim} title={hint} />
        </a>
      ) : null}
      {zotero?.queued ? <Badge kind="queued" dim={dim} title={hint} /> : null}
      {zotero?.in_progress ? <Badge kind="in-progress" dim={dim} title={hint} /> : null}
      {zotero?.failed ? <Badge kind="failed" dim={dim} title={hint} /> : null}
      {noteStem ? (
        <Link to={`/papers/${encodeURIComponent(noteStem)}`} className="no-underline" title="Open the note">
          <Badge kind="has-note" />
        </Link>
      ) : null}
      {titleOnly ? <Badge kind="title-only" /> : null}
    </span>
  );
}

/** "Zotero last checked 21 Oct 08:02: out of date" (review H27, P2): the time of the app's last look at the library. */
export function useStaleLine(stale: boolean): string | undefined {
  const z = useZoteroStatus();
  if (!stale) return undefined;
  const at = z.data?.fetched;
  return at ? `Zotero last checked ${formatStamp(at)}: out of date` : "Zotero: out of date";
}
