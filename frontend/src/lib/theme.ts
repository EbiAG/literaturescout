import { useSyncExternalStore } from "react";

/**
 * Theme preference, shared by every component that reads it (the header
 * toggle and the Settings radio stay in sync). Stored in localStorage;
 * "system" follows the OS and re-applies when it changes.
 */
export type Theme = "system" | "light" | "dark";
const KEY = "theme";
const MQ = "(prefers-color-scheme: dark)";

let current: Theme = (typeof localStorage !== "undefined" && (localStorage.getItem(KEY) as Theme)) || "system";
const listeners = new Set<() => void>();

function apply() {
  const dark = current === "dark" || (current === "system" && matchMedia(MQ).matches);
  document.documentElement.classList.toggle("dark", dark);
  document.documentElement.style.colorScheme = dark ? "dark" : "light";
}

function notify() {
  listeners.forEach((l) => l());
}

if (typeof window !== "undefined") {
  apply();
  matchMedia(MQ).addEventListener("change", () => {
    if (current === "system") {
      apply();
      notify();
    }
  });
}

export function setTheme(t: Theme) {
  current = t;
  localStorage.setItem(KEY, t);
  // On a long page the restyle takes a moment, and the browser would paint the header
  // (its own layer) before the rest. A view transition keeps the old picture until the
  // new one is complete and swaps it at once (no animation: index.css). Older browsers
  // switch as before.
  const doc = document as Document & { startViewTransition?: (cb: () => void) => unknown };
  if (doc.startViewTransition) {
    doc.startViewTransition(() => {
      apply();
      notify();
    });
  } else {
    apply();
    notify();
  }
}

function subscribe(cb: () => void) {
  listeners.add(cb);
  return () => listeners.delete(cb);
}

export function useTheme(): [Theme, (t: Theme) => void] {
  const theme = useSyncExternalStore(subscribe, () => current, () => "system" as Theme);
  return [theme, setTheme];
}

/** True when the page is currently dark (whatever the preference says). */
export function useIsDark(): boolean {
  return useSyncExternalStore(
    (cb) => {
      const un = subscribe(cb);
      const mq = matchMedia(MQ);
      mq.addEventListener("change", cb);
      return () => {
        un();
        mq.removeEventListener("change", cb);
      };
    },
    () => current === "dark" || (current === "system" && matchMedia(MQ).matches),
    () => false,
  );
}
