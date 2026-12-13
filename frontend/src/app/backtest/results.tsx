"use client";

import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { backtestResult, backtestSummary, type parseResult, type SummaryRow } from "@/lib/backtest";
import { parseCandles } from "@/lib/charts";
import { formatPct, formatRupees, paisaToRupees } from "@/lib/format";

type Detail = ReturnType<typeof parseResult>;

// ---------------------------------------------------------------------------
// Helpers / constants
// ---------------------------------------------------------------------------

const STRATEGY_META: Record<string, { label: string; short: string; indicators: string[] }> = {
  year_breakout_long: {
    label: "Year Breakout",
    short: "52W High",
    indicators: ["ema50", "prior252high"],
  },
  ema_golden_cross_long: {
    label: "EMA Golden Cross",
    short: "EMA 50/200",
    indicators: ["ema50", "ema200"],
  },
  rsi_bounce_long: {
    label: "RSI Bounce",
    short: "RSI + EMA",
    indicators: ["ema20", "rsi"],
  },
  bollinger_squeeze_long: {
    label: "Bollinger Squeeze",
    short: "BB + KC",
    indicators: ["bollinger", "keltner"],
  },
  relative_strength_long: {
    label: "Relative Strength",
    short: "RS + EMA",
    indicators: ["ema50", "ema200"],
  },
};

function stratLabel(id: string, rev: number) {
  return `${STRATEGY_META[id]?.label ?? id} v${rev}`;
}

function NetSpan({ paisa }: { paisa: number | null }) {
  if (paisa == null) return <span className="text-muted-foreground">—</span>;
  const up = paisa >= 0;
  return (
    <span className={`tabular-nums font-medium ${up ? "text-gain" : "text-loss"}`}>
      {up ? "▲" : "▼"} {formatRupees(Math.abs(paisa))}
    </span>
  );
}

// ---------------------------------------------------------------------------
// Client-side indicator computation from close prices
// ---------------------------------------------------------------------------

function ema(closes: number[], period: number): number[] {
  const k = 2 / (period + 1);
  const out: number[] = [];
  let cur = NaN;
  for (let i = 0; i < closes.length; i++) {
    if (i === 0) {
      cur = closes[0]!;
    } else {
      cur = closes[i]! * k + cur * (1 - k);
    }
    out.push(i < period - 1 ? NaN : cur);
  }
  return out;
}

function rsi(closes: number[], period = 14): number[] {
  const out: number[] = Array(closes.length).fill(NaN);
  if (closes.length <= period) return out;
  let avgG = 0,
    avgL = 0;
  for (let i = 1; i <= period; i++) {
    const d = closes[i]! - closes[i - 1]!;
    if (d > 0) avgG += d;
    else avgL -= d;
  }
  avgG /= period;
  avgL /= period;
  out[period] = avgL === 0 ? 100 : 100 - 100 / (1 + avgG / avgL);
  for (let i = period + 1; i < closes.length; i++) {
    const d = closes[i]! - closes[i - 1]!;
    const g = d > 0 ? d : 0;
    const l = d < 0 ? -d : 0;
    avgG = (avgG * (period - 1) + g) / period;
    avgL = (avgL * (period - 1) + l) / period;
    out[i] = avgL === 0 ? 100 : 100 - 100 / (1 + avgG / avgL);
  }
  return out;
}

function bollingerBands(closes: number[], period = 20, k = 2) {
  const upper: number[] = Array(closes.length).fill(NaN);
  const lower: number[] = Array(closes.length).fill(NaN);
  for (let i = period - 1; i < closes.length; i++) {
    const slice = closes.slice(i - period + 1, i + 1) as number[];
    const mean = slice.reduce((a, b) => a + b, 0) / period;
    const std = Math.sqrt(slice.reduce((a, b) => a + (b - mean) ** 2, 0) / period);
    upper[i] = mean + k * std;
    lower[i] = mean - k * std;
  }
  return { upper, lower };
}

function rollingMax(arr: number[], window: number): number[] {
  const out: number[] = Array(arr.length).fill(NaN);
  for (let i = window - 1; i < arr.length; i++) {
    out[i] = Math.max(...(arr.slice(i - window + 1, i + 1) as number[]));
  }
  return out;
}

// ---------------------------------------------------------------------------
// Price + indicator chart
// ---------------------------------------------------------------------------

