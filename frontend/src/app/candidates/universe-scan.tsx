"use client";

import { useQuery } from "@tanstack/react-query";
import { ChevronDown, ChevronUp, Layers } from "lucide-react";
import { useState } from "react";

import { formatIstDateTime } from "@/lib/format";
import { type CandidateMode } from "@/lib/scoring";

type ScanMatch = {
  symbol: string;
  strategies: string[];
  score: number | null;
  kind: "equity" | "index";
};

function ScorePill({ score }: { score: number }) {
  const color =
    score >= 60
      ? "bg-gain/15 text-gain ring-gain/30"
      : score >= 35
        ? "bg-warn/15 text-warn ring-warn/30"
        : "bg-muted text-muted-foreground ring-border";
  return (
    <span
      className={`shrink-0 rounded px-1.5 py-0.5 text-xs font-bold tabular-nums ring-1 ${color}`}
    >
      {score}
      <span className="ml-0.5 font-normal opacity-60">/100</span>
    </span>
  );
}

type ScanRegime = {
  label: "bull" | "neutral" | "caution" | "bear";
  detail: string;
};

type SavedScan = {
  asOf: string;
  evaluated: number;
  provisional: boolean;
  unavailable: string[];
  matches: ScanMatch[];
  regime: ScanRegime | null;
};

function parseHistory(value: unknown): SavedScan[] {
  if (
    !value ||
    typeof value !== "object" ||
    !("history" in value) ||
    !Array.isArray(value.history)
  ) {
    throw new Error("The backend does not yet support saved scan history.");
  }
  return value.history.map((item: unknown) => {
    if (!item || typeof item !== "object") throw new Error("Invalid scan report.");
    const report = item as Record<string, unknown>;
    if (
      typeof report.as_of !== "string" ||
      !Number.isFinite(Date.parse(report.as_of)) ||
      typeof report.symbols_evaluated !== "number" ||
      !Number.isInteger(report.symbols_evaluated) ||
      report.symbols_evaluated < 0 ||
      !Array.isArray(report.symbols_unavailable) ||
      !report.symbols_unavailable.every((s: unknown) => typeof s === "string") ||
      !Array.isArray(report.matches)
    )
      throw new Error("Invalid scan report.");
    const matches = report.matches.map((value: unknown) => {
      if (!value || typeof value !== "object") throw new Error("Invalid scan match.");
      const match = value as Record<string, unknown>;
      if (typeof match.symbol !== "string" || !Array.isArray(match.evaluations))
        throw new Error("Invalid scan match.");
      const strategies = match.evaluations.map((entry: unknown) => {
        if (
          !entry ||
          typeof entry !== "object" ||
          !("name" in entry) ||
          typeof entry.name !== "string"
        )
          throw new Error("Invalid scan strategy.");
        return entry.name;
      });
      const rawScore =
        "score" in match && match.score != null && typeof match.score === "object"
          ? (match.score as Record<string, unknown>).total
          : null;
      const score = typeof rawScore === "number" ? rawScore : null;
      const kind =
        "kind" in match && (match.kind === "equity" || match.kind === "index")
          ? match.kind
          : "equity";
      return { symbol: match.symbol, strategies, score, kind: kind as "equity" | "index" };
    });
    const rawRegime =
      "regime" in report && report.regime && typeof report.regime === "object"
        ? (report.regime as Record<string, unknown>)
        : null;
    const regime: ScanRegime | null =
      rawRegime && typeof rawRegime.label === "string"
        ? {
            label: rawRegime.label as ScanRegime["label"],
            detail: typeof rawRegime.detail === "string" ? rawRegime.detail : "",
          }
        : null;
    return {
      asOf: report.as_of,
      evaluated: report.symbols_evaluated,
      provisional: report.provisional === true,
      unavailable: report.symbols_unavailable as string[],
      matches,
      regime,
    };
  });
}

function ticker(symbol: string) {
  return symbol.includes(":") ? symbol.split(":")[1] : symbol;
}

