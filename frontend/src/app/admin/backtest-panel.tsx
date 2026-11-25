"use client";

import { useQuery } from "@tanstack/react-query";
import { useCallback, useId, useMemo, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { rankSymbols } from "@/components/stock-search";
import {
  backtestStrategies,
  createRun,
  fetchLastVerifiedSession,
  type parseResult,
  type parseStrategies,
} from "@/lib/backtest";
import { fetchSymbols, type ChartSymbol } from "@/lib/charts";
import { formatRupees } from "@/lib/format";

type Strategy = ReturnType<typeof parseStrategies>[number];
type RunResult = ReturnType<typeof parseResult>;

type RunEntry = {
  specId: string;
  status: "pending" | "running" | "done" | "failed";
  net: number | null;
  trades: number | null;
  runId: number | null;
  error: string | null;
};

const STRATEGY_LABELS: Record<string, string> = {
  year_breakout_long: "Year Breakout",
  ema_golden_cross_long: "EMA Golden Cross",
  rsi_bounce_long: "RSI Bounce",
  bollinger_squeeze_long: "Bollinger Squeeze",
  relative_strength_long: "Relative Strength",
};

function strategyLabel(s: Strategy) {
  return `${STRATEGY_LABELS[s.strategyId] ?? s.strategyId} v${s.revision}`;
}

/** Yesterday in YYYY-MM-DD (engine requires end_day < today). */
function yesterday() {
  const d = new Date();
  d.setDate(d.getDate() - 1);
  return d.toISOString().slice(0, 10);
}

const fieldClass = "rounded-md border border-border bg-background px-2 py-1.5 text-sm w-full";

function StatusBadge({ s }: { s: RunEntry["status"] }) {
  const map: Record<RunEntry["status"], { text: string; cls: string }> = {
    pending: { text: "– queued", cls: "text-muted-foreground" },
    running: { text: "● running", cls: "text-primary" },
    done: { text: "✓ done", cls: "text-gain" },
    failed: { text: "✕ failed", cls: "text-loss" },
  };
  const { text, cls } = map[s];
  return <span className={cls}>{text}</span>;
}

/** Inline combobox that resolves to a full NSE:SYMBOL string. */
function SymbolInput({
  value,
  onChange,
  disabled,
}: {
  value: string;
  onChange: (v: string) => void;
  disabled: boolean;
}) {
  const listId = useId();
  const symbolsQ = useQuery({ queryKey: ["symbols"], queryFn: fetchSymbols, staleTime: 300_000 });
  // Display just the trading symbol, e.g. "RELIANCE"; full value stored in parent
  const display = value.startsWith("NSE:") ? value.slice(4) : value;
  const [inputText, setInputText] = useState(display);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const committed = useRef(false);

  const matches = useMemo(
    () => rankSymbols(symbolsQ.data ?? [], inputText),
    [symbolsQ.data, inputText],
  );

  const pick = useCallback(
    (s: ChartSymbol) => {
      committed.current = true;
      setInputText(s.tradingsymbol);
      setOpen(false);
      onChange(s.symbol);
    },
    [onChange],
  );

  return (
    <div className="relative">
      <input
        role="combobox"
        aria-expanded={open}
        aria-controls={listId}
        className={fieldClass}
        placeholder={symbolsQ.isPending ? "Loading…" : "e.g. RELIANCE"}
        value={inputText}
        disabled={disabled}
        onChange={(e) => {
          committed.current = false;
          const t = e.target.value.toUpperCase();
          setInputText(t);
          setOpen(true);
          setActive(0);
          // Allow free-form NSE:XXX entry too
          onChange(t.startsWith("NSE:") ? t : `NSE:${t}`);
        }}
        onFocus={() => setOpen(true)}
        onBlur={() => setTimeout(() => setOpen(false), 150)}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") setActive((a) => Math.min(a + 1, matches.length - 1));
          else if (e.key === "ArrowUp") setActive((a) => Math.max(a - 1, 0));
          else if (e.key === "Enter" && matches[active]) pick(matches[active]);
          else if (e.key === "Escape") setOpen(false);
        }}
      />
      {open && matches.length > 0 && (
        <ul
          id={listId}
          role="listbox"
          className="absolute z-50 mt-1 max-h-60 w-full overflow-auto rounded-md border bg-popover text-sm text-popover-foreground shadow-lg"
        >
          {matches.map((s, i) => (
            <li
              key={s.symbol}
              role="option"
              aria-selected={i === active}
              className={`flex cursor-pointer justify-between px-3 py-1.5 ${
                i === active ? "bg-accent text-accent-foreground" : "hover:bg-muted"
              }`}
              onMouseDown={(e) => {
                e.preventDefault();
                pick(s);
              }}
            >
              <span className="font-medium">{s.tradingsymbol}</span>
              <span className="text-muted-foreground text-xs">{s.exchange}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function BacktestPanel() {
  const strategies = useQuery({
    queryKey: ["backtest-strategies"],
    queryFn: backtestStrategies,
    staleTime: Infinity,
  });
  const lastSession = useQuery({
    queryKey: ["backtest-last-session"],
    queryFn: fetchLastVerifiedSession,
    staleTime: 300_000,
  });

  const specs = useMemo(() => strategies.data ?? [], [strategies.data]);
  const v2Ids = useMemo(() => new Set(specs.filter((s) => s.isV2).map((s) => s.id)), [specs]);

  const [symbol, setSymbol] = useState("NSE:");
  const [startDay, setStartDay] = useState("2023-01-01");
  const [endDay, setEndDay] = useState(yesterday);
  // Sync end date to last verified session once loaded
  useMemo(() => {
    if (lastSession.data) setEndDay(lastSession.data);
  }, [lastSession.data]);
  const [capitalRs, setCapitalRs] = useState("100000");
  const [quantity, setQuantity] = useState("10");
  const [token, setToken] = useState("");
  const [checked, setChecked] = useState<Set<string>>(v2Ids);
  const [runs, setRuns] = useState<RunEntry[]>([]);
  const [busy, setBusy] = useState(false);

  const effectiveChecked = checked.size === 0 && specs.length > 0 ? v2Ids : checked;

  const toggle = useCallback(
    (id: string) => {
      setChecked((prev) => {
        const next = new Set(prev.size === 0 ? v2Ids : prev);
        if (next.has(id)) next.delete(id);
        else next.add(id);
        return next;
      });
    },
    [v2Ids],
  );

  const selectAll = () => setChecked(new Set(specs.map((s) => s.id)));
  const selectNone = () => setChecked(new Set());
  const selectV2 = () => setChecked(new Set(v2Ids));

  const capitalPaisa = Math.round(Number(capitalRs) * 100);
  const qty = Number(quantity);
  const symbolOk = /^NSE:[A-Z0-9&_.-]{1,64}$/.test(symbol.trim());
  const canRun =
    symbolOk &&
    startDay < endDay &&
    capitalPaisa > 0 &&
    token.trim().length > 0 &&
    effectiveChecked.size > 0 &&
    !busy;

  async function triggerRuns(specIds: string[]) {
    if (!canRun) return;
    setBusy(true);
    const initial: RunEntry[] = specIds.map((id) => ({
      specId: id,
      status: "pending",
      net: null,
      trades: null,
      runId: null,
      error: null,
    }));
    setRuns(initial);

    const update = (specId: string, patch: Partial<RunEntry>) =>
      setRuns((prev) => prev.map((r) => (r.specId === specId ? { ...r, ...patch } : r)));

    const spec = (id: string) => specs.find((s) => s.id === id)!;

    await Promise.allSettled(
      specIds.map(async (id) => {
        update(id, { status: "running" });
        try {
          const result: RunResult = await createRun(
            {
              identifier: id,
              symbol: symbol.trim(),
              startDay,
              endDay,
              capitalPaisa,
              quantity: spec(id).isV2 ? 0 : qty,
            },
            token.trim(),
          );
          update(id, {
            status: "done",
            net: result.metrics?.net ?? null,
            trades: result.metrics?.trades ?? null,
            runId: result.run.id,
          });
        } catch (err) {
          update(id, {
            status: "failed",
            error: err instanceof Error ? err.message : "Unknown error",
          });
        }
      }),
    );

    setBusy(false);
  }

  const selectedIds = [...effectiveChecked].filter((id) => specs.some((s) => s.id === id));

  return (
    <div className="space-y-4">
      {/* Form */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
        <div className="col-span-2 grid gap-1 text-sm sm:col-span-1">
          <label htmlFor="bt-symbol">Symbol</label>
          <SymbolInput value={symbol} onChange={setSymbol} disabled={busy} />
          {symbol && !symbolOk && (
            <span className="text-xs text-loss">Must be NSE:SYMBOL format</span>
          )}
        </div>
        <label className="grid gap-1 text-sm">
          Start date
          <input
            type="date"
            className={fieldClass}
            value={startDay}
            onChange={(e) => setStartDay(e.target.value)}
            disabled={busy}
          />
        </label>
        <div className="grid gap-1 text-sm">
          <label>
            End date
            {lastSession.data && (
              <span className="ml-2 text-xs text-muted-foreground">
                last verified: {lastSession.data}
              </span>
            )}
          </label>
          <input
            type="date"
            className={fieldClass}
            value={endDay}
            max={lastSession.data ?? yesterday()}
            onChange={(e) => setEndDay(e.target.value)}
            disabled={busy}
          />
        </div>
        <label className="grid gap-1 text-sm">
          Capital (₹)
          <input
            type="number"
            min={1}
            className={fieldClass}
            value={capitalRs}
            onChange={(e) => setCapitalRs(e.target.value)}
            disabled={busy}
          />
        </label>
        <label className="grid gap-1 text-sm">
          Shares (v1 only)
          <input
            type="number"
            min={1}
            max={1000000}
            className={fieldClass}
            value={quantity}
            onChange={(e) => setQuantity(e.target.value)}
            disabled={busy}
          />
        </label>
        <label className="col-span-2 grid gap-1 text-sm">
          Admin API token
          <input
            type="password"
            autoComplete="off"
            className={fieldClass}
            value={token}
            onChange={(e) => setToken(e.target.value)}
            disabled={busy}
          />
        </label>
      </div>

      {/* Strategy picker */}
      {strategies.isPending && <p className="text-muted-foreground text-sm">Loading strategies…</p>}
      {strategies.error && (
        <p className="text-loss text-sm">Could not load strategies: {strategies.error.message}</p>
      )}
      {specs.length > 0 && (
        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm font-medium">Strategies</span>
            <button
              onClick={selectV2}
              className="text-muted-foreground hover:text-foreground text-xs underline"
            >
              v2 only
            </button>
            <button
              onClick={selectAll}
              className="text-muted-foreground hover:text-foreground text-xs underline"
            >
              all
            </button>
            <button
              onClick={selectNone}
              className="text-muted-foreground hover:text-foreground text-xs underline"
            >
              none
            </button>
          </div>
          <div className="grid grid-cols-2 gap-x-6 gap-y-1 sm:grid-cols-3 lg:grid-cols-5">
            {specs.map((s) => (
              <label key={s.id} className="flex cursor-pointer items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={effectiveChecked.has(s.id)}
                  onChange={() => toggle(s.id)}
                  disabled={busy}
                />
                <span className={s.isV2 ? "" : "text-muted-foreground"}>{strategyLabel(s)}</span>
              </label>
            ))}
          </div>
        </div>
      )}

      {/* Actions */}
      <div className="flex flex-wrap gap-2">
        <Button size="sm" disabled={!canRun} onClick={() => void triggerRuns(selectedIds)}>
          Run selected ({selectedIds.length})
        </Button>
        <Button
          size="sm"
          variant="outline"
          disabled={!canRun || specs.length === 0}
          onClick={() => {
            selectAll();
            void triggerRuns(specs.map((s) => s.id));
          }}
        >
          Run all ({specs.length})
        </Button>
      </div>

      {/* Results table */}
      {runs.length > 0 && (
        <div className="overflow-x-auto rounded-lg border">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b bg-muted/40 text-left text-xs">
                <th className="p-2 font-medium">Strategy</th>
                <th className="p-2 font-medium">Status</th>
                <th className="p-2 font-medium">Net P&L</th>
                <th className="p-2 font-medium">Closed trades</th>
                <th className="p-2 font-medium">Detail</th>
              </tr>
            </thead>
            <tbody>
              {runs.map((r) => {
                const s = specs.find((sp) => sp.id === r.specId);
                return (
                  <tr key={r.specId} className="border-b last:border-0">
                    <td className="p-2 font-medium">{s ? strategyLabel(s) : r.specId}</td>
                    <td className="p-2">
                      <StatusBadge s={r.status} />
                    </td>
                    <td className="p-2">
                      {r.net !== null ? (
                        <span className={r.net >= 0 ? "text-gain" : "text-loss"}>
                          {r.net >= 0 ? "▲" : "▼"} {formatRupees(Math.abs(r.net))}
                        </span>
                      ) : (
                        "—"
                      )}
                    </td>
                    <td className="p-2">{r.trades ?? "—"}</td>
                    <td className="p-2 text-xs text-muted-foreground">
                      {r.error ?? (r.runId !== null ? `run #${r.runId}` : "—")}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
