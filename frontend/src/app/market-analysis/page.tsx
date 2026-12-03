import type { Metadata } from "next";
import { AnalysisWorkspace } from "./workspace";

export const metadata: Metadata = { title: "Market analysis · FinTrack" };

export default function MarketAnalysisPage() {
  return <AnalysisWorkspace />;
}
