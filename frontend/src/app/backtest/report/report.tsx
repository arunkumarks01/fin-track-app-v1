"use client";

import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { backtestSummary, backtestMonthly, type SummaryRow, type MonthlyRow } from "@/lib/backtest";
import { formatPct, formatRupees } from "@/lib/format";

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

const STRATEGY_META: Record<string, string> = {
  year_breakout_long: "Year Breakout",
  ema_golden_cross_long: "EMA Golden Cross",
  rsi_bounce_long: "RSI Bounce",
  bollinger_squeeze_long: "Bollinger Squeeze",
  relative_strength_long: "Relative Strength",
};

const STRATEGIES = Object.keys(STRATEGY_META);

const PAGE_SIZE = 50;

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function fmt(paisa: number | null): string {
  if (paisa == null) return "—";
  return (paisa >= 0 ? "▲ " : "▼ ") + formatRupees(Math.abs(paisa));
}

function fmtPct(v: number | null, digits = 1): string {
  if (v == null) return "—";
  return (v >= 0 ? "▲ " : "▼ ") + formatPct(Math.abs(v), digits);
}

function colorNet(v: number | null) {
  if (v == null) return "text-muted-foreground";
  return v >= 0 ? "text-gain" : "text-loss";
}

// ---------------------------------------------------------------------------
// Strategy summary cards
// ---------------------------------------------------------------------------

