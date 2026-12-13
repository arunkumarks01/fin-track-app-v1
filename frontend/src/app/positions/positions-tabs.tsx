"use client";

import { useState } from "react";

import { TabBar } from "@/components/tab-bar";
import { LivePositions } from "./live-positions";
import { PaperWorkspace } from "./paper-workspace";
import { PortfolioAnalysis } from "./portfolio-analysis";

type TabId = "live" | "paper" | "portfolio";

const TABS: { id: TabId; label: string }[] = [
  { id: "live", label: "Live" },
  { id: "paper", label: "Paper" },
  { id: "portfolio", label: "Portfolio analysis" },
];

function isTabId(value: string | undefined): value is TabId {
  return value === "live" || value === "paper" || value === "portfolio";
}

export function PositionsTabs({
  initialTab,
  initialSymbol,
}: {
  initialTab?: string;
  initialSymbol?: string;
}) {
  const [active, setActive] = useState<TabId>(isTabId(initialTab) ? initialTab : "live");

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex flex-col gap-4 p-4 pb-0 sm:p-6 sm:pb-0">
        <div>
          <h1 className="text-2xl font-semibold">Positions</h1>
          <p className="text-muted-foreground">
            What you hold: your real Kite account, the paper-trading sandbox, and manually-tracked
            portfolio analysis — in one place.
          </p>
        </div>
        <TabBar tabs={TABS} active={active} onSelect={setActive} />
      </div>
      <div className="min-h-0 flex-1">
        {active === "live" && (
          <div className="h-full overflow-y-auto p-4 sm:p-6">
            <LivePositions />
          </div>
        )}
        {active === "paper" && (
          <div className="h-full overflow-y-auto p-4 sm:p-6">
            <PaperWorkspace symbol={initialSymbol} />
          </div>
        )}
        {active === "portfolio" && <PortfolioAnalysis />}
      </div>
    </div>
  );
}
