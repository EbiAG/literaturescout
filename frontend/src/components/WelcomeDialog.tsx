import { X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Button } from "@/components/Button";
import { Segmented, Switch } from "@/components/Form";
import { type ScoutSettings, useWelcome } from "@/lib/settings";

type Mode = ScoutSettings["mode"];

type Kind = Exclude<Mode, "fetch">;

/** Digest is a switch with the kind under it, as in Settings → General (the same words). */
const KINDS: { value: Kind; label: string; help: string }[] = [
  { value: "embeddings", label: "Ranked", help: "Each day's papers are ordered by how well they fit your interests, and the best form the daily digest." },
  { value: "model", label: "Screened", help: "After ranking, a language model reads the best papers' abstracts and marks each Kept, Maybe or Dropped, with a reason. The daily digest has the Kept and Maybe papers." },
];

type Step = { to: string; label: string; what: string };

/** "Only feeds.", "Feeds and a ranked digest.", "Feeds, a screened digest and paper notes." (review W13) */
function choiceLine(digest: Mode, notes: boolean): string {
  const parts = ["Feeds", ...(digest !== "fetch" ? [`a ${digest === "model" ? "screened" : "ranked"} digest`] : []), ...(notes ? ["paper notes"] : [])];
  if (parts.length === 1) return "Only feeds.";
  return `${parts.slice(0, -1).join(", ")} and ${parts[parts.length - 1]}.`;
}

/** What the chosen parts need, in the order to set them up. */
function stepsFor(digest: Mode, notes: boolean): Step[] {
  const rank = digest !== "fetch";
  const model = digest === "model" || notes;
  return [
    { to: "/settings/feeds", label: "Feeds", what: "Click Add feed, paste a journal's web address and pick one of the feeds it finds." },
    ...(rank ? [{ to: "/settings/interests", label: "Interests", what: "Add your research interests, a sentence or two each. The app uses them to rank and screen the papers for the daily digest." }] : []),
    ...(rank ? [{ to: "/settings/ranking", label: "Ranking", what: "Choose where the ranking model runs: on this computer or with a cloud account." }] : []),
    ...(model
      ? [
          {
            to: "/settings/llm",
            label: "Language model",
            what: "Choose where the language model runs: on this computer (through Ollama or LM Studio), with a cloud account (such as OpenAI or Anthropic), or through a command-line tool (such as Claude Code).",
          },
        ]
      : []),
    ...(notes ? [{ to: "/settings/zotero", label: "Zotero", what: "Enter your Zotero user ID and API key." }] : []),
  ];
}

/**
 * The welcome on a new install's first open: which parts to use, then what
 * each needs. Feeds are always on; the digest and paper notes start off.
 * Closing it at any point keeps what is chosen so far and does not show it
 * again (Settings → General changes it later). A centred panel over the scrim:
 * the second overlay DESIGN.md allows.
 */
