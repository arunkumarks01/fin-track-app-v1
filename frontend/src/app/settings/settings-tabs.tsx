"use client";

import type { ReactNode } from "react";
import { useState } from "react";

import { TabBar } from "@/components/tab-bar";
import { HealthPanel } from "../health-panel";
import { IngestPanel } from "../ingest-panel";
import { AdjustmentsPanel } from "./adjustments-panel";
import { BacktestPanel } from "./backtest-panel";
import { IntradayPanel } from "./intraday-panel";
import { FoPanel } from "./fo-panel";
import { JobsPanel, QualityPanel } from "./jobs-panel";
import { KitePanel } from "./kite-panel";
import { ReferencePanel } from "./reference-panel";
import { ReviewWorkspace } from "./participant-review-panel";
import { TicksPanel } from "./ticks-panel";
import { TelegramPanel } from "./telegram-panel";

type TabId = "overview" | "notifications" | "pipeline" | "adjustments" | "backtest";

const TABS: { id: TabId; label: string }[] = [
  { id: "overview", label: "Overview" },
  { id: "notifications", label: "Notifications" },
  { id: "pipeline", label: "Data pipeline" },
  { id: "adjustments", label: "Adjustments" },
  { id: "backtest", label: "Backtest runner" },
];

function isTabId(value: string | undefined): value is TabId {
  return TABS.some((t) => t.id === value);
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section
      aria-label={title}
      className="rounded-xl border bg-card p-4 text-card-foreground shadow-xs"
    >
      <h2 className="mb-3 text-base font-medium">{title}</h2>
      {children}
    </section>
  );
}

// Data pipeline's panels are mostly used one at a time during setup/debugging; collapsed by
// default (except the one most commonly needed first) keeps the tab scannable.
function CollapsibleSection({
  title,
  defaultOpen = false,
  children,
}: {
  title: string;
  defaultOpen?: boolean;
  children: ReactNode;
}) {
  return (
    <details
      className="rounded-xl border bg-card p-4 text-card-foreground shadow-xs"
      open={defaultOpen}
    >
      <summary className="cursor-pointer text-base font-medium">{title}</summary>
      <div className="mt-3">{children}</div>
    </details>
  );
}

export function SettingsTabs({ initialTab }: { initialTab?: string }) {
  const [active, setActive] = useState<TabId>(isTabId(initialTab) ? initialTab : "overview");

  return (
    <div className="flex w-full flex-col gap-6 p-4 sm:p-6">
      <div>
        <h1 className="text-2xl font-semibold">Settings</h1>
        <p className="text-muted-foreground">
          System health, Kite session, notifications, the data pipeline and admin-only controls. Job
          controls require the Admin API token.
        </p>
      </div>
      <TabBar tabs={TABS} active={active} onSelect={setActive} />

      {active === "overview" && (
        <div className="grid gap-6 md:grid-cols-2">
          <Section title="Kite session">
            <KitePanel />
          </Section>
          <Section title="System">
            <HealthPanel />
          </Section>
        </div>
      )}

      {active === "notifications" && (
        <Section title="Telegram notifications">
          <TelegramPanel />
        </Section>
      )}

      {active === "pipeline" && (
        <div className="flex flex-col gap-6">
          <CollapsibleSection title="Jobs" defaultOpen>
            <JobsPanel />
          </CollapsibleSection>
          <div className="grid gap-6 md:grid-cols-2">
            <CollapsibleSection title="Daily bars">
              <IngestPanel />
            </CollapsibleSection>
            <CollapsibleSection title="1-minute bars">
              <IntradayPanel />
            </CollapsibleSection>
          </div>
          <CollapsibleSection title="Reference data">
            <ReferencePanel />
          </CollapsibleSection>
          <CollapsibleSection title="Futures & options history (slice 1f)">
            <FoPanel />
          </CollapsibleSection>
          <CollapsibleSection title="Live ticks and option chains (slice 1d)">
            <TicksPanel />
          </CollapsibleSection>
          <CollapsibleSection title="Data quality">
            <QualityPanel />
          </CollapsibleSection>
          <CollapsibleSection title="NSE participant data review">
            <ReviewWorkspace />
          </CollapsibleSection>
        </div>
      )}

      {active === "adjustments" && (
        <Section title="Corporate actions & adjustments (measured against NSE official)">
          <AdjustmentsPanel />
        </Section>
      )}

      {active === "backtest" && (
        <Section title="Backtest runner">
          <BacktestPanel />
        </Section>
      )}
    </div>
  );
}
