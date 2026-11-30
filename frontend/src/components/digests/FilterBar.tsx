import { Segmented, inputClass, selectClass } from "@/components/Form";
import { FilterBar as Bar, FilterField } from "@/components/layout/FilterBar";
import { cn } from "@/lib/utils";

export type Show = "all" | "keep" | "maybe";
export type Sort = "digest" | "journal" | "title";

export type DigestFilters = {
  show: Show;
  source: string; // journal / feed title, "" = all
  tag: string; // "" = all
  /** a ranked digest: the closest interest's name, "" = all */
  closest: string;
  q: string;
  sort: Sort;
};

export const DEFAULT_FILTERS: DigestFilters = { show: "all", source: "", tag: "", closest: "", q: "", sort: "digest" };

/**
 * DESIGN.md Layout, rule 4, on the shared bar (layout/FilterBar), flush under the view
 * strip: a segmented Show control first, then selects, then a growing search input,
 * then Sort. The caller renders ShowingLine below. A ranked digest (every paper kept,
 * no model) has no Show control, and its Tag filter is an Interest filter over the
 * papers' closest interests.
 */
export function FilterBar({
  filters,
  onChange,
  counts,
  journals,
  journalLabels = {},
  tags,
  interests,
}: {
  filters: DigestFilters;
  onChange: (patch: Partial<DigestFilters>) => void;
  counts: { all: number; keep: number; maybe: number };
  journals: string[];
  /** feed title -> display name, when the user renamed the feed */
  journalLabels?: Record<string, string>;
  tags: string[];
  /** set for a ranked digest: the closest interests of its papers */
  interests?: string[];
}) {
  const ranked = interests != null;
  const segments: { value: Show; label: string; n: number }[] = [
    { value: "all", label: "All", n: counts.all },
    { value: "keep", label: "Kept", n: counts.keep },
    { value: "maybe", label: "Maybe", n: counts.maybe },
  ];
  return (
    <Bar flush>
      {ranked ? null : (
        <FilterField label="Show" group>
          <Segmented label="Show" value={filters.show} onChange={(v) => onChange({ show: v })} options={segments.map((s) => ({ value: s.value, label: `${s.label} ${s.n}` }))} />
        </FilterField>
      )}
      <FilterField label="Journal or feed" width="14rem">
        <select className={selectClass} value={filters.source} onChange={(e) => onChange({ source: e.target.value })}>
          <option value="">All journals and feeds</option>
          {journals.map((j) => (
            <option key={j} value={j}>
              {journalLabels[j] ? `${journalLabels[j]} (via ${j})` : j}
            </option>
          ))}
        </select>
      </FilterField>
      {ranked ? (
        <FilterField label="Interest" width="11rem">
          <select className={cn(selectClass, filters.closest && "text-link font-semibold")} value={filters.closest} onChange={(e) => onChange({ closest: e.target.value })}>
            <option value="">All interests</option>
            {interests.map((t) => (
              <option key={t} value={t}>
                {t}
              </option>
            ))}
          </select>
        </FilterField>
      ) : (
        <FilterField label="Tag" width="9rem">
          <select className={cn(selectClass, filters.tag && "text-link font-semibold")} value={filters.tag} onChange={(e) => onChange({ tag: e.target.value })}>
            <option value="">All tags</option>
            {tags.map((t) => (
              <option key={t} value={t}>
                #{t}
              </option>
            ))}
          </select>
        </FilterField>
      )}
      <FilterField label="Search" grow>
        <input
          type="search"
          className={inputClass}
          placeholder="Title, abstract or reason"
          value={filters.q}
          onChange={(e) => onChange({ q: e.target.value })}
          aria-label="Search title, abstract or reason"
        />
      </FilterField>
      <FilterField label="Sort">
        <select className={selectClass} value={filters.sort} onChange={(e) => onChange({ sort: e.target.value as Sort })}>
          <option value="digest">Best first</option>
          <option value="journal">Journal</option>
          <option value="title">Title</option>
        </select>
      </FilterField>
    </Bar>
  );
}
