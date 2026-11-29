"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import Link from "next/link";

import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { formatIstDateTime } from "@/lib/format";
import { cn } from "@/lib/utils";

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

type ScanRegime = {
  label: "bull" | "neutral" | "caution" | "bear";
  score: number;
  vix_close_bps: number | null;
  vix_regime: string | null;
  breadth_pct: number | null;
  fii_long_bps: number | null;
  detail: string;
};

type ScanMatch = {
  symbol: string;
  evaluations: { name: string }[];
  score: { total: number; setup_type: string | null; blocked: boolean } | null;
};

type LatestScan = {
  as_of: string;
  provisional: boolean;
  regime: ScanRegime | null;
  matches: ScanMatch[];
  symbols_evaluated: number;
};

// ---------------------------------------------------------------------------
// Fetch helpers
// ---------------------------------------------------------------------------

function ticker(symbol: string) {
  return symbol.includes(":") ? symbol.split(":")[1] : symbol;
}

function parseLatestScan(body: unknown): LatestScan | null {
  if (!body || typeof body !== "object") return null;
  const b = body as Record<string, unknown>;
  const latest = b.latest;
  if (!latest || typeof latest !== "object") return null;
  const r = latest as Record<string, unknown>;
  if (typeof r.as_of !== "string" || !Array.isArray(r.matches)) return null;

  const rawRegime =
    r.regime && typeof r.regime === "object" ? (r.regime as Record<string, unknown>) : null;
  const regime: ScanRegime | null =
    rawRegime && typeof rawRegime.label === "string"
      ? {
          label: rawRegime.label as ScanRegime["label"],
          score: typeof rawRegime.score === "number" ? rawRegime.score : 0,
          vix_close_bps:
            typeof rawRegime.vix_close_bps === "number" ? rawRegime.vix_close_bps : null,
          vix_regime:
            typeof rawRegime.vix_regime === "string" ? rawRegime.vix_regime : null,
          breadth_pct:
            typeof rawRegime.breadth_pct === "number" ? rawRegime.breadth_pct : null,
          fii_long_bps:
            typeof rawRegime.fii_long_bps === "number" ? rawRegime.fii_long_bps : null,
          detail: typeof rawRegime.detail === "string" ? rawRegime.detail : "",
        }
      : null;

  const matches: ScanMatch[] = r.matches.slice(0, 5).map((m: unknown) => {
    const match = m as Record<string, unknown>;
    const rawScore =
      match.score && typeof match.score === "object"
        ? (match.score as Record<string, unknown>)
        : null;
    return {
      symbol: typeof match.symbol === "string" ? match.symbol : "?",
      evaluations: Array.isArray(match.evaluations)
        ? (match.evaluations as { name: string }[]).slice(0, 2)
        : [],
      score: rawScore
        ? {
            total: typeof rawScore.total === "number" ? rawScore.total : 0,
            setup_type:
              typeof rawScore.setup_type === "string" ? rawScore.setup_type : null,
            blocked: rawScore.blocked === true,
          }
        : null,
    };
  });

  return {
    as_of: r.as_of,
    provisional: r.provisional === true,
    regime,
    matches,
    symbols_evaluated:
      typeof r.symbols_evaluated === "number" ? r.symbols_evaluated : 0,
  };
}

// ---------------------------------------------------------------------------
// Sub-components
// ---------------------------------------------------------------------------

const REGIME_BG: Record<string, string> = {
  bull: "bg-gain/10 border-gain/30 text-gain",
  neutral: "bg-muted border-border text-foreground",
  caution: "bg-warn/10 border-warn/30 text-warn",
  bear: "bg-loss/10 border-loss/30 text-loss",
};

const REGIME_LABEL: Record<string, string> = {
  bull: "Bull",
  neutral: "Neutral",
  caution: "Caution",
  bear: "Bear",
};

const VIX_REGIME_COLOR: Record<string, string> = {
  low: "text-gain",
  normal: "text-foreground",
  elevated: "text-warn",
  high: "text-loss",
};

const SETUP_COLORS: Record<string, string> = {
  BREAKOUT: "bg-gain/10 text-gain ring-gain/20",
  PULLBACK: "bg-primary/10 text-primary ring-primary/20",
};