export function WelcomeDialog() {
  const welcome = useWelcome();
  const navigate = useNavigate();
  const [step, setStep] = useState<"choose" | "setup">("choose");
  const [digestOn, setDigestOn] = useState(false);
  const [kind, setKind] = useState<Kind>("model");
  const digest: Mode = digestOn ? kind : "fetch";
  const [notes, setNotes] = useState(false);
  const [gone, setGone] = useState(false);
  const panel = useRef<HTMLDivElement>(null);

  const save = () => welcome.mutateAsync({ digest, notes });
  const close = () => {
    setGone(true);
    void save();
  };

  useEffect(() => {
    panel.current?.focus();
  }, [step]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") close();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  });

  if (gone) return null;
  const steps = stepsFor(digest, notes);
  const chosen = KINDS.find((d) => d.value === kind)!;

  return (
    <div className="fixed inset-0 z-40 flex items-start sm:items-center justify-center overflow-y-auto p-4" role="presentation">
      <div className="fixed inset-0 bg-scrim" aria-hidden />
      <div
        ref={panel}
        tabIndex={-1}
        role="dialog"
        aria-modal="true"
        aria-labelledby="welcome-title"
        className="relative w-full max-w-[560px] rounded-lg border border-border bg-surface outline-none"
      >
        <header className="flex items-center justify-between gap-3 px-5 h-header border-b border-border">
          <h2 id="welcome-title" className="text-section-title font-semibold text-ink">
            {step === "choose" ? "Welcome to LiteratureScout" : "What to set up"}
          </h2>
          <Button variant="icon" aria-label="Close" title="Close: decide later in Settings → General" onClick={close}>
            <X className="size-4" aria-hidden />
          </Button>
        </header>

        {step === "choose" ? (
          <div className="px-5 py-4 space-y-5">
            <p className="text-body text-ink-2 max-w-[60ch]">
              Once a day, LiteratureScout collects the new papers from the journal feeds you choose. Choose what else it should do. You can change this later in
              Settings → General.
            </p>
            <div className="space-y-3">
              <div className="flex items-start justify-between gap-4">
                <div>
                  <div className="text-body font-medium text-ink">Digest</div>
                  <p className="text-label text-muted-foreground max-w-[52ch]">Shortlists the papers from your feeds by how well they fit your interests.</p>
                </div>
                <Switch on={digestOn} onChange={setDigestOn} label="Digest" />
              </div>
              {digestOn ? (
                <div className="ml-3 pl-4 border-l-2 border-rule space-y-1.5">
                  <div className="text-body text-ink">Kind of digest</div>
                  <Segmented value={kind} onChange={setKind} options={KINDS.map(({ value, label }) => ({ value, label }))} label="Kind of digest" />
                  <p className="text-label text-muted-foreground max-w-[56ch]">{chosen.help}</p>
                </div>
              ) : null}
            </div>
            <div className="flex items-start justify-between gap-4">
              <div>
                <div className="text-body font-medium text-ink">Paper notes</div>
                <p className="text-label text-muted-foreground max-w-[52ch]">
                  For each paper you tag in Zotero, a language model writes a note from its PDF, with a summary, an assessment and highlights.
                </p>
              </div>
              <Switch on={notes} onChange={setNotes} label="Paper notes" />
            </div>
          </div>
        ) : (
          <div className="px-5 py-4 space-y-4">
            <p className="text-body text-ink-2 max-w-[60ch]">
              {choiceLine(digest, notes)} The setup steps stay on the Home tab until they are done.
            </p>
            <ol className="space-y-3">
              {steps.map((x, i) => (
                <li key={x.to} className="grid grid-cols-[24px_minmax(0,1fr)] gap-x-2">
                  <span className="size-5 mt-0.5 inline-flex items-center justify-center rounded-full border border-control font-mono text-mono-small text-ink-2 tabular" aria-hidden>
                    {i + 1}
                  </span>
                  <div>
                    <Link to={x.to} onClick={close} className="text-body font-medium">
                      {x.label}
                    </Link>
                    <p className="text-label text-muted-foreground max-w-[60ch]">{x.what}</p>
                  </div>
                </li>
              ))}
            </ol>
          </div>
        )}

        <footer className="flex flex-wrap items-center justify-end gap-2 px-5 py-3 border-t border-border">
          {step === "choose" ? (
            <Button variant="primary" onClick={() => setStep("setup")}>
              Continue
            </Button>
          ) : (
            <>
              <Button variant="text" className="h-control mr-auto" onClick={() => setStep("choose")}>
                Back
              </Button>
              <Button onClick={close}>Close</Button>
              <Button
                variant="primary"
                busy={welcome.isPending}
                onClick={async () => {
                  await save();
                  setGone(true);
                  navigate("/settings/feeds");
                }}
              >
                Start with Feeds
              </Button>
            </>
          )}
        </footer>
      </div>
    </div>
  );
}
