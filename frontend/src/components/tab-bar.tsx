"use client";

import { cn } from "@/lib/utils";

/** The underline-style tab switcher shared by every tabbed page (Positions, Backtest,
 * Settings). Generic over the tab id so each page keeps its own string-literal union. */
export function TabBar<T extends string>({
  tabs,
  active,
  onSelect,
  counts,
}: {
  tabs: { id: T; label: string }[];
  active: T;
  onSelect: (t: T) => void;
  counts?: Partial<Record<T, number>>;
}) {
  return (
    <div className="flex gap-1 overflow-x-auto border-b pb-0">
      {tabs.map(({ id, label }) => {
        const count = counts?.[id];
        return (
          <button
            key={id}
            type="button"
            onClick={() => onSelect(id)}
            className={cn(
              "relative -mb-px flex items-center gap-1.5 border-b-2 px-4 py-2.5 text-sm font-medium whitespace-nowrap transition-colors",
              active === id
                ? "border-primary text-foreground"
                : "border-transparent text-muted-foreground hover:text-foreground",
            )}
          >
            {label}
            {!!count && count > 0 && (
              <span
                className={cn(
                  "rounded-full px-1.5 py-0.5 text-[10px] font-semibold tabular-nums",
                  active === id ? "bg-primary/15 text-primary" : "bg-muted text-muted-foreground",
                )}
              >
                {count}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
}