function StatTile({
  label,
  value,
  sub,
  valueClass,
}: {
  label: string;
  value: string;
  sub?: string;
  valueClass?: string;
}) {
  return (
    <div className="flex flex-col gap-0.5">
      <span className="text-xs text-muted-foreground">{label}</span>
      <span className={cn("text-base font-semibold tabular-nums", valueClass)}>{value}</span>
      {sub && <span className="text-xs text-muted-foreground">{sub}</span>}
    </div>
  );
}

function RegimePulse({ regime }: { regime: ScanRegime }) {
  const bg = REGIME_BG[regime.label] ?? REGIME_BG.neutral;
  const vixClass = regime.vix_regime ? (VIX_REGIME_COLOR[regime.vix_regime] ?? "") : "";

  return (
    <div className={cn("flex flex-col gap-4 rounded-xl border p-4", bg)}>
      <div className="flex items-center justify-between gap-2">
        <div>
          <div className="text-xs font-medium uppercase tracking-wide opacity-70">
            Market regime
          </div>
          <div className="text-2xl font-bold">{REGIME_LABEL[regime.label] ?? regime.label}</div>
        </div>
        <div className="text-right text-xs opacity-60">
          score {regime.score > 0 ? `+${regime.score}` : regime.score} / 60
        </div>
      </div>

      <div className="grid grid-cols-3 gap-4 border-t border-current/10 pt-3">
        <StatTile
          label="India VIX"
          value={
            regime.vix_close_bps != null ? (regime.vix_close_bps / 100).toFixed(1) : "—"
          }
          sub={regime.vix_regime ?? undefined}
          valueClass={vixClass}
        />
        <StatTile
          label="Breadth"
          value={regime.breadth_pct != null ? `${regime.breadth_pct}%` : "—"}
          sub="above SMA50"
          valueClass={
            regime.breadth_pct != null
              ? regime.breadth_pct >= 60
                ? "text-gain"
                : regime.breadth_pct <= 40
                  ? "text-loss"
                  : undefined
              : undefined
          }
        />
        <StatTile
          label="FII long"
          value={regime.fii_long_bps != null ? `${(regime.fii_long_bps / 100).toFixed(1)}%` : "—"}
          sub="index futures"
          valueClass={
            regime.fii_long_bps != null
              ? regime.fii_long_bps >= 5500
                ? "text-gain"
                : regime.fii_long_bps <= 4500
                  ? "text-loss"
                  : undefined
              : undefined
          }
        />
      </div>
    </div>
  );
}

function CandidateRow({ match }: { match: ScanMatch }) {
  const scoreTotal = match.score?.total ?? null;
  const setupType = match.score?.setup_type;
  const scoreColor =
    scoreTotal != null
      ? scoreTotal >= 60
        ? "bg-gain/15 text-gain ring-gain/30"
        : scoreTotal >= 35
          ? "bg-warn/15 text-warn ring-warn/30"
          : "bg-muted text-muted-foreground ring-border"
      : "";
  const strategies = match.evaluations.map((e) => e.name);

  return (
    <Link
      href={`/candidates?symbol=${encodeURIComponent(match.symbol)}`}
      className="flex items-center gap-3 rounded-lg px-3 py-2.5 hover:bg-muted/60 transition-colors"
    >
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2">
          <span className="text-sm font-semibold">{ticker(match.symbol)}</span>
          {setupType && setupType !== "NONE" && (
            <span
              className={cn(
                "rounded px-1.5 py-0.5 text-[10px] font-medium ring-1",
                SETUP_COLORS[setupType] ?? "bg-muted text-muted-foreground ring-border",
              )}
            >
              {setupType}
            </span>
          )}
        </div>
        <div className="mt-0.5 truncate text-xs text-muted-foreground">
          {strategies.join(" · ") || "—"}
        </div>
      </div>
      {scoreTotal != null && (
        <span
          className={cn(
            "shrink-0 rounded px-1.5 py-0.5 text-xs font-bold tabular-nums ring-1",
            scoreColor,
          )}
        >
          {scoreTotal}
          <span className="ml-0.5 font-normal opacity-60">/100</span>
        </span>
      )}
    </Link>
  );
}