type Bar = { time: number; open: number; high: number; low: number; close: number };
type FillMark = { day: string; side: "buy" | "sell"; price: number };

function PriceChart({
  bars,
  fills,
  strategy,
}: {
  bars: Bar[];
  fills: FillMark[];
  strategy: string;
}) {
  const W = 1000,
    H = 300,
    PAD = { top: 10, right: 8, bottom: 20, left: 8 };
  const RSI_H = 70;
  const indicators = STRATEGY_META[strategy]?.indicators ?? [];
  const showRsi = indicators.includes("rsi");
  const totalH = H + (showRsi ? RSI_H + 10 : 0);

  const iW = W - PAD.left - PAD.right;
  const iH = H - PAD.top - PAD.bottom;

  const closes = bars.map((b) => b.close);
  const highs = bars.map((b) => b.high);
  const lows = bars.map((b) => b.low);

  // Compute indicators
  const ema20v = indicators.includes("ema20") ? ema(closes, 20) : null;
  const ema50v =
    indicators.includes("ema50") || indicators.includes("ema200") ? ema(closes, 50) : null;
  const ema200v = indicators.includes("ema200") ? ema(closes, 200) : null;
  const bbands = indicators.includes("bollinger") ? bollingerBands(closes) : null;
  const prior252 = indicators.includes("prior252high") ? rollingMax(highs, 252) : null;
  const rsiVals = showRsi ? rsi(closes) : null;

  // Price Y range (include indicator lines)
  const allPrices = [...closes, ...highs, ...lows];
  if (ema50v) allPrices.push(...ema50v.filter(isFinite));
  if (ema200v) allPrices.push(...ema200v.filter(isFinite));
  if (ema20v) allPrices.push(...ema20v.filter(isFinite));
  if (bbands) {
    allPrices.push(...bbands.upper.filter(isFinite));
    allPrices.push(...bbands.lower.filter(isFinite));
  }
  if (prior252) allPrices.push(...prior252.filter(isFinite));
  const rawMin = Math.min(...allPrices);
  const rawMax = Math.max(...allPrices);
  const yMin = rawMin * 0.998;
  const yMax = rawMax * 1.002;
  const yRange = yMax - yMin || 1;

  const x = (i: number) => PAD.left + (i * iW) / (bars.length - 1 || 1);
  const y = (v: number) => PAD.top + iH - ((v - yMin) / yRange) * iH;

  // Build polyline points from an array with possible NaN gaps
  function polyline(vals: number[]): string {
    const segments: string[][] = [];
    let cur: string[] = [];
    vals.forEach((v, i) => {
      if (!isFinite(v)) {
        if (cur.length) {
          segments.push(cur);
          cur = [];
        }
        return;
      }
      cur.push(`${x(i).toFixed(1)},${y(v).toFixed(1)}`);
    });
    if (cur.length) segments.push(cur);
    return segments.map((s) => s.join(" ")).join(" M"); // "M" before each segment
  }

  // Date → bar index lookup (approximate by time)
  const dayToIdx = useMemo(() => {
    const map = new Map<string, number>();
    bars.forEach((b, i) => {
      const d = new Date(b.time * 1000).toLocaleDateString("sv-SE", { timeZone: "Asia/Kolkata" });
      map.set(d, i);
    });
    return map;
  }, [bars]);

  // Fill markers (deduplicate same-day same-side)
  const markers = useMemo(() => {
    const seen = new Set<string>();
    return fills.flatMap((f) => {
      const key = `${f.day}-${f.side}`;
      if (seen.has(key)) return [];
      seen.add(key);
      const idx = dayToIdx.get(f.day);
      if (idx === undefined) return [];
      return [{ idx, side: f.side, price: f.price, day: f.day }];
    });
  }, [fills, dayToIdx]);

  // RSI sub-chart positioning
  const rsiTop = H + 10;
  const rsiIH = RSI_H - 20;
  const ry = (v: number) => rsiTop + rsiIH - (v / 100) * rsiIH;

  return (
    <svg
      viewBox={`0 0 ${W} ${totalH}`}
      className="w-full"
      role="img"
      aria-label="Price chart with entry/exit markers"
    >
      {/* Price chart background */}
      <rect x={PAD.left} y={PAD.top} width={iW} height={iH} fill="transparent" />

      {/* Grid */}
      {[0.25, 0.5, 0.75].map((f) => (
        <line
          key={f}
          x1={PAD.left}
          x2={W - PAD.right}
          y1={PAD.top + iH * (1 - f)}
          y2={PAD.top + iH * (1 - f)}
          stroke="var(--color-border)"
          strokeWidth="0.5"
          strokeDasharray="4 3"
        />
      ))}

      {/* Close price line */}
      <polyline
        fill="none"
        stroke="var(--color-primary)"
        strokeWidth="1.5"
        strokeLinejoin="round"
        points={bars.map((b, i) => `${x(i).toFixed(1)},${y(b.close).toFixed(1)}`).join(" ")}
      />

      {/* EMA 20 */}
      {ema20v && (
        <polyline
          fill="none"
          stroke="oklch(0.7 0.18 200)"
          strokeWidth="1"
          opacity="0.8"
          points={polyline(ema20v)}
        />
      )}
      {/* EMA 50 */}
      {ema50v && (
        <polyline
          fill="none"
          stroke="oklch(0.72 0.19 50)"
          strokeWidth="1.2"
          opacity="0.85"
          points={polyline(ema50v)}
        />
      )}
      {/* EMA 200 */}
      {ema200v && (
        <polyline
          fill="none"
          stroke="oklch(0.6 0.19 25)"
          strokeWidth="1.5"
          opacity="0.9"
          points={polyline(ema200v)}
        />
      )}
      {/* Bollinger upper/lower */}
      {bbands && (
        <>
          <polyline
            fill="none"
            stroke="oklch(0.65 0.14 275)"
            strokeWidth="1"
            opacity="0.6"
            strokeDasharray="3 2"
            points={polyline(bbands.upper)}
          />
          <polyline
            fill="none"
            stroke="oklch(0.65 0.14 275)"
            strokeWidth="1"
            opacity="0.6"
            strokeDasharray="3 2"
            points={polyline(bbands.lower)}
          />
        </>
      )}
      {/* 252-session high */}
      {prior252 && (
        <polyline
          fill="none"
          stroke="oklch(0.72 0.17 140)"
          strokeWidth="1.2"
          opacity="0.75"
          strokeDasharray="5 3"
          points={polyline(prior252)}
        />
      )}

      {/* Entry/exit markers */}
      {markers.map((m) => {
        const mx = x(m.idx);
        const my = y(m.price);
        const isBuy = m.side === "buy";
        const color = isBuy ? "var(--color-gain)" : "var(--color-loss)";
        return (
          <g key={`${m.day}-${m.side}`}>
            {/* Vertical hairline */}
            <line
              x1={mx}
              x2={mx}
              y1={PAD.top}
              y2={H - PAD.bottom}
              stroke={color}
              strokeWidth="0.8"
              strokeDasharray="4 3"
              opacity="0.5"
            />
            {/* Price dot */}
            <circle cx={mx} cy={my} r={4} fill={color} opacity="0.9" />
            {/* Arrow label */}
            <text
              x={mx}
              y={isBuy ? H - PAD.bottom + 14 : PAD.top - 2}
              fontSize="10"
              fill={color}
              textAnchor="middle"
              fontWeight="600"
            >
              {isBuy ? "▲" : "▼"}
            </text>
          </g>
        );
      })}

      {/* Price axis labels (first + last) */}
      {bars[0] && (
        <text
          x={PAD.left}
          y={H - 2}
          fontSize="10"
          fill="var(--color-muted-foreground)"
          textAnchor="start"
        >
          {new Date(bars[0].time * 1000)
            .toLocaleDateString("sv-SE", { timeZone: "Asia/Kolkata" })
            .slice(0, 7)}
        </text>
      )}
      {bars[bars.length - 1] && (
        <text
          x={W - PAD.right}
          y={H - 2}
          fontSize="10"
          fill="var(--color-muted-foreground)"
          textAnchor="end"
        >
          {new Date(bars[bars.length - 1]!.time * 1000)
            .toLocaleDateString("sv-SE", { timeZone: "Asia/Kolkata" })
            .slice(0, 7)}
        </text>
      )}

      {/* Indicator legend */}
      {(() => {
        const items: { color: string; label: string; dash?: boolean }[] = [];
        if (ema20v) items.push({ color: "oklch(0.7 0.18 200)", label: "EMA 20" });
        if (ema50v) items.push({ color: "oklch(0.72 0.19 50)", label: "EMA 50" });
        if (ema200v) items.push({ color: "oklch(0.6 0.19 25)", label: "EMA 200" });
        if (bbands)
          items.push({ color: "oklch(0.65 0.14 275)", label: "Bollinger ±2σ", dash: true });
        if (prior252) items.push({ color: "oklch(0.72 0.17 140)", label: "52W High", dash: true });
        return items.map((item, i) => (
          <g key={item.label} transform={`translate(${PAD.left + i * 90}, ${PAD.top + 6})`}>
            <line
              x1="0"
              x2="12"
              y1="0"
              y2="0"
              stroke={item.color}
              strokeWidth="1.5"
              strokeDasharray={item.dash ? "4 2" : undefined}
            />
            <text x="15" y="4" fontSize="9" fill="var(--color-muted-foreground)">
              {item.label}
            </text>
          </g>
        ));
      })()}

      {/* RSI sub-chart */}
      {showRsi && rsiVals && (
        <>
          <line
            x1={PAD.left}
            x2={W - PAD.right}
            y1={rsiTop}
            y2={rsiTop}
            stroke="var(--color-border)"
            strokeWidth="0.5"
          />
          <text x={PAD.left} y={rsiTop + 10} fontSize="9" fill="var(--color-muted-foreground)">
            RSI 14
          </text>
          {/* 70/30 reference lines */}
          {[70, 50, 30].map((v) => (
            <line
              key={v}
              x1={PAD.left}
              x2={W - PAD.right}
              y1={ry(v)}
              y2={ry(v)}
              stroke="var(--color-border)"
              strokeWidth="0.5"
              strokeDasharray={v === 50 ? "4 3" : "2 2"}
            />
          ))}
          <text
            x={W - PAD.right - 2}
            y={ry(70) + 3}
            fontSize="8"
            fill="var(--color-muted-foreground)"
            textAnchor="end"
          >
            70
          </text>
          <text
            x={W - PAD.right - 2}
            y={ry(30) + 3}
            fontSize="8"
            fill="var(--color-muted-foreground)"
            textAnchor="end"
          >
            30
          </text>
          <polyline
            fill="none"
            stroke="oklch(0.68 0.19 290)"
            strokeWidth="1.2"
            strokeLinejoin="round"
            points={rsiVals
              .map((v, i) => (isFinite(v) ? `${x(i).toFixed(1)},${ry(v).toFixed(1)}` : ""))
              .filter(Boolean)
              .join(" ")}
          />
          {/* RSI markers */}
          {markers.map((m) =>
            rsiVals[m.idx] !== undefined && isFinite(rsiVals[m.idx]!) ? (
              <circle
                key={`rsi-${m.day}-${m.side}`}
                cx={x(m.idx)}
                cy={ry(rsiVals[m.idx]!)}
                r={3}
                fill={m.side === "buy" ? "var(--color-gain)" : "var(--color-loss)"}
                opacity="0.9"
              />
            ) : null,
          )}
        </>
      )}
    </svg>
  );
}

