import { useState } from "react";
import { Link } from "react-router-dom";
import { Button } from "@/components/Button";
import { CollapsibleButton } from "@/components/Collapsible";
import { EmptyState } from "@/components/EmptyState";
import { Working } from "@/components/Working";
import { Field, ListInput, NumberInput, Panel, Row, Segmented, Select, TextInput } from "@/components/Form";
import { SectionHeader, SettingsPage } from "@/components/layout/SectionHeader";
import { keyStatusText, noStoreLine, storeLine } from "@/components/settings/KeyPanel";
import { ConfirmRemove, LiveSwitch, SettingsPanel, StackedRow, ValueRow, useEditor, useLiveSetting } from "@/components/settings/SettingsPanel";
import { formatDayShort } from "@/lib/format";
import { type EmailSettings, useEmailOptions, useEmailPreview, useEmailSendLatest, useEmailTest, useKeyStore, useSettings } from "@/lib/settings";
import { useSectionDraft } from "@/lib/settingsForm";
import { cn } from "@/lib/utils";

/**
 * Settings → E-mail: one switch, Send e-mails (each digest with papers, as the
 * Digest job writes it), and the account that sends. A From address other than
 * the e-mail address is for the config file only (email.from_address).
 */
const PROVIDERS: { value: EmailSettings["provider"]; label: string }[] = [
  { value: "gmail", label: "Gmail" },
  { value: "smtp", label: "Other" },
];

/** Gmail takes an app password, a separate one Google makes for one app; other providers mostly the account's (E3, E7, E13). */
const passwordWord = (provider: EmailSettings["provider"]) => (provider === "gmail" ? "App password" : "Password");

export default function EmailPage() {
  const settings = useSettings();
  const options = useEmailOptions();
  const form = useSectionDraft("email", settings.data?.sections.email);
  const live = useLiveSetting("email");
  const editor = useEditor();
  const test = useEmailTest();
  const again = useEmailSendLatest();
  const preview = useEmailPreview();
  const d = form.draft;
  const store = useKeyStore(`email:${d?.username ?? ""}`, d?.password_env ?? "");

  if (settings.isPending || options.isPending) return <Working>Loading</Working>;
  if (settings.isError) return <EmptyState title="Could not load the settings">{(settings.error as Error).message}</EmptyState>;
  if (!d || !options.data) return null;
  const o = options.data;
  const pw = store.status.data;
  const enabled = settings.data.sections.email.enabled;
  const word = passwordWord(d.provider);
  // Outlook is no longer offered: an older install that chose it shows as Other, with its server kept
  const kind = d.provider === "outlook" ? "smtp" : d.provider;

  const applyPreset = (p: EmailSettings["provider"]) => {
    const preset = o.presets[p] ?? {};
    form.patch({ provider: p, ...(preset.host ? { host: preset.host, port: preset.port, security: preset.security } : {}) } as Partial<EmailSettings>);
  };

  return (
    <SettingsPage title="E-mail" description="Sends each digest by e-mail.">
      <div className="space-y-3">
        <LiveSwitch
          on={enabled}
          // one switch since 2026-11-29: an older Send each digest (daily) is switched on with it
          onChange={(v) => void live.set(v ? { enabled: true, daily: true } : { enabled: false })}
          label="Send e-mails"
          hint={enabled && o.missing.length ? `Missing: ${o.missing.join(", ")}. Nothing is sent until these are set.` : undefined}
          live={live}
        />

        {!enabled ? (
          <p className="text-label text-muted-foreground">
            For Gmail you need an app password, not your account password: see <Link to="/help/settings#e-mail">Help</Link>.
          </p>
        ) : null}
      </div>

      <div className="space-y-3">
        <SettingsPanel
          title="Account details"
          state={editor.panel("email", form)}
          disabled={!enabled}
          disabledHint="Switch on Send e-mails above."
          openWhen={enabled && !d.username}
          className="max-w-2xl"
          readView={
            <>
              <ValueRow label="Provider" value={PROVIDERS.find((p) => p.value === kind)?.label ?? kind} />
              <ValueRow label="Mail server" value={`${d.host}:${d.port}, ${d.security.toUpperCase()}`} mono />
              <ValueRow label="E-mail address" value={d.username} />
              <Row label={word} value={keyStatusText(pw, word.toLowerCase(), true)} danger={pw ? !pw.found : false} />
              <ValueRow label="Recipients" value={d.recipients} stacked empty="The e-mail address" />
            </>
          }
          formActions={
            <Button variant="secondary" busy={test.isPending} disabled={again.isPending} onClick={() => test.mutate(d)}>
              Send a test e-mail
            </Button>
          }
          actions={
            <span className="inline-flex flex-wrap items-center gap-x-3 gap-y-2">
              <Button variant="secondary" busy={again.isPending} disabled={!enabled || test.isPending} title={enabled ? undefined : "Switch on Send e-mails first"} onClick={() => again.mutate()}>
                Send the latest digest
              </Button>
              {again.isSuccess ? (
                <span className="text-label text-success">Sent: {formatDayShort(again.data.day)}</span>
              ) : again.isError ? (
                <span className="text-label text-danger">{(again.error as Error).message}</span>
              ) : !enabled ? (
                <span className="text-label text-muted-foreground">E-mail is off.</span>
              ) : null}
            </span>
          }
        >
          <Field label="Provider" changed={form.isDirty("provider")}>
            <Segmented value={kind} onChange={applyPreset} options={PROVIDERS} label="E-mail provider" />
          </Field>
          {kind === "smtp" ? (
            <div className="grid gap-4 sm:grid-cols-[1fr_8rem_10rem]">
              <Field label="Mail server" changed={form.isDirty("host")}>
                <TextInput value={d.host} onChange={(v) => form.set("host", v)} mono />
              </Field>
              <Field label="Port" changed={form.isDirty("port")}>
                <NumberInput value={d.port} onChange={(v) => form.set("port", v)} min={1} max={65535} />
              </Field>
              <Field label="Security" changed={form.isDirty("security")}>
                <Select
                  value={d.security}
                  onChange={(v) => form.set("security", v)}
                  options={[
                    { value: "ssl", label: "SSL" },
                    { value: "starttls", label: "STARTTLS" },
                    { value: "none", label: "None" },
                  ]}
                />
              </Field>
            </div>
          ) : (
            <p className="text-label text-muted-foreground">
              {d.host}:{d.port}, {d.security.toUpperCase()}
            </p>
          )}
          <Field label="E-mail address" help="The address that sends the digests and signs in to the mail server." changed={form.isDirty("username")}>
            <TextInput type="email" value={d.username} onChange={(v) => form.set("username", v)} className="max-w-md" />
          </Field>
          <PasswordPanel envName={d.password_env} onEnvName={(v) => form.set("password_env", v)} provider={`email:${d.username}`} username={d.username} word={word} />
          <Field label="Recipients" help="Comma-separated. Empty sends it to the e-mail address above." changed={form.isDirty("recipients")}>
            <ListInput value={d.recipients} onChange={(v) => form.set("recipients", v)} className="max-w-md" />
          </Field>
        </SettingsPanel>

        {test.data ? (
          <Panel className={cn("max-w-2xl", !test.data.ok && "border-danger-line")}>
            {test.data.ok ? <StackedRow label="Sent to" value={test.data.to?.join(", ") ?? ""} /> : <StackedRow label="Error" value={test.data.error ?? "Failed"} danger />}
          </Panel>
        ) : test.isError ? (
          <p className="text-label text-danger">{(test.error as Error).message}</p>
        ) : null}
      </div>

      {enabled ? (
        <section className="space-y-3">
          <SectionHeader
            title="Preview"
            description="Example e-mail, built from the latest digest."
            actions={
              <Button variant="secondary" busy={preview.isPending} onClick={() => preview.mutate(1)}>
                Show preview
              </Button>
            }
          />
          {preview.isError ? <p className="text-label text-danger">{(preview.error as Error).message}</p> : null}
          {preview.data ? (
            <div className="space-y-2">
              <Panel className="max-w-2xl">
                <StackedRow label="Subject" value={preview.data.subject} />
                <Row label="Digest" value={`${preview.data.end} · ${preview.data.keep} kept, ${preview.data.maybe} maybe`} />
              </Panel>
              <iframe title="E-mail preview" srcDoc={`<!doctype html><meta charset="utf-8"><body style="margin:12px">${preview.data.html}</body>`} className="w-full max-w-3xl h-[28rem] rounded-md border border-border bg-white" sandbox="" />
            </div>
          ) : null}
        </section>
      ) : null}
    </SettingsPage>
  );
}

