"use client";

import { useState } from "react";
import { useSearchParams } from "next/navigation";

import { TabBar } from "@/components/tab-bar";
import { StockView } from "./stock-view";
import { TechnicalReport } from "./technical-report";

type TabId = "reference" | "technical";

const TABS: { id: TabId; label: string }[] = [
  { id: "reference", label: "Reference" },
  { id: "technical", label: "Technical report" },
];

function isTabId(value: string | null): value is TabId {
  return value === "reference" || value === "technical";
}

export function StocksTabs() {
  const initialTab = useSearchParams().get("tab");
  const [active, setActive] = useState<TabId>(isTabId(initialTab) ? initialTab : "reference");
  return (
    <div className="flex w-full flex-col gap-4">
      <TabBar tabs={TABS} active={active} onSelect={setActive} />
      {active === "reference" ? <StockView /> : <TechnicalReport />}
    </div>
  );
}