// ---------------------------------------------------------------------------
// Stat tile
// ---------------------------------------------------------------------------

function Stat({
  label,
  value,
  sub,
  color,
}: {
  label: string;
  value: string;
  sub?: string;
  color?: "gain" | "loss" | "warn";
}) {
  const cls =
    color === "gain"
      ? "text-gain"
      : color === "loss"
        ? "text-loss"
        : color === "warn"
          ? "text-warn"
          : "";
  return (
    <div className="rounded-lg border bg-card p-4">
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className={`mt-1 text-2xl font-semibold tabular-nums ${cls}`}>{value}</p>
      {sub && <p className="mt-0.5 text-xs text-muted-foreground">{sub}</p>}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Run detail (metrics + chart + fills)
// ---------------------------------------------------------------------------

function RunDetail({ run }: { run: SummaryRow }) {
  const q = useQuery({
    queryKey: ["backtest-result", run.id],
    queryFn: () => backtestResult(run.id),
  });

  const candlesQ = useQuery({
    queryKey: ["backtest-candles", run.symbol, run.start, run.end],
    queryFn: async () => {
      // Fetch enough bars covering the study period (~1200 for indicators warmup)
      const p = new URLSearchParams({
        symbol: run.symbol,
        interval: "D",
        count: "1200",
      });
      const res = await fetch(`/api/data/candles?${p}`, { cache: "no-store" });
      if (!res.ok) throw new Error(`candles ${res.status}`);
      return parseCandles(await res.json());
    },
    staleTime: 300_000,
  });

  // All hooks must be before any early return
  const studyBars = useMemo(() => {
    if (!candlesQ.data) return [];
    const startTs = new Date(run.start + "T00:00:00+05:30").getTime() / 1000;
    const endTs = new Date(run.end + "T23:59:59+05:30").getTime() / 1000;
    return candlesQ.data.bars.filter((b) => b.time >= startTs && b.time <= endTs);
  }, [candlesQ.data, run.start, run.end]);

  if (q.isPending) return <p className="text-muted-foreground text-sm">Loading…</p>;
  if (q.error) return <p className="text-loss text-sm">{q.error.message}</p>;

  const data: Detail = q.data;
  const r = data.run;
  const m = data.metrics;
  const a = r.assumptions as Record<string, unknown> | null;
  const warnings = [a?.corp_action_warning, a?.session_gap_warning].filter(
    (w): w is string => typeof w === "string",
  );

  const winRate = m && m.trades > 0 ? (100 * m.wins) / m.trades : null;
  const profitFactor = m && m.grossLoss > 0 ? m.grossProfit / m.grossLoss : null;

  const fillMarks: FillMark[] = data.fills
    .filter((f): f is typeof f & { side: "buy" | "sell" } => f.side === "buy" || f.side === "sell")
    .map((f) => ({ day: f.day, side: f.side, price: paisaToRupees(f.price) }));

  return (
    <div className="space-y-5">
      {/* Title */}
      <div className="flex flex-wrap items-baseline gap-3">
        <h2 className="text-lg font-semibold">{stratLabel(r.strategy, r.revision)}</h2>
        <span className="text-muted-foreground text-sm">
          {r.start} → {r.end}
        </span>
        <Badge variant={r.status === "completed" ? "default" : "destructive"} className="text-xs">
          {r.status}
        </Badge>
      </div>

      {warnings.map((w) => (
        <div
          key={w}
          className="rounded-lg border border-warn/50 bg-warn/10 px-4 py-3 text-sm text-warn"
        >
          ⚠ {w}
        </div>
      ))}

      {/* Metrics */}
      {m && (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <Stat
            label="Net return"
            value={`${m.net >= 0 ? "▲" : "▼"} ${formatPct(Math.abs((100 * m.net) / r.capital))}`}
            sub={formatRupees(m.net)}
            color={m.net >= 0 ? "gain" : "loss"}
          />
          <Stat
            label="Max drawdown"
            value={formatPct(100 * m.drawdown, 2)}
            sub="peak-to-trough"
            color={m.drawdown > 0.15 ? "warn" : undefined}
          />
          <Stat
            label="Closed trades"
            value={String(m.trades)}
            sub={`${m.wins}W · ${m.losses}L${winRate != null ? ` · ${winRate.toFixed(0)}% hit` : ""}`}
          />
          <Stat
            label="Profit factor"
            value={profitFactor != null ? profitFactor.toFixed(2) : "—"}
            sub={m.grossLoss ? `${formatRupees(m.grossProfit)} gross profit` : "no closed losses"}
            color={
              profitFactor != null
                ? profitFactor >= 1.5
                  ? "gain"
                  : profitFactor < 1
                    ? "loss"
                    : undefined
                : undefined
            }
          />
        </div>
      )}

      {/* Price chart */}
      <div className="rounded-lg border bg-card px-4 pb-3 pt-4">
        <div className="mb-2 flex flex-wrap items-center gap-3 text-xs text-muted-foreground">
          <span className="font-medium text-foreground">Price chart · {run.symbol}</span>
          <span>· {STRATEGY_META[run.strategyId]?.short ?? run.strategyId} overlay</span>
          <span>
            · <span className="text-gain">▲ entry</span> <span className="text-loss">▼ exit</span>
          </span>
          {candlesQ.isPending && <span>Loading candles…</span>}
        </div>
        {studyBars.length > 1 && (
          <PriceChart bars={studyBars} fills={fillMarks} strategy={run.strategyId} />
        )}
        {studyBars.length <= 1 && !candlesQ.isPending && (
          <p className="text-sm text-muted-foreground">No chart data available for this period.</p>
        )}
      </div>

      {/* Fills */}
      {data.fills.length > 0 && (
        <div className="rounded-lg border">
          <div className="border-b px-4 py-3 text-sm font-medium">
            Execution fills
            <span className="ml-2 text-xs text-muted-foreground">{data.fills.length} records</span>
          </div>
          <div className="max-h-64 overflow-auto">
            <table className="w-full text-sm">
              <thead className="sticky top-0 bg-muted/60 backdrop-blur-sm">
                <tr className="text-left text-xs text-muted-foreground">
                  <th className="px-3 py-2 font-medium">Date</th>
                  <th className="px-3 py-2 font-medium">Side</th>
                  <th className="px-3 py-2 font-medium">Shares</th>
                  <th className="px-3 py-2 font-medium">Price</th>
                  <th className="px-3 py-2 font-medium">Fees</th>
                  <th className="px-3 py-2 font-medium">Realized</th>
                  <th className="px-3 py-2 font-medium">Reason</th>
                </tr>
              </thead>
              <tbody>
                {data.fills.map((f) => (
                  <tr
                    key={f.id}
                    className={`border-b last:border-0 ${f.side === "buy" ? "bg-gain/5" : f.realized != null && f.realized < 0 ? "bg-loss/5" : ""}`}
                  >
                    <td className="px-3 py-2 tabular-nums">{f.day}</td>
                    <td
                      className={`px-3 py-2 font-medium ${f.side === "buy" ? "text-gain" : "text-loss"}`}
                    >
                      {f.side === "buy" ? "▲ buy" : "▼ sell"}
                    </td>
                    <td className="px-3 py-2 tabular-nums">{f.quantity}</td>
                    <td className="px-3 py-2 tabular-nums">{formatRupees(f.price)}</td>
                    <td className="px-3 py-2 tabular-nums text-muted-foreground">
                      {formatRupees(f.fees)}
                    </td>
                    <td
                      className={`px-3 py-2 tabular-nums ${f.realized == null ? "text-muted-foreground" : f.realized >= 0 ? "text-gain" : "text-loss"}`}
                    >
                      {f.realized == null
                        ? "—"
                        : `${f.realized >= 0 ? "▲" : "▼"} ${formatRupees(Math.abs(f.realized))}`}
                    </td>
                    <td className="px-3 py-2 text-xs text-muted-foreground">{f.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Assumptions */}
      <details className="rounded-lg border">
        <summary className="cursor-pointer px-4 py-3 text-sm font-medium hover:bg-muted/50">
          Assumptions & input fingerprint
        </summary>
        <pre className="overflow-x-auto whitespace-pre-wrap break-all px-4 pb-4 pt-2 text-xs text-muted-foreground">
          {JSON.stringify(r.assumptions, null, 2)}
        </pre>
      </details>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Consolidated comparison table (all strategies for one symbol)
// ---------------------------------------------------------------------------

function ComparisonTable({
  rows,
  onSelect,
}: {
  rows: SummaryRow[];
  onSelect: (id: number) => void;
}) {
  const sorted = useMemo(
    () =>
      [...rows].sort((a, b) =>
        (STRATEGY_META[a.strategyId]?.label ?? a.strategyId).localeCompare(
          STRATEGY_META[b.strategyId]?.label ?? b.strategyId,
        ),
      ),
    [rows],
  );

  if (!sorted.length)
    return <p className="text-muted-foreground text-sm">No completed runs for this symbol.</p>;

  return (
    <div className="rounded-xl border">
      <div className="border-b px-4 py-3">
        <span className="font-medium">Strategy comparison</span>
        <span className="ml-2 text-xs text-muted-foreground">
          latest run per strategy · click to inspect
        </span>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="bg-muted/40">
            <tr className="text-left text-xs text-muted-foreground">
              <th className="px-4 py-2 font-medium">Strategy</th>
              <th className="px-4 py-2 font-medium">Period</th>
              <th className="px-4 py-2 font-medium">Net return</th>
              <th className="px-4 py-2 font-medium">Max DD</th>
              <th className="px-4 py-2 font-medium">Trades</th>
              <th className="px-4 py-2 font-medium">Win %</th>
              <th className="px-4 py-2 font-medium">PF</th>
            </tr>
          </thead>
          <tbody>
            {sorted.map((r) => (
              <tr
                key={r.id}
                className="cursor-pointer border-b last:border-0 hover:bg-muted/30"
                onClick={() => onSelect(r.id)}
              >
                <td className="px-4 py-3 font-medium">{stratLabel(r.strategyId, r.revision)}</td>
                <td className="px-4 py-3 text-muted-foreground tabular-nums text-xs">
                  {r.start.slice(0, 7)}→{r.end.slice(0, 7)}
                </td>
                <td className="px-4 py-3">
                  <NetSpan paisa={r.net} />
                  {r.netPct != null && (
                    <span
                      className={`ml-1 text-xs tabular-nums ${r.netPct >= 0 ? "text-gain" : "text-loss"}`}
                    >
                      ({formatPct(r.netPct)})
                    </span>
                  )}
                </td>
                <td
                  className={`px-4 py-3 tabular-nums text-xs ${r.maxDrawdown != null && r.maxDrawdown > 0.2 ? "text-warn" : "text-muted-foreground"}`}
                >
                  {r.maxDrawdown != null ? formatPct(100 * r.maxDrawdown) : "—"}
                </td>
                <td className="px-4 py-3 tabular-nums">{r.trades ?? "—"}</td>
                <td
                  className={`px-4 py-3 tabular-nums text-xs ${r.winPct != null ? (r.winPct >= 50 ? "text-gain" : r.winPct < 35 ? "text-loss" : "") : "text-muted-foreground"}`}
                >
                  {r.winPct != null ? `${r.winPct.toFixed(0)}%` : "—"}
                  {r.wins != null && r.losses != null ? (
                    <span className="ml-1 text-muted-foreground">
                      ({r.wins}W/{r.losses}L)
                    </span>
                  ) : null}
                </td>
                <td
                  className={`px-4 py-3 tabular-nums text-xs ${r.profitFactor != null ? (r.profitFactor >= 1.5 ? "text-gain" : r.profitFactor < 1 ? "text-loss" : "") : "text-muted-foreground"}`}
                >
                  {r.profitFactor != null ? r.profitFactor.toFixed(2) : "—"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Strategy run list (left panel)
// ---------------------------------------------------------------------------

function StrategyList({
  rows,
  selectedId,
  onSelect,
}: {
  rows: SummaryRow[];
  selectedId: number | null;
  onSelect: (id: number) => void;
}) {
  const sorted = useMemo(
    () =>
      [...rows].sort((a, b) =>
        (STRATEGY_META[a.strategyId]?.label ?? a.strategyId).localeCompare(
          STRATEGY_META[b.strategyId]?.label ?? b.strategyId,
        ),
      ),
    [rows],
  );

  return (
    <div className="rounded-xl border bg-card">
      <div className="border-b px-4 py-3 text-sm font-medium">Strategies</div>
      <div className="max-h-[calc(100vh-220px)] overflow-y-auto divide-y">
        {sorted.map((r) => {
          const active = r.id === selectedId;
          return (
            <button
              key={r.id}
              onClick={() => onSelect(r.id)}
              className={`w-full px-4 py-3 text-left transition-colors hover:bg-muted/50 ${
                active ? "border-l-2 border-primary bg-muted/30" : "border-l-2 border-transparent"
              }`}
            >
              <p className="text-sm font-medium leading-tight">
                {stratLabel(r.strategyId, r.revision)}
              </p>
              <p className="mt-0.5 text-xs text-muted-foreground">
                {STRATEGY_META[r.strategyId]?.short}
              </p>
              <div className="mt-1.5 flex items-center justify-between gap-2">
                <span
                  className={`text-xs rounded-full px-1.5 py-0.5 ${
                    r.net != null && r.net >= 0 ? "bg-gain/15 text-gain" : "bg-loss/15 text-loss"
                  }`}
                >
                  {r.trades ?? 0} trades
                </span>
                <NetSpan paisa={r.net} />
              </div>
            </button>
          );
        })}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Root
// ---------------------------------------------------------------------------

export function BacktestResults() {
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [symbol, setSymbol] = useState<string>("");

  // Summary has one row per symbol×strategy — gives us all symbols + full metrics
  const summaryQ = useQuery({
    queryKey: ["backtest-summary"],
    queryFn: backtestSummary,
    staleTime: 60_000,
  });

  const allRows = useMemo(() => summaryQ.data ?? [], [summaryQ.data]);

  // Unique symbols sorted alphabetically
  const symbols = useMemo(() => [...new Set(allRows.map((r) => r.symbol))].sort(), [allRows]);

  // Auto-select first symbol
  const activeSymbol = symbol || symbols[0] || "";

  // Summary rows for active symbol (one per strategy)
  const filteredRows = useMemo(
    () => allRows.filter((r) => r.symbol === activeSymbol),
    [allRows, activeSymbol],
  );

  return (
    <div className="flex w-full flex-col gap-5">
      {/* Header */}
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold">Historical strategy studies</h1>
          <p className="text-muted-foreground text-sm">
            Daily-long backtests on verified NSE bhavcopy bars. Open positions marked at final
            close.
          </p>
        </div>
        {/* Symbol dropdown */}
        {symbols.length > 0 && (
          <div className="flex items-center gap-2">
            <label htmlFor="bt-symbol" className="text-sm font-medium whitespace-nowrap">
              Stock
            </label>
            <select
              id="bt-symbol"
              value={activeSymbol}
              onChange={(e) => {
                setSymbol(e.target.value);
                setSelectedId(null);
              }}
              className="rounded-md border border-border bg-background px-3 py-1.5 text-sm min-w-40"
            >
              {symbols.map((s) => (
                <option key={s} value={s}>
                  {s.replace("NSE:", "")}
                </option>
              ))}
            </select>
          </div>
        )}
      </div>

      {/* Disclaimer */}
      <aside
        className="rounded-xl border border-warn/50 bg-warn/10 px-4 py-3 text-sm text-warn"
        role="note"
      >
        ⚠ Research baselines — price returns exclude dividends and do not reflect execution costs,
        taxes or slippage beyond the paper-mode adverse rounding. Not a live-trading signal.
      </aside>

      {summaryQ.isPending && <p className="text-muted-foreground text-sm">Loading…</p>}
      {summaryQ.error && <p className="text-loss text-sm">{summaryQ.error.message}</p>}
      {!summaryQ.isPending && allRows.length === 0 && (
        <p className="text-muted-foreground">
          No runs yet. Use Admin → Backtest runner to create one.
        </p>
      )}

      {filteredRows.length > 0 && (
        <div className="grid gap-5 lg:grid-cols-[220px_1fr]">
          {/* Left: strategy list */}
          <StrategyList rows={filteredRows} selectedId={selectedId} onSelect={setSelectedId} />
          {/* Right: detail or consolidated table */}
          <div className="min-w-0 space-y-5">
            {selectedId != null ? (
              <RunDetail run={filteredRows.find((r) => r.id === selectedId) ?? filteredRows[0]!} />
            ) : (
              <ComparisonTable rows={filteredRows} onSelect={setSelectedId} />
            )}
          </div>
        </div>
      )}

      {/* Analytics filters info */}
      <section className="rounded-xl border bg-card/50 px-5 py-4 text-sm space-y-2">
        <p className="font-medium">Coming analytics filters</p>
        <div className="grid gap-2 sm:grid-cols-2 text-muted-foreground">
          <div>
            <p className="font-medium text-foreground">Available now (add more stocks to unlock)</p>
            <ul className="mt-1 list-disc list-inside space-y-0.5">
              <li>Filter by symbol (dropdown above)</li>
              <li>Filter by strategy / engine version</li>
              <li>Sort by net return, profit factor, win rate</li>
              <li>Nifty 50 constituent vs. mid/small cap</li>
            </ul>
          </div>
          <div>
            <p className="font-medium text-foreground">Needs data (Phase 2)</p>
            <ul className="mt-1 list-disc list-inside space-y-0.5">
              <li>
                <strong>Beta</strong> — computable from stored NIFTY + stock daily returns (rolling
                1Y/2Y)
              </li>
              <li>
                <strong>PE ratio</strong> — needs quarterly EPS data (not in DB)
              </li>
              <li>
                <strong>Sector</strong> — needs NSE sector classification
              </li>
              <li>
                <strong>Market cap</strong> — needs share count + price
              </li>
            </ul>
          </div>
        </div>
      </section>
    </div>
  );
}