// ---------------------------------------------------------------------------
// Main component
// ---------------------------------------------------------------------------

export function DayBrief() {
  const qc = useQueryClient();

  const scan = useQuery({
    queryKey: ["day-brief-scan"],
    queryFn: async () => {
      const res = await fetch("/api/scoring/scans?mode=swing", { cache: "no-store" });
      if (!res.ok) throw new Error(`scan request failed: HTTP ${res.status}`);
      return parseLatestScan(await res.json());
    },
    refetchInterval: 120_000,
  });

  const trigger = useMutation({
    mutationFn: async () => {
      const res = await fetch("/api/scoring/scan?mode=swing", {
        method: "POST",
        headers: { Authorization: `Bearer ${process.env.NEXT_PUBLIC_API_AUTH_TOKEN ?? ""}` },
      });
      if (!res.ok) throw new Error(`Scan failed: HTTP ${res.status}`);
      return res.json();
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["day-brief-scan"] });
      void qc.invalidateQueries({ queryKey: ["scoring-scans"] });
    },
  });

  const data = scan.data;
  const regime = data?.regime ?? null;
  const hasMatches = (data?.matches.length ?? 0) > 0;

  return (
    <div className="flex flex-col gap-4">
      {/* Header row */}
      <div className="flex items-baseline gap-3">
        <h2 className="text-lg font-semibold">Day brief</h2>
        {data && (
          <span className="text-xs text-muted-foreground">
            {formatIstDateTime(data.as_of)}
            {data.provisional && (
              <span className="ml-1 text-warn">(provisional)</span>
            )}
          </span>
        )}
        <div className="ml-auto flex items-center gap-2">
          {data && (
            <span className="text-xs text-muted-foreground">
              {data.symbols_evaluated} evaluated
            </span>
          )}
          <Button
            variant="outline"
            size="sm"
            onClick={() => trigger.mutate()}
            disabled={trigger.isPending}
            className="h-7 gap-1.5 text-xs"
          >
            <RefreshCw
              aria-hidden
              className={cn("size-3", trigger.isPending && "animate-spin")}
            />
            {trigger.isPending ? "Scanning…" : "Run scan"}
          </Button>
        </div>
      </div>

      {/* Error */}
      {scan.error && (
        <p className="text-sm text-loss">
          ✕ {scan.error instanceof Error ? scan.error.message : "Could not load scan."}
        </p>
      )}
      {trigger.error && (
        <p className="text-sm text-loss">
          ✕ {trigger.error instanceof Error ? trigger.error.message : "Scan failed."}
        </p>
      )}

      {/* Loading skeleton */}
      {scan.isPending && (
        <div className="grid gap-4 lg:grid-cols-[1fr_1.5fr]">
          <Skeleton className="h-44 rounded-xl" />
          <Skeleton className="h-44 rounded-xl" />
        </div>
      )}

      {/* No scan yet */}
      {!scan.isPending && !scan.error && !data && (
        <p className="text-sm text-muted-foreground">
          No scan yet — click &ldquo;Run scan&rdquo; to generate today&apos;s brief.
        </p>
      )}

      {/* Content: regime + candidates side by side on large screens */}
      {data && (
        <div className="grid gap-4 lg:grid-cols-[1fr_1.5fr]">
          {/* Regime pulse */}
          {regime ? (
            <RegimePulse regime={regime} />
          ) : (
            <div className="flex items-center justify-center rounded-xl border bg-muted/40 p-4 text-sm text-muted-foreground">
              Regime data unavailable
            </div>
          )}

          {/* Top candidates */}
          <div className="rounded-xl border bg-card">
            <div className="flex items-center justify-between border-b px-4 py-2.5">
              <span className="text-sm font-medium">Top candidates</span>
              <Link
                href="/candidates"
                className="text-xs text-primary hover:underline"
              >
                View all →
              </Link>
            </div>
            {hasMatches ? (
              <div className="divide-y">
                {data.matches.map((m) => (
                  <CandidateRow key={m.symbol} match={m} />
                ))}
              </div>
            ) : (
              <p className="px-4 py-6 text-sm text-muted-foreground">
                No matches in this scan.
              </p>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
