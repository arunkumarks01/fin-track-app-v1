import type { Metadata } from "next";
import { BacktestReport } from "./report";

export const metadata: Metadata = { title: "Backtest report · FinTrack" };

export default function ReportPage() {
  return <BacktestReport />;
}
