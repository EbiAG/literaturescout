import { Moon, Sun } from "lucide-react";
import { Segmented } from "@/components/Form";
import { LogoMark } from "@/components/LogoMark";
import { useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useEffect, useRef } from "react";
import { NavLink, Outlet } from "react-router-dom";
import { isNotRunning } from "@/lib/api";
import { useHealth } from "@/lib/status";
import { setTheme, useIsDark } from "@/lib/theme";
import { cn } from "@/lib/utils";

const NAV = [
  { to: "/", label: "Home", end: true },
  { to: "/feeds", label: "Feeds" },
  { to: "/digests", label: "Digests", module: "digest" as const },
  { to: "/papers", label: "Papers", module: "notes" as const },
  { to: "/settings", label: "Settings" },
  { to: "/help", label: "Help" },
];

/**
 * App shell per DESIGN.md "Layout > Shell": 56 px header on surface with a
 * bottom border, wordmark left, nav tabs right (active = ink, weight 500,
 * 2 px accent underline), plus a Light / Dark choice for the theme.
 */
export function Shell() {
  const dark = useIsDark();
  const health = useHealth();
  const name = "LiteratureScout"; // fixed (branding/README.md); /health reports the same
  // Paper notes off hides Papers; Digest off hides Digests unless older digests exist; until /health answers, show every tab
  const notesOn = health.data?.modules ? health.data.modules.notes : true;
  const digestsOn = health.data?.modules ? health.data.modules.scout !== "fetch" || health.data.digests !== false : true;
  const nav = NAV.filter((n) => !n.module || (n.module === "notes" ? notesOn : digestsOn));
  const stopped = health.isError && isNotRunning(health.error);
  // back after a stop: every page loads again without a reload
  const qc = useQueryClient();
  const wasStopped = useRef(false);
  useEffect(() => {
    if (stopped) wasStopped.current = true;
    else if (wasStopped.current && health.isSuccess) {
      wasStopped.current = false;
      void qc.invalidateQueries();
    }
  }, [stopped, health.isSuccess, qc]);
  useEffect(() => {
    document.title = name;
  }, [name]);
  // the wordmark per the logo readme: one word, "Literature" at 500 and "Scout" at 600 in the accent
  const wordmark = (
    <>
      Literature<span className="font-semibold text-link">Scout</span>
    </>
  );
  return (
    <div className="min-h-dvh flex flex-col">
      {/* sticky: the tabs stay reachable at the bottom of a long list; drawers (z-40) still cover it */}
      <header className="sticky top-0 z-30 min-h-header bg-surface border-b border-border">
        <div className="mx-auto max-w-page-max page-gutter min-h-header flex flex-wrap items-center gap-x-4">
          <NavLink to="/" className="flex items-center gap-2 text-ink font-medium no-underline mr-auto min-h-touch">
            <LogoMark className="size-5 text-ink" />
            <span className="tracking-[-0.015em]">{wordmark}</span>
          </NavLink>
          {/* phone: tabs take their own row below the wordmark and the theme button; desktop: one row */}
          <nav aria-label="Main" className="order-last basis-full md:order-none md:basis-auto flex items-stretch flex-wrap">
            {nav.map((n) => (
                <NavLink
                  key={n.to}
                  to={n.to}
                  end={n.end}
                  className={({ isActive }) =>
                    cn(
                      "relative flex items-center px-2.5 sm:px-3 min-h-touch text-body no-underline",
                      "text-muted-foreground hover:text-ink",
                      isActive && "text-ink font-medium after:absolute after:inset-x-3 after:bottom-0 after:h-0.5 after:bg-link",
                    )
                  }
                >
                  {n.label}
                </NavLink>
              ))}
          </nav>
          <ThemeToggle dark={dark} />
        </div>
      </header>
      {stopped ? (
        <div role="alert" className="border-b border-danger-line bg-danger-soft">
          <p className="mx-auto max-w-page-max page-gutter py-2.5 text-body text-ink">
            <span className="font-medium">LiteratureScout has stopped.</span> Start it from the LiteratureScout shortcut and this page reconnects by itself. If you
            uninstalled it, close this page.
          </p>
        </div>
      ) : null}
      <main className="flex-1">
        <div className="mx-auto max-w-page-max page-gutter py-7">
          <Outlet />
        </div>
      </main>
    </div>
  );
}

const THEME_OPTIONS: { value: "light" | "dark"; label: ReactNode; title: string }[] = [
  { value: "light", label: <Sun className="size-4" aria-hidden />, title: "Light" },
  { value: "dark", label: <Moon className="size-4" aria-hidden />, title: "Dark" },
];

/**
 * Theme: Light / Dark as two icons. The selected one is the theme in use (with
 * System, the one the system gives); a click sets it. System is chosen on
 * Settings → General → Appearance.
 */
function ThemeToggle({ dark }: { dark: boolean }) {
  return <Segmented size="sm" value={dark ? "dark" : "light"} onChange={(v) => setTheme(v)} options={THEME_OPTIONS} label="Theme" className="md:ml-2 shrink-0" />;
}