function PasswordPanel({ envName, onEnvName, provider, username, word }: { envName: string; onEnvName: (v: string) => void; provider: string; username: string; word: string }) {
  const store = useKeyStore(provider, envName);
  const [pw, setPw] = useState("");
  const [envOpen, setEnvOpen] = useState(false);
  const s = store.status.data;
  return (
    <div className="space-y-3 rounded-lg border border-border bg-bg p-4 max-w-xl">
      <div className="text-row-title font-semibold text-ink">{word}</div>
      <p className={cn("text-label", s?.found ? "text-success" : "text-muted-foreground")}>{keyStatusText(s, word.toLowerCase())}</p>
      {s?.store_available || !username ? (
        <Field label={username ? `${word} for ${username}` : word} help={username ? storeLine("the password") : "Enter the e-mail address first."}>
          <div className="flex flex-wrap items-center gap-2">
            <TextInput type="password" autoComplete="off" value={pw} onChange={setPw} mono disabled={!username} className="flex-1 min-w-56 w-auto" />
            <Button variant="secondary" disabled={!pw.trim() || !username} busy={store.set.isPending} onClick={() => store.set.mutate(pw, { onSuccess: () => setPw("") })}>
              Store
            </Button>
            {s?.source === "store" ? <ConfirmRemove label="Remove password" busy={store.remove.isPending} onRemove={() => store.remove.mutate()} /> : null}
          </div>
        </Field>
      ) : s ? (
        <p className="text-label text-muted-foreground">{noStoreLine(envName)}</p>
      ) : null}
      {/* E13: a failed Store or Remove says why, as on Zotero */}
      {store.set.isError ? <p className="text-label text-danger">{(store.set.error as Error).message}</p> : null}
      {store.remove.isError ? <p className="text-label text-danger">{(store.remove.error as Error).message}</p> : null}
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
