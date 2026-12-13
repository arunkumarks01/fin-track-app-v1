import type { Metadata } from "next";
import { BacktestTabs } from "./backtest-tabs";

export const metadata: Metadata = { title: "Backtest · FinTrack" };

export default async function BacktestPage({
  searchParams,
}: {
  searchParams: Promise<{ tab?: string }>;
}) {
  const { tab } = await searchParams;
  return <BacktestTabs initialTab={tab} />;
}
