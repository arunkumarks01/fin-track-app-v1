import { DashboardTabs } from "./dashboard-tabs";

export default function Home() {
  return (
    <div className="flex w-full flex-col gap-6 p-4 sm:p-6">
      <div>
        <h1 className="text-2xl font-semibold">Dashboard</h1>
        <p className="text-muted-foreground">
          Research and paper trading workspace. Data coverage and trading features are still being
          verified.
        </p>
      </div>
      <DashboardTabs />
    </div>
  );
}
