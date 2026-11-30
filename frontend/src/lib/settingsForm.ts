import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { type SectionName, type Sections, useResetSection, useUpdateSection } from "@/lib/settings";

/**
 * Draft state for one settings section: starts
 * from the server's values, tracks edits, and saves the changed keys only when
 * `save()` is called from a panel's Save button. Nothing is saved on its own:
 * a value in a text box is never live until the user says so. The draft
 * follows the server when it changes while the form is clean.
 */
export type DraftForm = {
  dirty: boolean;
  changed: number;
  saving: boolean;
  error: string | null;
  save: () => Promise<boolean>;
  discard: () => void;
};

export function useSectionDraft<K extends SectionName>(section: K, server: Sections[K] | undefined) {
  const [draft, setDraft] = useState<Sections[K] | undefined>(server);
  const [saved, setSaved] = useState(false);
  const update = useUpdateSection(section);
  const reset = useResetSection(section);

  const changedKeys = useMemo(() => {
    if (!server || !draft) return [] as (keyof Sections[K])[];
    return (Object.keys(draft) as (keyof Sections[K])[]).filter((k) => JSON.stringify(draft[k]) !== JSON.stringify(server[k]));
  }, [server, draft]);
  // keys the server does not return (a choice sent along with a save, such as scout.instructions) ride with the stored keys but are not counted
  const storedChanged = useMemo(() => changedKeys.filter((k) => server && (k as string) in server), [server, changedKeys]);
  const dirty = storedChanged.length > 0;
  const dirtyRef = useRef(false);
  dirtyRef.current = dirty;

  useEffect(() => {
    if (server && !dirtyRef.current) setDraft(server);
  }, [server]);

  const set = useCallback(<F extends keyof Sections[K]>(key: F, value: Sections[K][F]) => {
    setSaved(false);
    setDraft((d) => (d ? { ...d, [key]: value } : d));
  }, []);

  const patch = useCallback((p: Partial<Sections[K]>) => {
    setSaved(false);
    setDraft((d) => (d ? { ...d, ...p } : d));
  }, []);

  /** Saves the changed keys; resolves true when the server took them. */
  const save = useCallback(async (): Promise<boolean> => {
    if (!server || !draft || storedChanged.length === 0) return true;
    const changed: Partial<Sections[K]> = {};
    for (const k of changedKeys) changed[k] = draft[k];
    try {
      const data = await update.mutateAsync(changed);
      setDraft(data);
      setSaved(true);
      return true;
    } catch {
      return false; // update.error carries the message
    }
  }, [server, draft, changedKeys, storedChanged, update]);

  const discard = useCallback(() => {
    setDraft(server);
    update.reset();
  }, [server, update]);

  const clearOverrides = useCallback(() => {
    reset.mutate(undefined, { onSuccess: (data) => setDraft(data) });
  }, [reset]);

  const isDirty = useCallback((key: keyof Sections[K]) => changedKeys.includes(key), [changedKeys]);

  return {
    draft,
    set,
    patch,
    dirty,
    changed: storedChanged.length,
    changedKeys,
    isDirty,
    save,
    discard,
    clearOverrides,
    saving: update.isPending || reset.isPending,
    saved,
    error: update.isError ? (update.error as Error).message : reset.isError ? (reset.error as Error).message : null,
  };
}

/** Host of a URL, for the credential-store entry name ("openrouter.ai"). */
export function providerOf(baseUrl: string): string {
  try {
    return new URL(baseUrl).host;
  } catch {
    return baseUrl;
  }
}
