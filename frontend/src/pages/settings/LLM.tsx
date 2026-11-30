import { useState } from "react";
import { Link } from "react-router-dom";
import { Button } from "@/components/Button";
import { EmptyState } from "@/components/EmptyState";
import { Working } from "@/components/Working";
import { Field, LinesInput, NumberInput, Panel, Row, Segmented, Select, TextInput } from "@/components/Form";
import { PromptsPanel } from "@/components/settings/PromptsPanel";
import { SettingsPage } from "@/components/layout/SectionHeader";
import { KeyPanel, keyStatusText } from "@/components/settings/KeyPanel";
import { SettingsPanel, StackedRow, ValueRow, useEditor } from "@/components/settings/SettingsPanel";
import { type LLMSettings, useKeyStatus, useLLMOptions, useLLMTest, useSettings } from "@/lib/settings";
import { providerOf, useSectionDraft } from "@/lib/settingsForm";
import { cn } from "@/lib/utils";

const MODES: { value: LLMSettings["mode"]; label: string }[] = [
  { value: "local", label: "On this computer" },
  { value: "api", label: "Cloud account" },
  { value: "cli", label: "Command-line tool" },
];

const MODE_HELP: Record<LLMSettings["mode"], string> = {
  local: "Ollama, LM Studio or any locally accessible tool.",
  api: "A cloud account with a provider such as OpenRouter, OpenAI or Anthropic, using an API key.",
  cli: "Claude Code, Codex or Gemini CLI, signed in on this computer with your subscription.",
};

const JSON_MODES: { value: LLMSettings["json_mode"]; label: string }[] = [
  { value: "auto", label: "Auto" },
  { value: "schema", label: "Enforced" },
  { value: "prompt", label: "In the prompt" },
];

const sameUrl = (a: string, b: string) => a.replace(/\/$/, "") === b.replace(/\/$/, "");