function StrategyCards({ rows }: { rows: SummaryRow[] }) {
  return (
    <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-5">
      {STRATEGIES.map((id) => {
        const subset = rows.filter((r) => r.strategyId === id);
        if (!subset.length) {
          return (
            <div key={id} className="rounded-xl border bg-card/40 p-4 space-y-2 opacity-40">
              <p className="text-xs font-semibold text-muted-foreground uppercase tracking-wide">
                {STRATEGY_META[id]}
              </p>
              <p className="text-sm text-muted-foreground">no matches</p>
            </div>
          );
        }
        const profitable = subset.filter((r) => (r.net ?? 0) > 0).length;
        const avgNet = subset.reduce((s, r) => s + (r.net ?? 0), 0) / subset.length;
        const best = subset.reduce((b, r) => ((r.net ?? -Infinity) > (b.net ?? -Infinity) ? r : b));
        const totalNet = subset.reduce((s, r) => s + (r.net ?? 0), 0);
        return (
          <div key={id} className="rounded-xl border bg-card p-4 space-y-2">
            <p className="text-xs font-semibold text-muted-foreground uppercase tracking-wide">
              {STRATEGY_META[id]}
            </p>
            <div className="flex items-baseline gap-1.5">
              <span
                className={`text-xl font-bold tabular-nums ${totalNet >= 0 ? "text-gain" : "text-loss"}`}
              >
                {totalNet >= 0 ? "▲" : "▼"} {formatRupees(Math.abs(totalNet))}
              </span>
              <span className="text-xs text-muted-foreground">total · {subset.length} stocks</span>
            </div>
            <div className="text-xs text-muted-foreground space-y-0.5">
              <div>
                {profitable}/{subset.length} profitable (
                {Math.round((100 * profitable) / subset.length)}%)
              </div>
              <div>avg {fmt(Math.round(avgNet))}</div>
              <div className="text-gain truncate">
                best: {best.symbol.replace("NSE:", "")} {fmt(best.net)}
              </div>
            </div>
          </div>
        );
      })}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Filter bar
// ---------------------------------------------------------------------------

type SortKey = "net" | "netPct" | "trades" | "winPct" | "profitFactor" | "maxDrawdown" | "symbol";
type SortDir = "asc" | "desc";

type Filters = {
  strategies: string[];
  sectors: string[];
  result: "all" | "profit" | "loss";
  minTrades: number;
  sort: SortKey;
  dir: SortDir;
  search: string;
  page: number;
};

function FilterBar({
  f,
  setF,
  total,
  shown,
  allSectors,
}: {
  f: Filters;
  setF: (patch: Partial<Filters>) => void;
  total: number;
  shown: number;
  allSectors: string[];
}) {
  const btnBase = "rounded-md border px-3 py-1 text-sm transition-colors";
  const btnOn = `${btnBase} bg-primary text-primary-foreground border-primary`;
  const btnOff = `${btnBase} bg-background border-border hover:bg-muted`;

  function toggleStrategy(id: string) {
    const next = f.strategies.includes(id)
      ? f.strategies.filter((s) => s !== id)
      : [...f.strategies, id];
    setF({ strategies: next.length === STRATEGIES.length ? [] : next, page: 0 });
  }

  function sortToggle(key: SortKey) {
    if (f.sort === key) setF({ dir: f.dir === "desc" ? "asc" : "desc", page: 0 });
    else setF({ sort: key, dir: "desc", page: 0 });
  }

  const activeStrats = f.strategies.length === 0 ? STRATEGIES : f.strategies;

  return (
    <div className="rounded-xl border bg-card p-4 space-y-3">
      {/* Search + result filter */}
      <div className="flex flex-wrap gap-2 items-center">
        <input
          className="rounded-md border border-border bg-background px-3 py-1.5 text-sm w-48"
          placeholder="Search symbol…"
          value={f.search}
          onChange={(e) => setF({ search: e.target.value.toUpperCase(), page: 0 })}
        />
        <div className="flex gap-1">
          {(["all", "profit", "loss"] as const).map((v) => (
            <button
              key={v}
              onClick={() => setF({ result: v, page: 0 })}
              className={f.result === v ? btnOn : btnOff}
            >
              {v === "all" ? "All" : v === "profit" ? "▲ Profit" : "▼ Loss"}
            </button>
          ))}
        </div>
        <div className="flex items-center gap-1 ml-auto">
          <span className="text-xs text-muted-foreground">Min trades:</span>
          {[0, 3, 5, 10].map((n) => (
            <button
              key={n}
              onClick={() => setF({ minTrades: n, page: 0 })}
              className={f.minTrades === n ? btnOn : btnOff}
            >
              {n === 0 ? "Any" : `${n}+`}
            </button>
          ))}
        </div>
      </div>

      {/* Strategy filter */}
      <div className="flex flex-wrap gap-1.5 items-center">
        <span className="text-xs text-muted-foreground font-medium">Strategy:</span>
        <button
          onClick={() => setF({ strategies: [], page: 0 })}
          className={f.strategies.length === 0 ? btnOn : btnOff}
        >
          All
        </button>
        {STRATEGIES.map((id) => (
          <button
            key={id}
            onClick={() => toggleStrategy(id)}
            className={activeStrats.includes(id) && f.strategies.length > 0 ? btnOn : btnOff}
          >
            {STRATEGY_META[id]}
          </button>
        ))}
      </div>

      {/* Sector filter */}
      {allSectors.length > 0 && (
        <div className="flex flex-wrap gap-1.5 items-center">
          <span className="text-xs text-muted-foreground font-medium">Sector:</span>
          <button
            onClick={() => setF({ sectors: [], page: 0 })}
            className={f.sectors.length === 0 ? btnOn : btnOff}
          >
            All
          </button>
          {allSectors.map((s) => (
            <button
              key={s}
              onClick={() => {
                const next = f.sectors.includes(s)
                  ? f.sectors.filter((x) => x !== s)
                  : [...f.sectors, s];
                setF({ sectors: next, page: 0 });
              }}
              className={f.sectors.includes(s) ? btnOn : btnOff}
            >
              {s}
            </button>
          ))}
        </div>
      )}

      {/* Sort controls */}
      <div className="flex flex-wrap gap-1.5 items-center">
        <span className="text-xs text-muted-foreground font-medium">Sort:</span>
        {(["net", "netPct", "trades", "winPct", "profitFactor", "maxDrawdown"] as SortKey[]).map(
          (key) => {
            const labels: Record<string, string> = {
              net: "Net ₹",
              netPct: "Net %",
              trades: "Trades",
              winPct: "Win %",
              profitFactor: "PF",
              maxDrawdown: "Drawdown",
            };
            const active = f.sort === key;
            return (
              <button key={key} onClick={() => sortToggle(key)} className={active ? btnOn : btnOff}>
                {labels[key]} {active ? (f.dir === "desc" ? "↓" : "↑") : ""}
              </button>
            );
          },
        )}
        <span className="ml-auto text-xs text-muted-foreground">
          Showing {shown} of {total}
        </span>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Results table
// ---------------------------------------------------------------------------

function ResultsTable({
  rows,
  sort,
  dir,
  page,
  setPage,
  total,
}: {
  rows: SummaryRow[];
  sort: SortKey;
  dir: SortDir;
  page: number;
  setPage: (p: number) => void;
  total: number;
}) {
  const pageRows = rows.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE);
  const pages = Math.ceil(rows.length / PAGE_SIZE);

  const SortHeader = ({ label, k }: { label: string; k: SortKey }) => (
    <th className="px-3 py-2 font-medium whitespace-nowrap text-left">
      {label} {sort === k ? (dir === "desc" ? "↓" : "↑") : ""}
    </th>
  );

  return (
    <div className="rounded-xl border bg-card">
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="bg-muted/40 text-xs text-muted-foreground sticky top-0">
            <tr>
              <th className="px-3 py-2 font-medium text-left">Symbol</th>
              <th className="px-3 py-2 font-medium text-left">Strategy</th>
              <SortHeader label="Net ₹" k="net" />
              <SortHeader label="Net %" k="netPct" />
              <SortHeader label="Trades" k="trades" />
              <SortHeader label="Win %" k="winPct" />
              <SortHeader label="PF" k="profitFactor" />
              <SortHeader label="Max DD" k="maxDrawdown" />
              <th className="px-3 py-2 font-medium text-left">Period</th>
            </tr>
          </thead>
          <tbody>
            {pageRows.map((r) => {
              const pf = r.profitFactor;
              const dd = r.maxDrawdown;
              return (
                <tr key={r.id} className="border-t hover:bg-muted/20">
                  <td className="px-3 py-2 font-medium">{r.symbol.replace("NSE:", "")}</td>
                  <td className="px-3 py-2 text-muted-foreground">
                    {STRATEGY_META[r.strategyId] ?? r.strategyId}
                    <span className="ml-1 text-xs opacity-60">v{r.revision}</span>
                  </td>
                  <td className={`px-3 py-2 tabular-nums font-medium ${colorNet(r.net)}`}>
                    {fmt(r.net)}
                  </td>
                  <td className={`px-3 py-2 tabular-nums ${colorNet(r.netPct)}`}>
                    {fmtPct(r.netPct)}
                  </td>
                  <td className="px-3 py-2 tabular-nums">{r.trades ?? "—"}</td>
                  <td
                    className={`px-3 py-2 tabular-nums ${r.winPct != null ? (r.winPct >= 50 ? "text-gain" : r.winPct < 35 ? "text-loss" : "") : "text-muted-foreground"}`}
                  >
                    {r.winPct != null ? `${r.winPct.toFixed(0)}%` : "—"}
                    {r.wins != null && r.losses != null ? (
                      <span className="ml-1 text-xs text-muted-foreground">
                        ({r.wins}W/{r.losses}L)
                      </span>
                    ) : null}
                  </td>
                  <td
                    className={`px-3 py-2 tabular-nums ${pf != null ? (pf >= 1.5 ? "text-gain" : pf < 1 ? "text-loss" : "") : "text-muted-foreground"}`}
                  >
                    {pf != null ? pf.toFixed(2) : "—"}
                  </td>
                  <td
                    className={`px-3 py-2 tabular-nums ${dd != null && dd > 0.2 ? "text-warn" : "text-muted-foreground"}`}
                  >
                    {dd != null ? formatPct(100 * dd, 1) : "—"}
                  </td>
                  <td className="px-3 py-2 text-xs text-muted-foreground">
                    {r.start.slice(0, 7)}→{r.end.slice(0, 7)}
                  </td>
                </tr>
              );
            })}
            {pageRows.length === 0 && (
              <tr>
                <td colSpan={9} className="px-3 py-8 text-center text-muted-foreground">
                  No runs match the current filters.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {/* Pagination */}
      {pages > 1 && (
        <div className="flex items-center justify-between border-t px-4 py-3">
          <span className="text-xs text-muted-foreground">
            Page {page + 1} of {pages} · {total} total rows
          </span>
          <div className="flex gap-1">
            <button
              disabled={page === 0}
              onClick={() => setPage(page - 1)}
              className="rounded border px-3 py-1 text-xs disabled:opacity-40 hover:bg-muted"
            >
              ← Prev
            </button>
            {Array.from({ length: Math.min(pages, 7) }, (_, i) => {
              const p =
                pages <= 7 ? i : page < 4 ? i : page > pages - 5 ? pages - 7 + i : page - 3 + i;
              return (
                <button
                  key={p}
                  onClick={() => setPage(p)}
                  className={`rounded border px-3 py-1 text-xs ${p === page ? "bg-primary text-primary-foreground border-primary" : "hover:bg-muted"}`}
                >
                  {p + 1}
                </button>
              );
            })}
            <button
              disabled={page >= pages - 1}
              onClick={() => setPage(page + 1)}
              className="rounded border px-3 py-1 text-xs disabled:opacity-40 hover:bg-muted"
            >
              Next →
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Monthly P&L heatmap
// ---------------------------------------------------------------------------

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function MonthlyHeatmap({ rows, strategies }: { rows: MonthlyRow[]; strategies: string[] }) {
  // Filter to selected strategies (empty = all)
  const activeStrats = strategies.length === 0 ? undefined : new Set(strategies);
  const filtered = activeStrats ? rows.filter((r) => activeStrats.has(r.strategyId)) : rows;

  // Aggregate by YYYY-MM
  const byMonth: Record<string, number> = {};
  for (const r of filtered) {
    byMonth[r.month] = (byMonth[r.month] ?? 0) + r.netPaisa;
  }
  if (!Object.keys(byMonth).length) return null;

  const years = [...new Set(Object.keys(byMonth).map((m) => m.slice(0, 4)))].sort();
  const maxAbs = Math.max(1, ...Object.values(byMonth).map(Math.abs));

  function cellStyle(val: number | undefined) {
    if (val == null || val === 0) return { backgroundColor: "transparent" };
    const alpha = Math.min(0.9, 0.15 + (0.75 * Math.abs(val)) / maxAbs);
    return val > 0
      ? { backgroundColor: `rgba(34,197,94,${alpha.toFixed(2)})` }
      : { backgroundColor: `rgba(239,68,68,${alpha.toFixed(2)})` };
  }

  const th = "px-2 py-1.5 text-xs font-medium text-muted-foreground text-right whitespace-nowrap";
  const td = "px-2 py-1.5 text-xs tabular-nums text-right";

  return (
    <div className="rounded-xl border bg-card">
      <div className="px-4 pt-3 pb-1">
        <p className="text-sm font-semibold">Monthly realized P&amp;L</p>
        <p className="text-xs text-muted-foreground">
          Aggregated across filtered strategies · paisa → ₹ display
        </p>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr>
              <th className={`${th} text-left`}>Year</th>
              {MONTHS.map((m) => (
                <th key={m} className={th}>
                  {m}
                </th>
              ))}
              <th className={th}>Total</th>
            </tr>
          </thead>
          <tbody>
            {years.map((yr) => {
              const vals = MONTHS.map((_, i) => {
                const key = `${yr}-${String(i + 1).padStart(2, "0")}`;
                return byMonth[key];
              });
              const rowTotal = vals.reduce<number>((s, v) => s + (v ?? 0), 0);
              return (
                <tr key={yr} className="border-t">
                  <td className={`${td} text-left font-medium`}>{yr}</td>
                  {vals.map((v, i) => (
                    <td key={i} className={td} style={cellStyle(v)}>
                      {v == null
                        ? ""
                        : v === 0
                          ? "—"
                          : (v > 0 ? "▲" : "▼") + " " + formatRupees(Math.abs(v))}
                    </td>
                  ))}
                  <td className={`${td} font-medium border-l`} style={cellStyle(rowTotal)}>
                    {rowTotal === 0
                      ? "—"
                      : (rowTotal > 0 ? "▲" : "▼") + " " + formatRupees(Math.abs(rowTotal))}
                  </td>
                </tr>
              );
            })}
            {/* Avg row */}
            <tr className="border-t bg-muted/30">
              <td className={`${td} text-left font-semibold text-muted-foreground`}>Avg</td>
              {MONTHS.map((_, i) => {
                const vals = years
                  .map((yr) => byMonth[`${yr}-${String(i + 1).padStart(2, "0")}`])
                  .filter((v) => v != null) as number[];
                const avg = vals.length
                  ? Math.round(vals.reduce((s, v) => s + v, 0) / vals.length)
                  : undefined;
                return (
                  <td key={i} className={td} style={cellStyle(avg)}>
                    {avg == null
                      ? ""
                      : avg === 0
                        ? "—"
                        : (avg > 0 ? "▲" : "▼") + " " + formatRupees(Math.abs(avg))}
                  </td>
                );
              })}
              <td className={`${td} font-medium border-l text-muted-foreground`}></td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Root
// ---------------------------------------------------------------------------

export function BacktestReport() {
  const q = useQuery({
    queryKey: ["backtest-summary"],
    queryFn: backtestSummary,
    staleTime: 60_000,
  });
  const qMonthly = useQuery({
    queryKey: ["backtest-monthly"],
    queryFn: backtestMonthly,
    staleTime: 300_000,
  });

  const [f, setFilters] = useState<Filters>({
    strategies: [],
    sectors: [],
    result: "all",
    minTrades: 0,
    sort: "net",
    dir: "desc",
    search: "",
    page: 0,
  });

  function setF(patch: Partial<Filters>) {
    setFilters((prev) => ({ ...prev, ...patch }));
  }

  const allRows = useMemo(() => q.data ?? [], [q.data]);

  const allSectors = useMemo(() => {
    const s = new Set(allRows.map((r) => r.sector));
    return [...s].sort();
  }, [allRows]);

  const dateRange = useMemo(() => {
    if (!allRows.length) return null;
    const starts = allRows.map((r) => r.start).sort();
    const ends = allRows.map((r) => r.end).sort();
    const earliest = starts[0]!.slice(0, 7);
    const latest = ends[ends.length - 1]!.slice(0, 7);
    const symbols = new Set(allRows.map((r) => r.symbol)).size;
    const multiStart = new Set(allRows.map((r) => r.start)).size > 1;
    return { earliest, latest, symbols, multiStart };
  }, [allRows]);

  const filtered = useMemo(() => {
    const activeStrats = f.strategies.length === 0 ? STRATEGIES : f.strategies;
    let rows = allRows.filter((r) => {
      if (!activeStrats.includes(r.strategyId)) return false;
      if (f.sectors.length > 0 && !f.sectors.includes(r.sector)) return false;
      if (f.result === "profit" && (r.net ?? 0) <= 0) return false;
      if (f.result === "loss" && (r.net ?? 0) >= 0) return false;
      if (f.minTrades > 0 && (r.trades ?? 0) < f.minTrades) return false;
      if (f.search && !r.symbol.includes(f.search)) return false;
      return true;
    });

    rows = [...rows].sort((a, b) => {
      let va: number, vb: number;
      switch (f.sort) {
        case "net":
          va = a.net ?? -Infinity;
          vb = b.net ?? -Infinity;
          break;
        case "netPct":
          va = a.netPct ?? -Infinity;
          vb = b.netPct ?? -Infinity;
          break;
        case "trades":
          va = a.trades ?? 0;
          vb = b.trades ?? 0;
          break;
        case "winPct":
          va = a.winPct ?? -1;
          vb = b.winPct ?? -1;
          break;
        case "profitFactor":
          va = a.profitFactor ?? 0;
          vb = b.profitFactor ?? 0;
          break;
        case "maxDrawdown":
          va = a.maxDrawdown ?? 0;
          vb = b.maxDrawdown ?? 0;
          break;
        case "symbol":
          return f.dir === "desc"
            ? b.symbol.localeCompare(a.symbol)
            : a.symbol.localeCompare(b.symbol);
        default:
          va = 0;
          vb = 0;
      }
      return f.dir === "desc" ? vb - va : va - vb;
    });

    return rows;
  }, [allRows, f]);

  return (
    <div className="flex w-full flex-col gap-5">
      {/* Header */}
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold">Consolidated backtest report</h1>
          <p className="text-muted-foreground text-sm">
            {dateRange
              ? `Latest completed run per stock × strategy · ${dateRange.symbols} stocks · ${
                  dateRange.multiStart
                    ? `each from listing + 253 warmup bars`
                    : `${dateRange.earliest}`
                } → ${dateRange.latest} · ₹1L capital`
              : "Latest completed run per stock × strategy · ₹1L capital"}
          </p>
        </div>
        <a href="/backtest" className="text-sm text-primary underline underline-offset-4">
          ← Per-stock view
        </a>
      </div>

      {q.isPending && <p className="text-muted-foreground text-sm">Loading…</p>}
      {q.error && <p className="text-loss text-sm">{q.error.message}</p>}

      {allRows.length > 0 && (
        <>
          {/* Filter bar */}
          <FilterBar
            f={f}
            setF={setF}
            total={filtered.length}
            shown={Math.min(filtered.length, PAGE_SIZE)}
            allSectors={allSectors}
          />

          {/* Strategy summary cards — update when filters change */}
          <StrategyCards rows={filtered} />

          {/* Monthly heatmap */}
          {qMonthly.isPending && (
            <p className="text-muted-foreground text-sm">Loading monthly P&amp;L…</p>
          )}
          {qMonthly.error && (
            <p className="text-loss text-sm">Monthly data unavailable: {qMonthly.error.message}</p>
          )}
          {qMonthly.data && qMonthly.data.length > 0 && (
            <MonthlyHeatmap rows={qMonthly.data} strategies={f.strategies} />
          )}

          {/* Table */}
          <ResultsTable
            rows={filtered}
            sort={f.sort}
            dir={f.dir}
            page={f.page}
            setPage={(p) => setF({ page: p })}
            total={filtered.length}
          />
        </>
      )}

      {/* Key for colour coding */}
      <div className="rounded-xl border bg-card/50 px-5 py-4 text-xs text-muted-foreground grid gap-1 sm:grid-cols-3">
        <div>
          <span className="text-gain font-medium">Win % ≥ 50%</span> · green
        </div>
        <div>
          <span className="text-loss font-medium">Win % &lt; 35%</span> · red
        </div>
        <div>
          <span className="text-warn font-medium">Max DD &gt; 20%</span> · amber
        </div>
        <div>
          <span className="font-medium">PF ≥ 1.5</span> · green ·{" "}
          <span className="font-medium">PF &lt; 1</span> · red
        </div>
        <div>Net % = net P&amp;L ÷ capital × 100</div>
        <div>PF = gross profit ÷ gross loss (closed trades only)</div>
        <div className="sm:col-span-3 text-xs mt-1 border-t pt-2">
          Each stock starts from its earliest available date with 253 warmup bars (listing + ~1
          trading year), floored at 2018-04-01 (NSE archive verified). Period column shows the
          actual study window per row.
        </div>
      </div>
    </div>
  );
}
