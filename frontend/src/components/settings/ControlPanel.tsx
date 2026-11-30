import { useState } from "react";
import { Button } from "@/components/Button";
import { Working } from "@/components/Working";
import { Panel, TextInput } from "@/components/Form";
import { SectionHeader } from "@/components/layout/SectionHeader";
import { LiveSwitch } from "@/components/settings/SettingsPanel";
import type { Health } from "@/lib/api";
import { type ControlAction, useAutostart, useControl, useReloadAfterRestart, useSetAutostart } from "@/lib/status";

/**
 * Settings → General, last: Start when you sign in, then Restart, Quit, Reset and Uninstall
 * (on About until 2026-11-29). For a control action the server answers with the sentence
 * to show and then stops; the launcher does the rest. After a restart or a reset the page
 * waits for the new server and reloads. Shown only when the launcher runs the server
 * (`health.control`); the switch only when the installer set up a start entry here.
 */
export function ControlPanel({ h }: { h: Health }) {
  const control = useControl();
  const autostart = useAutostart(h.control);
  const setAutostart = useSetAutostart();
  const [confirm, setConfirm] = useState<"reset" | "uninstall" | null>(null);
  const [purge, setPurge] = useState(false);
  const [typed, setTyped] = useState("");
  const [done, setDone] = useState<{ action: ControlAction; message: string } | null>(null);

  useReloadAfterRestart(done?.action === "restart" || done?.action === "reset");

  if (!h.control) return null;
  const go = (action: ControlAction) =>
    control.mutate(action, {
      onSuccess: (r) => {
        setDone({ action, message: r.message });
        setConfirm(null);
      },
    });
  if (done) {
    const waiting = done.action === "restart" || done.action === "reset";
    return (
      <section className="space-y-2">
        <SectionHeader title="Control" />
        <Panel className="max-w-2xl">
          <p className="px-4 py-3 text-body text-ink">
            {done.message}
            {waiting ? <Working inline className="ml-1.5 text-inherit">Waiting for the app</Working> : null}
          </p>
        </Panel>
      </section>
    );
  }
  const deleting = confirm === "reset" || (confirm === "uninstall" && purge);
  const armed = !deleting || typed.trim().toLowerCase() === "delete";
  const on = autostart.data?.on;
  return (
    <section className="space-y-3">
      <SectionHeader title="Control" />
      {on != null ? (
        <LiveSwitch
          on={on}
          onChange={(v) => setAutostart.mutate(v)}
          label="Start when you sign in"
          help={
            on
              ? "The app runs hidden from the moment you sign in, so the daily jobs run on time."
              : "The app runs from when you open it until you quit it or shut down the computer. A job it missed in the meantime runs soon after you open it."
          }
          live={{
            state: setAutostart.isPending ? "saving" : setAutostart.isError ? "error" : setAutostart.isSuccess ? "saved" : "idle",
            error: setAutostart.isError ? (setAutostart.error as Error).message : null,
          }}
        />
      ) : null}
      <Panel className="max-w-2xl">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2 px-4 py-3">
          <Button disabled={control.isPending} busy={control.isPending && control.variables === "restart"} onClick={() => go("restart")}>
            Restart
          </Button>
          <Button disabled={control.isPending} busy={control.isPending && control.variables === "quit"} onClick={() => go("quit")}>
            Quit
          </Button>
          <Button
            variant="danger"
            disabled={control.isPending}
            onClick={() => {
              setConfirm("reset");
              setTyped("");
            }}
          >
            Reset
          </Button>
          {h.installed ? (
            <Button
              variant="danger"
              disabled={control.isPending}
              onClick={() => {
                setConfirm("uninstall");
                setPurge(false);
                setTyped("");
              }}
            >
              Uninstall
            </Button>
          ) : null}
        </div>
        {confirm ? (
          <div className="border-t border-rule px-4 py-3 space-y-3">
            <p className="text-body text-ink">
              {confirm === "reset" ? (
                <>
                  Reset deletes everything the app wrote under <span className="font-mono text-mono-small break-all">{h.app_dir}</span>: fetched papers, the settings saved in the app, the run history,
                  embeddings, logs and the feed list{h.folder ? "" : ", and the notes and digests"}.{h.folder ? " Your own notes folder, with its notes and digests, is not touched." : ""} The config file and
                  the tags written into Zotero stay. The app then restarts as if newly installed.
                </>
              ) : (
                <>
                  Uninstall stops the app starting when you sign in and removes its shortcuts. Your config, data and logs stay under{" "}
                  <span className="font-mono text-mono-small break-all">{h.app_dir}</span> unless selected below. Tags written into Zotero stay.
                </>
              )}
            </p>
            {confirm === "uninstall" ? (
              <label className="flex items-center gap-2 text-body text-ink">
                <input type="checkbox" checked={purge} onChange={(e) => setPurge(e.target.checked)} className="size-4 accent-[var(--accent)]" />
                Also delete everything under the app folder (your own notes folder is never touched)
              </label>
            ) : null}
            {deleting ? (
              <label className="block">
                <span className="block text-label text-muted-foreground mb-1">Type delete to confirm</span>
                <TextInput value={typed} onChange={setTyped} mono className="w-40" aria-label="Type delete to confirm" />
              </label>
            ) : null}
            <div className="flex items-center gap-3">
              <Button
                variant="danger"
                disabled={!armed}
                busy={control.isPending && control.variables !== "restart" && control.variables !== "quit"}
                onClick={() => go(confirm === "reset" ? "reset" : purge ? "purge" : "uninstall")}
              >
                {confirm === "reset" ? "Reset" : purge ? "Uninstall and delete" : "Uninstall"}
              </Button>
              <Button variant="secondary" disabled={control.isPending} onClick={() => setConfirm(null)}>
                Cancel
              </Button>
            </div>
            {control.isError ? <p className="text-label text-danger">{(control.error as Error).message}</p> : null}
          </div>
        ) : null}
      </Panel>
    </section>
  );
}
