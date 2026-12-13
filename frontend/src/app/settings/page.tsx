import type { Metadata } from "next";

import { SettingsTabs } from "./settings-tabs";

export const metadata: Metadata = { title: "Settings · FinTrack v2" };

export default async function SettingsPage({
  searchParams,
}: {
  searchParams: Promise<{ tab?: string }>;
}) {
  const { tab } = await searchParams;
  return <SettingsTabs initialTab={tab} />;
}