export function UniverseScan({
  selectedSymbol,
  onSelect,
}: {
  selectedSymbol: string;
  onSelect: (symbol: string, mode: CandidateMode) => void;
}) {
  const [mode, setMode] = useState<CandidateMode>("swing");
  const [scanIndex, setScanIndex] = useState(0);
  const [expanded, setExpanded] = useState(false);

  const history = useQuery({
    queryKey: ["scoring-scans", mode],
    queryFn: async () => {
      const response = await fetch(`/api/scoring/scans?mode=${mode}`, { cache: "no-store" });
      if (!response.ok) throw new Error(`Could not load saved scans (${response.status}).`);
      return parseHistory(await response.json());
    },
    refetchInterval: 60_000,
  });

  const reports = history.data ?? [];
  const report = reports[scanIndex] ?? reports[0];
  const count = report?.matches.length ?? 0;
  const scanLabel = report
    ? `${formatIstDateTime(report.asOf)}${report.provisional ? " (provisional)" : ""}`
    : "—";
  const regimeColors: Record<string, string> = {
    bull: "bg-gain/15 text-gain",
    neutral: "bg-muted text-muted-foreground",
    caution: "bg-warn/15 text-warn",
    bear: "bg-loss/15 text-loss",
  };

  return (
    <div className="rounded-xl border bg-card">
      {/* Header */}
      <div className="flex items-center gap-2 border-b px-3 py-2.5">
        <Layers aria-hidden className="size-4 shrink-0 text-muted-foreground" />
        <span className="flex-1 text-sm font-semibold">Scan results</span>
        <select
          value={mode}
          onChange={(e) => {
            setMode(e.target.value as CandidateMode);
            setScanIndex(0);
          }}
          className="h-7 rounded-md border bg-background px-2 text-xs"
          aria-label="Timeframe"
        >
          <option value="swing">Swing</option>
          <option value="intraday">Intraday</option>
        </select>
      </div>

      {/* Scan time picker */}
      {reports.length > 0 && (
        <div className="border-b px-3 py-2">
          <select
            value={scanIndex}
            onChange={(e) => setScanIndex(Number(e.target.value))}
            className="h-7 w-full rounded-md border bg-background px-2 text-xs"
            aria-label="Scan time"
          >
            {reports.map((item, i) => (
              <option key={item.asOf} value={i}>
                {formatIstDateTime(item.asOf)}
              </option>
            ))}
          </select>
        </div>
      )}

      {/* Loading / error */}
      {history.isPending && (
        <p className="px-3 py-4 text-xs text-muted-foreground">Loading scan…</p>
      )}
      {history.error && <p className="px-3 py-4 text-xs text-loss">{history.error.message}</p>}
      {!history.isPending && !history.error && reports.length === 0 && (
        <p className="px-3 py-4 text-xs text-muted-foreground">No scans yet.</p>
      )}

      {/* Regime badge (when available) */}
      {report?.regime && (
        <div className="border-b px-3 py-1.5">
          <span
            className={`inline-block rounded px-2 py-0.5 text-xs font-medium ${regimeColors[report.regime.label] ?? regimeColors.neutral}`}
            title={report.regime.detail}
          >
            {report.regime.label} market
          </span>
        </div>
      )}

      {/* Summary row (mobile toggle) */}
      {report && (
        <>
          <button
            type="button"
            onClick={() => setExpanded((v) => !v)}
            className="flex w-full items-center justify-between px-3 py-2 text-left lg:hidden"
          >
            <span className="text-xs text-muted-foreground">
              <span className="font-medium text-foreground">{count}</span> matches · {scanLabel}
            </span>
            {expanded ? (
              <ChevronUp aria-hidden className="size-4 text-muted-foreground" />
            ) : (
              <ChevronDown aria-hidden className="size-4 text-muted-foreground" />
            )}
          </button>

          {/* Match list */}
          <ul
            className={`divide-y ${expanded ? "block" : "hidden"} lg:block`}
            aria-label="Matching stocks"
          >
            {report.matches.length === 0 ? (
              <li className="px-3 py-4 text-xs text-muted-foreground">No matches in this scan.</li>
            ) : (
              report.matches.map((match) => {
                const isSelected = match.symbol === selectedSymbol;
                return (
                  <li key={match.symbol}>
                    <button
                      type="button"
                      onClick={() => {
                        onSelect(match.symbol, mode);
                        setExpanded(false);
                      }}
                      aria-pressed={isSelected}
                      className="flex w-full flex-col gap-1 border-l-2 border-transparent px-3 py-2.5 text-left hover:bg-muted/60 aria-pressed:border-primary aria-pressed:bg-primary/8"
                    >
                      <span className="flex items-center justify-between gap-2">
                        <span className="flex items-center gap-1.5">
                          <span className="text-sm font-semibold">{ticker(match.symbol)}</span>
                          {match.kind === "index" && (
                            <span className="rounded bg-primary/10 px-1 py-0.5 text-[10px] font-medium text-primary">
                              INDEX
                            </span>
                          )}
                        </span>
                        {match.score !== null && <ScorePill score={match.score} />}
                      </span>
                      {match.score !== null && (
                        <span className="block h-1 w-full overflow-hidden rounded-full bg-muted">
                          <span
                            className={`block h-full rounded-full transition-all ${
                              match.score >= 60
                                ? "bg-gain"
                                : match.score >= 35
                                  ? "bg-warn"
                                  : "bg-muted-foreground/40"
                            }`}
                            style={{ width: `${match.score}%` }}
                          />
                        </span>
                      )}
                      <span className="line-clamp-1 text-xs text-muted-foreground">
                        {match.strategies.join(" · ")}
                      </span>
                    </button>
                  </li>
                );
              })
            )}
          </ul>

          {/* Footer */}
          <p className="hidden border-t px-3 py-2 text-xs text-muted-foreground lg:block">
            {count} {count === 1 ? "match" : "matches"} · {report.evaluated} evaluated
          </p>
        </>
      )}
    </div>
  );
}
