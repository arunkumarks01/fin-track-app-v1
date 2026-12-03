"use client";

import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { AnalysisChart } from "./analysis-chart";
import { formatRupees, formatIstDateTime } from "@/lib/format";
import {
  analyze,
  fetchAnalysis,
  fetchAnalysisHistory,
  fetchAnalysisSymbols,
  isMarketWindow,
  type Analysis,
  type AnalysisMode,
} from "@/lib/market-analysis";

export function AnalysisWorkspace() {
  const client = useQueryClient();
  const [symbol, setSymbol] = useState("NSE:NIFTY BANK");
  const [mode, setMode] = useState<AnalysisMode>("intraday");
  const [token, setToken] = useState("");
  const [auto, setAuto] = useState(false);
  const [view, setView] = useState<"overview" | "strategies" | "details">("overview");
  const [report, setReport] = useState<Analysis | null>(null);
  const [error, setError] = useState<string | null>(null);
  const symbols = useQuery({
    queryKey: ["analysis-symbols", symbol],
    queryFn: () => fetchAnalysisSymbols(symbol),
    staleTime: 300000,
  });
  const history = useQuery({
    queryKey: ["analysis-history", symbol, mode],
    queryFn: () => fetchAnalysisHistory(symbol, mode),
    retry: false,
  });
  const mutation = useMutation({
    mutationFn: () =>
      analyze(
        {
          symbol: symbol.trim().toUpperCase(),
          mode,
        },
        token,
      ),
    onSuccess: (data) => {
      setReport(data);
      setError(null);
      void client.invalidateQueries({ queryKey: ["analysis-history", symbol, mode] });
    },
    onError: (e: Error) => setError(e.message),
  });
  const { mutate, isPending } = mutation;
  useEffect(() => {
    if (!auto || !token.trim()) return;
    const timer = setInterval(
      () => {
        if (!document.hidden && isMarketWindow(new Date()) && !isPending) mutate();
      },
      (report?.refreshSeconds ?? 60) * 1000,
    );
    return () => clearInterval(timer);
  }, [auto, token, report?.refreshSeconds, isPending, mutate]);
  const reset = () => {
    setReport(null);
    setError(null);
    setAuto(false);
  };
  const field = "h-9 rounded-md border border-input bg-background px-3 text-sm";
  return (
    <div className="mx-auto flex w-full max-w-[1600px] flex-col gap-4 p-4 sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Market analysis</h1>
          <p className="mt-1 max-w-2xl text-sm text-muted-foreground">
            Understand one instrument, even when no trading strategy matches.
          </p>
        </div>
        <Badge variant="outline">Market analysis</Badge>
      </div>
      <form
        className="space-y-4 rounded-xl border bg-card p-4"
        onSubmit={(e) => {
          e.preventDefault();
          mutate();
        }}
      >
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          <label className="space-y-1 text-sm">
            <span>Instrument</span>
            <Input
              list="analysis-symbols"
              disabled={isPending}
              value={symbol}
              onChange={(e) => {
                reset();
                setSymbol(e.target.value);
              }}
              placeholder="NSE:RELIANCE"
            />
            <datalist id="analysis-symbols">
              {symbols.data?.map((s) => (
                <option key={s.symbol} value={s.symbol}>
                  {s.kind}
                </option>
              ))}
            </datalist>
          </label>
          <label className="flex flex-col gap-1 text-sm">
            Mode
            <select
              className={field}
              value={mode}
              disabled={isPending}
              onChange={(e) => {
                reset();
                setMode(e.target.value as AnalysisMode);
              }}
            >
              <option value="intraday">Intraday · 5 minute</option>
              <option value="swing">Swing · daily</option>
              <option value="positional">Positional · weekly</option>
            </select>
          </label>
          <label className="space-y-1 text-sm">
            <span>Admin API token</span>
            <Input
              type="password"
              disabled={isPending}
              autoComplete="off"
              value={token}
              onChange={(e) => setToken(e.target.value)}
              placeholder="Required to save analysis"
            />
          </label>
        </div>
        <div className="flex flex-wrap items-center gap-4">
          <Button type="submit" disabled={isPending || !token.trim() || !symbol.trim()}>
            {isPending ? "Analyzing…" : "Analyze and save"}
          </Button>
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={auto}
              disabled={!token.trim()}
              onChange={(e) => setAuto(e.target.checked)}
            />
            60-second auto-refresh
          </label>
          {token && (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={() => {
                setToken("");
                setAuto(false);
              }}
            >
              Clear token
            </Button>
          )}
        </div>
        <p className="text-xs text-muted-foreground">
          Token stays on this page. Auto-refresh runs only while visible during regular market
          hours; special sessions require manual refresh.
        </p>
      </form>
      {error && (
        <p role="alert" className="rounded-lg border border-loss/40 p-3 text-sm text-loss">
          {error}
        </p>
      )}
      {!report && (
        <div className="rounded-xl border border-dashed p-8 text-sm text-muted-foreground">
          Choose a stock or index and analyze it. The result starts with what the data says, what
          needs confirmation, and any missing information.
        </div>
      )}
      {report && (
        <>
          <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1.5fr)_minmax(300px,0.8fr)]">
            <div className="space-y-4">
              <section
                aria-label="Market summary"
                className="space-y-3 rounded-xl border-l-4 border-l-primary bg-card p-5"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-sm text-muted-foreground">
                    {report.symbol} · {formatIstDateTime(report.asOf)}
                  </p>
                  <Badge variant="outline">{report.freshness.replaceAll("_", " ")}</Badge>
                </div>
                <h2 className="text-xl font-semibold">{report.headline}</h2>
                <p className="max-w-3xl text-sm">{report.nextStep}</p>
                {report.price !== null && (
                  <p className="text-lg tabular-nums">
                    {formatRupees(report.price)}{" "}
                    <span className="text-xs text-muted-foreground">{report.priceBasis}</span>
                  </p>
                )}
                {report.evidence.map((e) => (
                  <p key={e} className="text-sm text-muted-foreground">
                    {e}
                  </p>
                ))}
                <p className="text-xs text-muted-foreground">
                  Saved analysis #{report.id} ·{" "}
                  {report.derivativesAvailable
                    ? "Derivative contracts found"
                    : "No derivative contracts found; price analysis still available"}
                </p>
              </section>
              <AnalysisChart report={report} />
            </div>
            <div className="space-y-4 rounded-xl border bg-card p-4">
              <nav aria-label="Analysis sections" className="flex gap-1 overflow-x-auto border-b">
                {(
                  [
                    ["overview", "Overview"],
                    ["strategies", "Strategies"],
                    ["details", "Details"],
                  ] as const
                ).map(([key, label]) => (
                  <button
                    key={key}
                    type="button"
                    aria-pressed={view === key}
                    onClick={() => setView(key)}
                    className={`whitespace-nowrap border-b-2 px-4 py-2 text-sm font-medium ${view === key ? "border-primary text-foreground" : "border-transparent text-muted-foreground hover:text-foreground"}`}
                  >
                    {label}
                  </button>
                ))}
              </nav>
              {view === "overview" && report.agreement && (
                <section className="space-y-2" aria-label="Timeframe comparison">
                  <h2 className="font-medium">Timeframe comparison: {report.agreement}</h2>
                  <div className="flex flex-wrap gap-4 text-sm">
                    {report.timeframes.map((t) => (
                      <p key={t.interval}>
                        {t.interval}: <strong>{t.direction}</strong>{" "}
                        {t.latestClosedAt !== null && (
                          <span className="text-muted-foreground">
                            (last candle{" "}
                            {formatIstDateTime(new Date(t.latestClosedAt * 1000).toISOString())})
                          </span>
                        )}
                      </p>
                    ))}
                  </div>
                  <p className="text-xs text-muted-foreground">
                    Based on usable closed candles. Daily and weekly candles are included only after
                    finalization.
                  </p>
                </section>
              )}
              {view === "overview" && (report.structureReason || report.volumeReason) && (
                <section className="space-y-2" aria-label="Market structure and volume">
                  <h2 className="font-medium">Structure and volume</h2>
                  {report.levels.map((l) => (
                    <p key={l.kind} className="text-sm">
                      Confirmed {l.kind}: {formatRupees(l.price)}
                    </p>
                  ))}
                  {report.events.map((event) => (
                    <p key={`${event.type}-${event.price}`} className="text-sm">
                      Closed-candle {event.type} at {formatRupees(event.price)} ·{" "}
                      {formatIstDateTime(new Date(event.at * 1000).toISOString())}
                    </p>
                  ))}
                  {report.vwap !== null && (
                    <p className="text-sm">
                      Approximate session VWAP: {formatRupees(Math.round(report.vwap))}
                    </p>
                  )}
                  {report.relativeVolume !== null && (
                    <p className="text-sm">
                      Volume versus comparable sessions at this time:{" "}
                      {report.relativeVolume.toFixed(2)}×
                    </p>
                  )}
                  {report.consolidation && (
                    <p className="text-sm">
                      Consolidation: {report.consolidation.replaceAll("_", " ")}
                    </p>
                  )}
                  {[report.structureReason, report.volumeReason].filter(Boolean).map((s) => (
                    <p key={s} className="text-xs text-muted-foreground">
                      {s}
                    </p>
                  ))}
                </section>
              )}
              {view === "strategies" && report.strategies.length > 0 && (
                <section className="space-y-3 border-t pt-5" aria-label="Daily strategy signals">
                  <h2 className="font-medium">Daily strategy signals</h2>
                  <p className="text-xs text-muted-foreground">
                    {report.strategyDate !== null
                      ? `Last finalized candle: ${formatIstDateTime(new Date(report.strategyDate * 1000).toISOString())}. `
                      : ""}
                    {report.strategyReason}
                  </p>
                  {report.strategies.map((strategy) => (
                    <details key={strategy.id} className="rounded-lg border p-3 text-sm">
                      <summary className="cursor-pointer">
                        {strategy.name}: <strong>{strategy.status.replaceAll("_", " ")}</strong>
                      </summary>
                      <ul className="mt-2 space-y-1 text-muted-foreground">
                        {strategy.evidence.map((e, i) => (
                          <li key={`${e.label}-${i}`}>
                            {e.label}: {e.result}
                          </li>
                        ))}
                      </ul>
                    </details>
                  ))}
                </section>
              )}
              {view === "strategies" && report.strategies.length === 0 && (
                <p className="text-sm text-muted-foreground">
                  Strategy signals are unavailable for this saved analysis.
                </p>
              )}
              {view === "details" && (
                <>
                  <details className="rounded-xl border p-4" open={report.status !== "ok"}>
                    <summary className="cursor-pointer font-medium">
                      Data quality and limitations
                    </summary>
                    <ul className="mt-3 list-disc space-y-2 pl-5 text-sm text-muted-foreground">
                      {report.limitations.map((s) => (
                        <li key={s}>{s}</li>
                      ))}
                    </ul>
                  </details>
                  <details className="rounded-xl border p-4">
                    <summary className="cursor-pointer font-medium">
                      Closed-candle technical readings
                    </summary>
                    <div className="mt-4 grid gap-3 sm:grid-cols-3">
                      {[
                        "rsi_pct",
                        "atr_paisa",
                        "adx",
                        "ema_20_paisa",
                        "ema_50_paisa",
                        "volume_sma",
                      ].map((k) => (
                        <div key={k}>
                          <p className="text-xs text-muted-foreground">{k.replaceAll("_", " ")}</p>
                          <p className="tabular-nums">
                            {report.values[k] == null
                              ? "Unavailable"
                              : k.endsWith("_paisa")
                                ? formatRupees(Math.round(report.values[k]!))
                                : report.values[k]!.toFixed(2)}
                          </p>
                        </div>
                      ))}
                    </div>
                  </details>
                  <details className="rounded-xl border p-4">
                    <summary className="cursor-pointer font-medium">Analysis coverage</summary>
                    <ul className="mt-3 space-y-2 text-sm text-muted-foreground">
                      {report.sections.map((s) => (
                        <li key={s.name}>{s.reason}</li>
                      ))}
                    </ul>
                  </details>
                </>
              )}
            </div>
          </div>
        </>
      )}
      {(!report || view === "details") && (
        <section className="space-y-3 border-t pt-5">
          <h2 className="font-medium">Saved analyses</h2>
          {history.error && <p className="text-sm text-loss">Could not load saved analyses.</p>}
          {!history.data?.length && (
            <p className="text-sm text-muted-foreground">
              No saved analyses for this instrument and mode yet.
            </p>
          )}
          <div className="divide-y">
            {history.data?.map((item) => (
              <button
                type="button"
                key={item.id}
                className="flex w-full flex-wrap justify-between gap-2 py-3 text-left text-sm hover:text-primary focus-visible:outline-2 focus-visible:outline-ring"
                onClick={() => {
                  setAuto(false);
                  void fetchAnalysis(item.id)
                    .then(setReport)
                    .catch((e: Error) => setError(e.message));
                }}
              >
                <span>{item.headline}</span>
                <span className="text-muted-foreground">
                  {formatIstDateTime(item.asOf)} · #{item.id}
                </span>
              </button>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
