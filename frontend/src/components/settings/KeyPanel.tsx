import { useState } from "react";
import { Button } from "@/components/Button";
import { CollapsibleButton } from "@/components/Collapsible";
import { Field, TextInput } from "@/components/Form";
import { ConfirmRemove } from "@/components/settings/SettingsPanel";
import { type KeyStatus, useKeyStatus, useRemoveKey, useSetKey } from "@/lib/settings";
import { providerOf } from "@/lib/settingsForm";
import { cn } from "@/lib/utils";

/** Where Store keeps a secret (RK9, Z8, E13): `what` is "the key", "the password" or "your user ID and API key". */
export const storeLine = (what: string) => `Store saves ${what} in your computer's password store, not in the app's files.`;

/** The line for a computer without a credential store (Z11, E15). */
export const noStoreLine = (variables: string) => `This computer has no credential store: set the environment variable${variables.includes(" and ") ? "s" : ""} ${variables} manually instead.`;

/**
 * A secret's status, the same lines on every page (RK9, Z10, E7). `noun` names it ("key",
 * "password", "user ID"); `short` drops "store one below" for a read view, which has no box below.
 */
export function keyStatusText(s: KeyStatus | undefined, noun: string, short = false): string {
  if (!s) return "Checking";
  if (s.source === "env") return `From the environment variable ${s.env_name}.`;
  if (s.source === "store") return "Stored on this computer.";
  return short ? `No ${noun} yet.` : `No ${noun} yet: store one below or set ${s.env_name}.`;
}

/** A cloud account's API key, kept in the system's credential store per provider
 *  (the host of `baseUrl`): the Language model and Ranking pages share it. `providerName`
 *  is the provider's own name (OpenAI), else the host is shown. */
export function KeyPanel({ envName, onEnvName, baseUrl, providerName }: { envName: string; onEnvName: (v: string) => void; baseUrl: string; providerName?: string }) {
  const provider = providerOf(baseUrl);
  const status = useKeyStatus(provider, envName);
  const setKey = useSetKey();
  const removeKey = useRemoveKey();
  const [key, setKeyText] = useState("");
  const [envOpen, setEnvOpen] = useState(false);
  const s = status.data;
  if (!provider)
    return (
      <div className="space-y-3 rounded-lg border border-border bg-bg p-4 max-w-xl">
        <div className="text-row-title font-semibold text-ink">API key</div>
        <p className="text-label text-muted-foreground">Enter the server address first.</p>
      </div>
    );
  return (
    <div className="space-y-3 rounded-lg border border-border bg-bg p-4 max-w-xl">
      <div className="text-row-title font-semibold text-ink">API key</div>
      <p className={cn("text-label", s?.found ? "text-success" : "text-muted-foreground")}>{keyStatusText(s, "key")}</p>
      {s?.store_available ? (
        <Field label={`Key for ${providerName || provider}`} help={storeLine("the key")}>
          <div className="flex flex-wrap items-center gap-2">
            <TextInput type="password" autoComplete="off" value={key} onChange={setKeyText} mono placeholder="paste the key" className="flex-1 min-w-56 w-auto" />
            <Button
              variant="secondary"
              disabled={!key.trim()}
              busy={setKey.isPending}
              onClick={() =>
                setKey.mutate(
                  { key, provider },
                  {
                    onSuccess: () => setKeyText(""),
                  },
                )
              }
            >
              Store
            </Button>
            {s.source === "store" ? <ConfirmRemove label="Remove API key" busy={removeKey.isPending} onRemove={() => removeKey.mutate(provider)} /> : null}
          </div>
        </Field>
      ) : s ? (
        <p className="text-label text-muted-foreground">{noStoreLine(envName)}</p>
      ) : null}
      {setKey.isError ? <p className="text-label text-danger">{(setKey.error as Error).message}</p> : null}
      {removeKey.isError ? <p className="text-label text-danger">{(removeKey.error as Error).message}</p> : null}
      <div>
        <CollapsibleButton open={envOpen} onToggle={() => setEnvOpen((o) => !o)}>
          Environment variable
        </CollapsibleButton>
        {envOpen ? (
          <Field label="Variable name" className="mt-2">
            <TextInput value={envName} onChange={onEnvName} mono className="max-w-xs" />
          </Field>
        ) : null}
      </div>
    </div>
  );
}
