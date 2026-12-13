"use client";

import { useState } from "react";

import { TabBar } from "@/components/tab-bar";
import { DayBrief } from "./day-brief";
import { MarketCommand } from "./market-command";
import { MarketOverview } from "./market-overview";
import { ParticipantsCard } from "./participants-card";

type TabId = "command" | "brief";

const TABS: { id: TabId; label: string }[] = [
  { id: "command", label: "Market Command Center" },
  { id: "brief", label: "Day Brief" },
];

export function DashboardTabs() {
  const [active, setActive] = useState<TabId>("command");
  return (
    <div className="flex w-full flex-col gap-4">
      <TabBar tabs={TABS} active={active} onSelect={setActive} />
      {active === "command" ? (
        <MarketCommand />
      ) : (
        <div className="flex flex-col gap-6">
          <DayBrief />
          <MarketOverview />
          <ParticipantsCard />
        </div>
      )}
    </div>
  );
}
