import type { Metadata } from "next";
import { Suspense } from "react";

import { StocksTabs } from "./stocks-tabs";

export const metadata: Metadata = { title: "Stocks · FinTrack v2" };

/** One stock (or index): what FinTrack holds for it (read-only reference), and its technical
 * read (timeframe agreement, structure/volume, daily strategy signals). */
export default function StocksPage() {
  return (
    <div className="flex w-full flex-col gap-4 p-4 sm:p-6">
      <div>
        <h1 className="text-2xl font-semibold">Stocks</h1>
        <p className="text-muted-foreground">
          Search a stock or index in the top bar. Reference data is read-only; the technical report
          additionally supports saving and auto-refreshing an analysis.
        </p>
      </div>
      <Suspense fallback={<p className="text-muted-foreground">Loading…</p>}>
        <StocksTabs />
      </Suspense>
    </div>
  );
}
