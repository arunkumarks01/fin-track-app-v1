import type { Metadata } from "next";

import { PositionsTabs } from "./positions-tabs";

export const metadata: Metadata = { title: "Positions · FinTrack v2" };

export default async function PositionsPage({
  searchParams,
}: {
  searchParams: Promise<{ tab?: string; symbol?: string }>;
}) {
  const { tab, symbol } = await searchParams;
  return <PositionsTabs initialTab={tab} initialSymbol={symbol} />;
}
