import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

export type FreshnessState = "live" | "current" | "provisional" | "stale" | "unavailable";

const CONFIG: Record<FreshnessState, { label: string; className: string }> = {
  live: { label: "● live", className: "bg-gain/10 text-gain" },
  current: { label: "current", className: "bg-muted text-muted-foreground" },
  provisional: { label: "– provisional", className: "bg-warn/10 text-warn" },
  stale: { label: "▼ stale", className: "bg-warn/10 text-warn" },
  unavailable: { label: "unavailable", className: "bg-destructive/10 text-destructive" },
};

/** One shared way to show data freshness/staleness, so every page expresses it the same way. */
export function FreshnessChip({
  state,
  detail,
  className,
}: {
  state: FreshnessState;
  detail?: string;
  className?: string;
}) {
  const cfg = CONFIG[state];
  return (
    <Badge
      variant="outline"
      title={detail}
      className={cn("border-transparent", cfg.className, className)}
    >
      {cfg.label}
    </Badge>
  );
}
