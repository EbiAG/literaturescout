import { useSyncExternalStore } from "react";

export function useMediaQuery(query: string): boolean {
  return useSyncExternalStore(
    (cb) => {
      const mq = matchMedia(query);
      mq.addEventListener("change", cb);
      return () => mq.removeEventListener("change", cb);
    },
    () => matchMedia(query).matches,
    () => false,
  );
}

/** DESIGN.md "Phone": layouts change under 768 px. */
export function useIsPhone(): boolean {
  return useMediaQuery("(max-width: 767px)");
}
