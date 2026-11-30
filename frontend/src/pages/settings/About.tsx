import { useState } from "react";
import { Working } from "@/components/Working";
import { CollapsibleButton } from "@/components/Collapsible";
import { EmptyState } from "@/components/EmptyState";
import { LogBox } from "@/components/RunLog";
import { Panel, Row } from "@/components/Form";
import { SettingsPage } from "@/components/layout/SectionHeader";
import { StackedRow } from "@/components/settings/SettingsPanel";
import { useAppLog } from "@/lib/jobs";
import { useHealth } from "@/lib/status";

/** Where the source is published. Under the AGPL, a copy someone changes and runs for others must offer
 *  its users the source of that version: they point this at their own repository. */
const SOURCE = "https://github.com/EbiAG/literaturescout";

export default function AboutPage() {
  const health = useHealth();
  const [logOpen, setLogOpen] = useState(false);
  const log = useAppLog(logOpen);
  const h = health.data;
  return (
    <SettingsPage title="About">
      <section className="space-y-3">
      <div className="flex items-center gap-3">
        {/* the app icon: one fixed picture on both themes (white page, ink, blue trail), the same as the desktop shortcut */}
        <img src="/logo-mark-paper.svg" alt="" width={48} height={48} />
        <p className="text-ink">
          <span className="font-medium">
            Literature<span className="font-semibold text-link">Scout</span>
          </span>
          <span className="block text-label text-muted-foreground">
            Fetches your journal feeds every day, shortlists the papers that fit your interests, and writes notes for the papers you tag in Zotero.
          </span>
        </p>
      </div>
      {health.isPending ? (
        <Working>Loading</Working>
      ) : health.isError ? (
        <EmptyState title="Could not load the app status">{(health.error as Error).message}</EmptyState>
      ) : h ? (
          <Panel className="max-w-2xl">
            <Row label="Version" value={h.version} mono />
            <Row label="Source code" value={<a href={SOURCE} target="_blank" rel="noreferrer" className="text-link no-underline hover:underline">{SOURCE.replace("https://", "")}</a>} />
            <Row label="Licence" value={<a href={`${SOURCE}/blob/main/LICENSE`} target="_blank" rel="noreferrer" className="text-link no-underline hover:underline">GNU AGPL 3.0 or later</a>} />
            <Row label="Address" value={`${h.host}:${h.port}`} mono />
            <Row label="Running for" value={uptime(h.uptime_seconds)} />
            {h.config_source ? <StackedRow label="Config file" value={h.config_source} mono /> : <Row label="Config file" value="None: using the defaults" />}
            <StackedRow label="App folder" value={h.app_dir} mono />
            {h.folder && !h.folder_exists ? <Row label="Notes folder" value="Not found" danger /> : null}
            <StackedRow label="App log" value={h.app_log} mono />
          </Panel>
      ) : null}
      </section>
      {h ? (
        <>
          <section className="space-y-2">
          <CollapsibleButton open={logOpen} onToggle={() => setLogOpen((o) => !o)}>
            App log
          </CollapsibleButton>
          {logOpen ? (
            log.isPending ? (
              <Working>Loading</Working>
            ) : log.isError ? (
              <EmptyState title="Could not load the app log">{(log.error as Error).message}</EmptyState>
            ) : log.data && !log.data.exists ? (
              <EmptyState title="No app log yet" />
            ) : log.data ? (
              <LogBox lines={log.data.lines} isError={(ln) => /\bERROR\b|\bWARNING\b|Traceback/.test(ln)} />
            ) : null
          ) : null}
          </section>
        </>
      ) : null}
    </SettingsPage>
  );
}

function uptime(s: number): string {
  if (s < 120) return `${s} s`;
  const m = Math.floor(s / 60);
  if (m < 120) return `${m} min`;
  const hrs = Math.floor(m / 60);
  if (hrs < 48) return `${hrs} h ${m % 60} min`;
  return `${Math.floor(hrs / 24)} days ${hrs % 24} h`;
}