export default function LLMPage() {
  const settings = useSettings();
  const options = useLLMOptions();
  const form = useSectionDraft("llm", settings.data?.sections.llm);
  const editor = useEditor();
  const test = useLLMTest();
  // "Custom" picked from the Provider list: the list says Custom even while the address is still a preset's
  const [customPick, setCustomPick] = useState(false);
  const d = form.draft;
  const keyStatus = useKeyStatus(d?.mode === "api" ? providerOf(d.base_url) : undefined, d?.api_key_env);
  const sec = settings.data?.sections;
  const used = Boolean(sec && (sec.scout.mode === "model" || sec.notes.enabled)); // Screened digest or Paper notes
  const unused = (
    <>
      No module uses the language model: set the digest to Screened or switch on Paper notes in Settings → <Link to="/settings/general">General</Link>.
    </>
  );

  if (settings.isPending || options.isPending) return <Working>Loading</Working>;
  if (settings.isError) return <EmptyState title="Could not load the settings">{(settings.error as Error).message}</EmptyState>;
  if (!d || !options.data) return null;
  const opts = options.data;
  const presetOptions = Object.entries(opts.presets).filter(([, p]) => p.mode === d.mode);
  const preset = presetOptions.find(([, p]) => sameUrl(p.base_url, d.base_url))?.[0] ?? "custom";
  const picked = customPick ? "custom" : preset;
  const providerName = preset === "custom" ? undefined : opts.presets[preset]?.name;
  const cli = opts.cli_commands[d.command];
  const commandName = d.command === "custom" ? "Custom command" : (cli?.name ?? d.command);
  const modeLabel = MODES.find((m) => m.value === d.mode)?.label ?? d.mode;
  const chooseMode = (v: LLMSettings["mode"]) => {
    setCustomPick(false);
    // the other mode's preset address (or none) becomes this mode's first preset; an address of your own stays
    const all = Object.values(opts.presets);
    const otherPreset = !d.base_url || all.some((p) => p.mode !== v && sameUrl(p.base_url, d.base_url));
    const first = all.find((p) => p.mode === v);
    if (v !== "cli" && otherPreset && first) form.patch({ mode: v, base_url: first.base_url, model: first.model });
    else form.set("mode", v);
  };

  return (
    <SettingsPage title="Language model" description="Screens the papers for the digest and writes paper notes.">
      <div className="space-y-3">
        <SettingsPanel
          title="Model"
          help="Language model used to screen papers and write notes."
          state={editor.panel("model", form)}
          disabled={!used}
          disabledHint={unused}
          className="max-w-2xl"
          readView={
            <>
              <ValueRow label="Where it runs" value={modeLabel} />
              {d.mode === "cli" ? (
                <>
                  <ValueRow label="Command" value={d.command === "custom" ? d.cli_template.join(" ") : commandName} mono={d.command === "custom"} stacked={d.command === "custom"} />
                  <ValueRow label="Model" value={d.cli_model} mono />
                </>
              ) : (
                <>
                  {providerName ? (
                    <ValueRow label="Provider" value={providerName} />
                  ) : (
                    <Row
                      label="Provider"
                      value={
                        <>
                          Custom (<span className="font-mono text-mono-small">{d.base_url}</span>)
                        </>
                      }
                    />
                  )}
                  <ValueRow label="Model" value={d.model} mono />
                  {d.mode === "api" ? (
                    <Row
                      label="API key"
                      value={!providerOf(d.base_url) ? "No server address yet" : keyStatusText(keyStatus.data, "key", true)}
                      danger={!providerOf(d.base_url) || (keyStatus.data ? !keyStatus.data.found : false)}
                    />
                  ) : null}
                </>
              )}
            </>
          }
          formActions={
            <>
              <Button variant="secondary" busy={test.isPending} onClick={() => test.mutate(d)}>
                Test
              </Button>
              <span className="text-label text-muted-foreground">Test the model</span>
            </>
          }
        >
          <Field label="Where it runs" help={MODE_HELP[d.mode]} changed={form.isDirty("mode")}>
            <Segmented value={d.mode} onChange={chooseMode} options={MODES} label="Where the language model runs" />
          </Field>

          {d.mode !== "cli" ? (
            <>
              <Field label="Provider" help="Fills in the server address and a default model. For another tool, choose Custom and enter its address." changed={form.isDirty("base_url")}>
                <Select
                  value={picked}
                  onChange={(v) => {
                    setCustomPick(v === "custom");
                    const p = opts.presets[v];
                    if (p) form.patch({ base_url: p.base_url, model: p.model });
                  }}
                  options={[...presetOptions.map(([k, p]) => ({ value: k, label: p.name })), { value: "custom", label: "Custom" }]}
                  className="max-w-xs"
                />
              </Field>
              <Field label="Server address" help="Up to and including /v1." changed={form.isDirty("base_url")}>
                <TextInput value={d.base_url} onChange={(v) => form.set("base_url", v)} mono className="max-w-md" />
              </Field>
              <Field label="Model" help="The name of the language model, for example qwen3:14b or anthropic/claude-sonnet-4.5." changed={form.isDirty("model")}>
                <TextInput value={d.model} onChange={(v) => form.set("model", v)} mono className="max-w-md" />
              </Field>
              {d.mode === "api" ? <KeyPanel envName={d.api_key_env} onEnvName={(v) => form.set("api_key_env", v)} baseUrl={d.base_url} providerName={providerName} /> : null}
            </>
          ) : (
            <>
              <Field label="Command" changed={form.isDirty("command")}>
                <Select
                  value={d.command}
                  onChange={(v) => form.patch({ command: v, cli_model: opts.cli_commands[v]?.models[0] ?? d.cli_model })}
                  options={[...Object.entries(opts.cli_commands).map(([k, c]) => ({ value: k as LLMSettings["command"], label: c.name })), { value: "custom" as const, label: "Custom command" }]}
                  className="max-w-xs"
                />
              </Field>
              <Field label="Model" help="The model the tool uses, for example sonnet." changed={form.isDirty("cli_model")}>
                <TextInput value={d.cli_model} onChange={(v) => form.set("cli_model", v)} mono list="cli-models" className="max-w-xs" />
                <datalist id="cli-models">
                  {(cli?.models ?? []).map((m) => (
                    <option key={m} value={m} />
                  ))}
                </datalist>
              </Field>
              {d.command === "custom" ? (
                <Field label="Command template" help="One argument per line. Help lists the placeholders." changed={form.isDirty("cli_template")}>
                  <LinesInput value={d.cli_template} onChange={(v) => form.set("cli_template", v)} rows={5} className="font-mono text-mono-small max-w-md" />
                </Field>
              ) : null}
            </>
          )}
        </SettingsPanel>

        {test.data ? (
          <Panel className={cn("max-w-2xl", !test.data.ok && "border-danger-line")}>
            <Row label="Model" value={test.data.label} mono />
            {test.data.ok ? (
              <>
                <StackedRow label="Reply" value={test.data.reply ?? ""} />
                <Row label="Time" value={`${test.data.seconds} s`} mono />
              </>
            ) : (
              <StackedRow label="Error" value={test.data.error ?? "Failed"} danger />
            )}
          </Panel>
        ) : test.isError ? (
          <p className="text-label text-danger">{(test.error as Error).message}</p>
        ) : null}
      </div>

      <SettingsPanel
        title="Advanced"
        help="Answer format, context window, time limit and a separate model for the digest."
        state={editor.panel("advanced", form)}
        disabled={!used}
        disabledHint={unused}
        className="max-w-2xl"
        readView={
          <>
            {d.mode !== "cli" ? <ValueRow label="Answer format" value={JSON_MODES.find((j) => j.value === d.json_mode)?.label ?? d.json_mode} /> : null}
            <ValueRow label="Context window" value={d.context_tokens} unit="tokens" />
            <ValueRow label="Time limit" value={d.timeout_seconds} unit="s" />
            <ValueRow label="Model for the digest" value={d.scoring_model} mono empty="Same as above" />
            <ValueRow label="Temperature" value={d.temperature} />
          </>
        }
      >
        <div className="grid gap-4 sm:grid-cols-2">
          {d.mode !== "cli" ? (
            <Field
              label="Answer format"
              help="Auto works with most servers. If Test or screening fails with Unexpected answer, choose In the prompt."
              className="sm:col-span-2"
              changed={form.isDirty("json_mode")}
            >
              <Select value={d.json_mode} onChange={(v) => form.set("json_mode", v)} options={JSON_MODES} className="max-w-xs" />
            </Field>
          ) : null}
          <Field label="Context window (tokens)" help="Must match the context window set on the server." changed={form.isDirty("context_tokens")}>
            <NumberInput value={d.context_tokens} onChange={(v) => form.set("context_tokens", v)} min={2000} step={1000} />
          </Field>
          <Field label="Time limit (seconds)" help="For each request to the language model." changed={form.isDirty("timeout_seconds")}>
            <NumberInput value={d.timeout_seconds} onChange={(v) => form.set("timeout_seconds", v)} min={10} step={10} />
          </Field>
          <Field label="Model for the digest" help="Optional: a different model for screening, for example a smaller, faster one." changed={form.isDirty("scoring_model")}>
            <TextInput value={d.scoring_model} onChange={(v) => form.set("scoring_model", v)} mono placeholder="Same as above" />
          </Field>
          <Field label="Temperature" changed={form.isDirty("temperature")}>
            <NumberInput value={d.temperature} onChange={(v) => form.set("temperature", v)} min={0} max={2} step={0.1} />
          </Field>
        </div>
      </SettingsPanel>

      <PromptsPanel editor={editor} disabled={!used} disabledHint={unused} />
    </SettingsPage>
  );
}
