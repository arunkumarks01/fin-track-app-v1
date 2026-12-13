"use client";

import { useState } from "react";

import { TabBar } from "@/components/tab-bar";
import { BacktestReport } from "./report/report";
import { BacktestResults } from "./results";
import { EventStudyExplorer } from "./overnight-study";

type TabId = "studies" | "report";

const TABS: { id: TabId; label: string }[] = [
  { id: "studies", label: "Studies" },
  { id: "report", label: "Report" },
];

function isTabId(value: string | undefined): value is TabId {
  return TABS.some((t) => t.id === value);
}

export function BacktestTabs({ initialTab }: { initialTab?: string }) {
  const [active, setActive] = useState<TabId>(isTabId(initialTab) ? initialTab : "studies");
  return (
    <div className="flex w-full flex-col gap-4 p-4 sm:p-6">
      <div>
        <h1 className="text-2xl font-semibold">Backtest</h1>
        <p className="text-muted-foreground">
          Event studies and strategy backtests over the same shared, versioned rules the scanner and
          paper trading use.
        </p>
      </div>
      <TabBar tabs={TABS} active={active} onSelect={setActive} />
      {active === "studies" ? (
        <div className="flex flex-col gap-4">
          <EventStudyExplorer />
          <BacktestResults />
        </div>
      ) : (
        <BacktestReport />
      )}
    </div>
  );
}
