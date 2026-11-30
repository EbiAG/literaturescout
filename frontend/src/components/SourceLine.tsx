/** The journal, then "via" the feed's name when it adds something (see lib/source.ts). */
export function SourceLine({ primary, via }: { primary: string; via: string | null }) {
  return (
    <>
      <span className="text-ink-2">{primary}</span>
      {via ? <span className="text-muted-foreground">· via {via}</span> : null}
    </>
  );
}
