"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { ChartNoAxesCombined, Minus, Plus, RefreshCw, Trash2 } from "lucide-react";
import Link from "next/link";
import { useEffect, useId, useState, type FormEvent, type ReactNode } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  XAxis,
  YAxis,
} from "recharts";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ChartContainer, ChartTooltip, ChartTooltipContent } from "@/components/ui/chart";
import { Input } from "@/components/ui/input";
import {
  basisPoints,
  fetchOptions,
  retryAnalytics,
  type LiquidityAssessment,
  type OptionContract,
  type OptionExpiry,
  type PricingInputs,
} from "@/lib/analytics";
import {
  computePayoff,
  fetchStrategyCatalog,
  type LegInput,
  type OptionType,
  type Side,
} from "@/lib/options";
import {
  formatDecimal,
  formatInt,
  formatIstDateTime,
  formatPct,
  formatPrice,
  formatRupees,
} from "@/lib/format";
import { fetchTicks } from "@/lib/ticks";

const INDICES = ["NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY"];

function item(value: number | null, format: (v: number) => string = formatDecimal) {
  return value === null ? "—" : format(value);
}
function pct(value: number) {
  return formatPct(value, 2);
}
function list(strikes: number[] | null) {
  return strikes && strikes.length > 0 ? strikes.map(formatPrice).join(" / ") : "—";
}

function Metric({ label, value, note }: { label: string; value: ReactNode; note?: string }) {
  return (
    <div className="min-w-0 bg-card px-3 py-2.5 sm:px-4">
      <dt className="text-xs font-medium text-muted-foreground">{label}</dt>
      <dd className="mt-1 text-lg font-semibold tabular-nums break-words">
        {value}
        {note && (
          <span className="mt-0.5 block text-xs font-normal text-muted-foreground">{note}</span>
        )}
      </dd>
    </div>
  );
}

type Tab = "chain" | "builder";

/** A leg prefilled from a live chain quote, carried from the Chain tab into the builder. */
export type PendingLeg = { leg: LegDraft; note: string };

export function OptionsWorkspace() {
  const [tab, setTab] = useState<Tab>("chain");
  const [pendingLeg, setPendingLeg] = useState<PendingLeg | null>(null);

  return (
    <div className="flex min-w-0 flex-col gap-4">
      <nav className="flex gap-1 rounded-xl border bg-card p-1 w-fit" aria-label="Options tabs">
        {(["chain", "builder"] as Tab[]).map((t) => (
          <button
            key={t}
            onClick={() => setTab(t)}
            className={`rounded-lg px-4 py-1.5 text-sm font-medium transition-colors ${
              tab === t
                ? "bg-primary text-primary-foreground"
                : "text-muted-foreground hover:text-foreground"
            }`}
          >
            {t === "chain" ? "Chain analytics" : "Strategy builder"}
          </button>
        ))}
      </nav>
      {tab === "chain" ? (
        <ChainTab
          onUseInBuilder={(pending) => {
            setPendingLeg(pending);
            setTab("builder");
          }}
        />
      ) : (
        <StrategyBuilderTab
          pendingLeg={pendingLeg}
          onConsumePendingLeg={() => setPendingLeg(null)}
        />
      )}
    </div>
  );
}

// ─── Chain analytics tab (unchanged logic) ────────────────────────────────────

function ChainTab({ onUseInBuilder }: { onUseInBuilder: (pending: PendingLeg) => void }) {
  const listId = useId();
  const [symbolInput, setSymbolInput] = useState("NIFTY");
  const [rate, setRate] = useState("");
  const [dividend, setDividend] = useState("");
  const [selection, setSelection] = useState<{ symbol: string; pricing: PricingInputs }>({
    symbol: "NIFTY",
    pricing: {},
  });
  const [inputError, setInputError] = useState<string | null>(null);

  const catalog = useQuery({
    queryKey: ["ticks-status"],
    queryFn: () => fetchTicks(),
    staleTime: 60_000,
    retry: false,
  });
  const choices = [
    ...new Set([...INDICES, ...(catalog.data?.chain.latest.map((r) => r.underlying) ?? [])]),
  ];
  const report = useQuery({
    queryKey: ["fintrack-options", selection.symbol, selection.pricing],
    queryFn: ({ signal }) => fetchOptions(selection.symbol, selection.pricing, signal),
    retry: retryAnalytics,
    staleTime: 30_000,
    refetchInterval: (q) => (q.state.error ? false : 60_000),
    refetchIntervalInBackground: false,
  });

  const apply = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    try {
      const symbol = symbolInput.trim().toUpperCase();
      if (!symbol || symbol.length > 80) throw new Error("Enter an underlying symbol.");
      const rateBps = basisPoints(rate, -2000, 5000);
      const dividendBps = basisPoints(dividend, 0, 5000);
      setInputError(null);
      if (
        symbol === selection.symbol &&
        rateBps === selection.pricing.rateBps &&
        dividendBps === selection.pricing.dividendBps
      ) {
        void report.refetch();
      } else {
        setSelection({ symbol, pricing: { rateBps, dividendBps } });
      }
    } catch (error) {
      setInputError(error instanceof Error ? error.message : String(error));
    }
  };

  return (
    <div className="flex min-w-0 flex-col gap-4">
      <form onSubmit={apply} className="rounded-xl border bg-card p-3 sm:p-4">
        <div className="grid gap-3 sm:grid-cols-[minmax(9rem,1fr)_minmax(8rem,1fr)_minmax(8rem,1fr)_auto] sm:items-end">
          <label className="grid gap-1 text-xs font-medium">
            Underlying
            <Input
              list={listId}
              value={symbolInput}
              onChange={(e) => setSymbolInput(e.target.value)}
              maxLength={80}
              type="text"
            />
            <datalist id={listId}>
              {choices.map((name) => (
                <option key={name} value={name} />
              ))}
            </datalist>
          </label>
          <label className="grid gap-1 text-xs font-medium">
            Risk-free rate (%)
            <Input
              value={rate}
              onChange={(e) => setRate(e.target.value)}
              inputMode="decimal"
              placeholder="Backend setting"
              maxLength={8}
            />
          </label>
          <label className="grid gap-1 text-xs font-medium">
            Dividend yield (%)
            <Input
              value={dividend}
              onChange={(e) => setDividend(e.target.value)}
              inputMode="decimal"
              placeholder="Backend setting"
              maxLength={8}
            />
          </label>
          <Button type="submit">
            <RefreshCw data-icon="inline-start" aria-hidden /> Apply
          </Button>
        </div>
        {inputError ? (
          <p className="mt-2 text-sm text-loss" role="alert">
            {inputError}
          </p>
        ) : (
          <p className="mt-2 text-xs text-muted-foreground">
            IV and Greeks need both pricing assumptions.
          </p>
        )}
      </form>
      {report.isPending ? (
        <p className="text-sm text-muted-foreground" role="status">
          Loading the saved chain for {selection.symbol}…
        </p>
      ) : report.error ? (
        <p className="rounded-xl border bg-card p-4 text-sm text-muted-foreground" role="status">
          {report.error.message}
        </p>
      ) : report.data.status === "no_snapshot" ? (
        <div className="rounded-xl border bg-card p-5">
          <h2 className="flex items-center gap-2 font-semibold">
            <ChartNoAxesCombined size={18} className="text-primary" aria-hidden /> No saved option
            chain for {selection.symbol}
          </h2>
          <p className="mt-1 text-sm text-muted-foreground">
            Analytics will appear after Kite records a snapshot for this underlying.
          </p>
        </div>
      ) : (
        <Snapshot key={selection.symbol} report={report.data} onUseInBuilder={onUseInBuilder} />
      )}
    </div>
  );
}

type SnapshotReport = Exclude<Awaited<ReturnType<typeof fetchOptions>>, { status: "no_snapshot" }>;

/** A contract plus the chain context needed to compare it or hand it to the builder. */
type ComparedContract = {
  id: string;
  underlying: string;
  snapshotAt: string;
  stale: boolean;
  expiryDate: string;
  row: OptionContract;
};

function compareId(expiryDate: string, row: OptionContract): string {
  return `${expiryDate}-${row.strike}-${row.type}`;
}

function contractToLeg(c: ComparedContract): PendingLeg {
  const premium = c.row.midpointTwice === null ? "" : (c.row.midpointTwice / 200).toFixed(2);
  const leg: LegDraft = {
    option_type: c.row.type === "CE" ? "call" : "put",
    side: "buy",
    strike: (c.row.strike / 100).toString(),
    premium,
    quantity: "1",
    lot_size: "1",
  };
  const asOf = formatIstDateTime(c.snapshotAt);
  const note = premium
    ? `${c.underlying} ${formatPrice(c.row.strike)} ${leg.option_type} — live mid as of ${asOf}` +
      (c.stale ? " (stale snapshot)" : "") +
      ". Confirm lot size and side before computing."
    : `${c.underlying} ${formatPrice(c.row.strike)} ${leg.option_type} — no live quote as of ${asOf}; enter premium manually.`;
  return { leg, note };
}

function Snapshot({
  report,
  onUseInBuilder,
}: {
  report: SnapshotReport;
  onUseInBuilder: (pending: PendingLeg) => void;
}) {
  const [expiryDate, setExpiry] = useState("");
  const [compared, setCompared] = useState<Map<string, ComparedContract>>(new Map());
  const toggleCompare = (expiryDate: string, row: OptionContract) => {
    const id = compareId(expiryDate, row);
    setCompared((prev) => {
      const next = new Map(prev);
      if (next.has(id)) {
        next.delete(id);
      } else if (next.size < 4) {
        next.set(id, {
          id,
          underlying: report.underlying,
          snapshotAt: report.asOf,
          stale: report.stale,
          expiryDate,
          row,
        });
      }
      return next;
    });
  };
  const current =
    report.expiries.find((expiry) => expiry.date === expiryDate) ?? report.expiries[0];
  let rankNote = `${formatInt(report.rank.observations)} comparable sessions`;
  if (report.rank.current === null) rankNote = "No comparable current IV";
  else if (report.rank.observations < report.rank.minimum) {
    rankNote = `${report.rank.observations} of ${report.rank.minimum} comparable sessions`;
  } else if (report.rank.pct === null) rankNote = "No variation in observed IV";

  return (
    <div className="flex min-w-0 flex-col gap-4">
      <section aria-label="Snapshot overview" className="rounded-xl border bg-card">
        <div className="flex flex-wrap items-center justify-between gap-2 p-3 sm:px-4">
          <div>
            <h2 className="font-semibold">{report.underlying}</h2>
            <p className="text-xs text-muted-foreground">
              Snapshot · {formatIstDateTime(report.asOf)} · Captured strikes only
            </p>
          </div>
          <div className="flex gap-1.5">
            {report.status !== "ok" && (
              <Badge variant="outline" className="text-warn">
                {report.status === "partial" ? "Partial snapshot" : "Snapshot error"}
              </Badge>
            )}
            {report.stale && (
              <Badge variant="outline" className="text-warn">
                Stale snapshot
              </Badge>
            )}
            {!INDICES.includes(report.underlying) && (
              <Link
                href={`/positions?tab=paper&symbol=${encodeURIComponent(`NSE:${report.underlying}`)}`}
                className="text-sm text-primary underline-offset-2 hover:underline"
              >
                Open {report.underlying} in Paper trading
              </Link>
            )}
          </div>
        </div>
        <dl className="grid grid-cols-2 gap-px border-t bg-border lg:grid-cols-4">
          <Metric label="Spot" value={item(report.spot, formatPrice)} />
          <Metric
            label="Near-month future"
            value={item(report.future, formatPrice)}
            note={report.futureExpiry ?? undefined}
          />
          <Metric label={`${report.rank.days}-day IV`} value={item(report.rank.current, pct)} />
          <Metric label="IV rank" value={item(report.rank.pct, pct)} note={rankNote} />
        </dl>
        <div className="flex flex-wrap gap-x-5 gap-y-1 border-t p-3 text-xs text-muted-foreground sm:px-4">
          <span>Risk-free rate {report.rateBps === null ? "—" : pct(report.rateBps / 100)}</span>
          <span>
            Dividend yield {report.dividendBps === null ? "—" : pct(report.dividendBps / 100)}
          </span>
          {report.previousAsOf && (
            <span>Daily OI compared with {formatIstDateTime(report.previousAsOf)}</span>
          )}
          <span>
            Intraday OI compared with{" "}
            {report.intradayPreviousAsOf
              ? formatIstDateTime(report.intradayPreviousAsOf)
              : "no earlier snapshot"}
            {report.intradayComparisonStale ? " · comparison delayed" : ""}
          </span>
        </div>
      </section>
      {current ? (
        <section aria-label="Expiry analytics" className="min-w-0 rounded-xl border bg-card">
          <div className="flex flex-wrap items-center justify-between gap-2 p-3 sm:px-4">
            <div>
              <h2 className="font-semibold">Expiry analytics</h2>
              <p className="text-xs text-muted-foreground">
                {current.days > 0
                  ? `${formatDecimal(current.days, 1)} calendar days to expiry`
                  : "Expired"}
              </p>
            </div>
            <label className="flex items-center gap-2 text-sm">
              Expiry
              <select
                value={current.date}
                onChange={(e) => setExpiry(e.target.value)}
                className="h-8 rounded-lg border border-input bg-background px-2 text-sm focus-visible:outline-ring"
              >
                {report.expiries.map((expiry) => (
                  <option key={expiry.date}>{expiry.date}</option>
                ))}
              </select>
            </label>
          </div>
          <dl className="grid grid-cols-2 gap-px border-y bg-border lg:grid-cols-5">
            <Metric label="Put/call OI" value={item(current.pcrOI)} />
            <Metric label="Put/call volume" value={item(current.pcrVolume)} />
            <Metric label="Max pain" value={list(current.maxPain)} />
            <Metric
              label="Gross gamma wall"
              value={list(current.gammaWall?.strikes ?? null)}
              note={
                current.gammaWall
                  ? `${formatRupees(current.gammaWall.exposure)} per 1% move`
                  : undefined
              }
            />
            <Metric label="ATM IV" value={item(current.atmIV, pct)} />
          </dl>
          {!current.complete && (
            <p className="px-4 pt-3 text-xs text-warn">
              Incomplete call and put pairs. Chain-wide metrics are unavailable.
            </p>
          )}
          <OpenInterest expiry={current} />
          <ChainTable
            expiry={current}
            compared={compared}
            onToggleCompare={(row) => toggleCompare(current.date, row)}
          />
        </section>
      ) : (
        <p className="text-sm text-muted-foreground">This snapshot has no stored contracts.</p>
      )}
      {compared.size > 0 && (
        <ComparisonTray
          items={[...compared.values()]}
          onRemove={(id) =>
            setCompared((prev) => {
              const next = new Map(prev);
              next.delete(id);
              return next;
            })
          }
          onUseInBuilder={(c) => onUseInBuilder(contractToLeg(c))}
        />
      )}
    </div>
  );
}

function OpenInterest({ expiry }: { expiry: OptionExpiry }) {
  const strikes = new Map<number, { strike: number; CE: number | null; PE: number | null }>();
  for (const row of expiry.contracts) {
    const entry = strikes.get(row.strike) ?? { strike: row.strike, CE: null, PE: null };
    entry[row.type] = row.oi;
    strikes.set(row.strike, entry);
  }
  const data = [...strikes.values()].sort((a, b) => a.strike - b.strike);
  if (!data.some((row) => row.CE !== null || row.PE !== null)) return null;
  return (
    <div className="p-3 sm:p-4">
      <h3 className="mb-2 text-sm font-medium">Open interest by strike</h3>
      <div className="mb-2 flex gap-4 text-xs text-muted-foreground">
        <span className="flex items-center gap-1.5">
          <span aria-hidden className="size-2 rounded-sm bg-[var(--chart-1)]" />
          Calls
        </span>
        <span className="flex items-center gap-1.5">
          <span aria-hidden className="size-2 rounded-sm bg-[var(--chart-2)]" />
          Puts
        </span>
      </div>
      <ChartContainer
        config={{
          CE: { label: "Calls", color: "var(--chart-1)" },
          PE: { label: "Puts", color: "var(--chart-2)" },
        }}
        className="h-52 w-full aspect-auto"
      >
        <BarChart data={data} accessibilityLayer>
          <CartesianGrid vertical={false} />
          <XAxis
            dataKey="strike"
            tickFormatter={(v) => (Number.isInteger(v) ? formatPrice(v) : "")}
            minTickGap={34}
            tickLine={false}
          />
          <YAxis tickFormatter={formatInt} width={82} tickLine={false} />
          <ChartTooltip
            content={
              <ChartTooltipContent
                labelFormatter={(v) => {
                  const n = Number(v);
                  return Number.isInteger(n) ? formatPrice(n) : "";
                }}
              />
            }
          />
          <Bar
            dataKey="CE"
            fill="var(--color-CE)"
            isAnimationActive={false}
            radius={[2, 2, 0, 0]}
          />
          <Bar
            dataKey="PE"
            fill="var(--color-PE)"
            isAnimationActive={false}
            radius={[2, 2, 0, 0]}
          />
        </BarChart>
      </ChartContainer>
    </div>
  );
}

const REASON: Record<string, string> = {
  expired: "Expired",
  missing_or_crossed_quote: "Missing or crossed bid/ask",
  missing_spot: "Spot price unavailable",
  pricing_inputs_required: "Rate and dividend yield required",
  premium_outside_model_bounds: "Premium outside model bounds",
};

const LIQUIDITY_LABEL: Record<LiquidityAssessment, string> = {
  good: "Good",
  adequate: "Adequate",
  thin: "Thin",
  unavailable: "Unavailable",
};
const LIQUIDITY_COLOR: Record<LiquidityAssessment, string> = {
  good: "text-gain",
  adequate: "text-foreground",
  thin: "text-warn",
  unavailable: "text-muted-foreground",
};

function LiquidityBadge({ liquidity }: { liquidity: OptionContract["liquidity"] }) {
  const title =
    liquidity.spreadBps === null
      ? "Spread unavailable"
      : `Spread ${formatDecimal(liquidity.spreadBps, 1)} bps · OI ${item(liquidity.oi, formatInt)} · Volume ${item(liquidity.volume, formatInt)}`;
  return (
    <span className={`text-xs font-medium ${LIQUIDITY_COLOR[liquidity.assessment]}`} title={title}>
      {LIQUIDITY_LABEL[liquidity.assessment]}
    </span>
  );
}

function ContractRow({
  row,
  compared,
  onToggleCompare,
}: {
  row: OptionContract;
  compared: boolean;
  onToggleCompare: () => void;
}) {
  const g = row.greeks;
  const change = row.oiChange;
  const pattern = row.pattern?.replaceAll("_", " ").replace(" oi ", " OI ");
  return (
    <tr className={`border-t hover:bg-muted/30 ${compared ? "bg-primary/5" : ""}`}>
      <td className="p-2 text-left">
        <input
          type="checkbox"
          checked={compared}
          onChange={onToggleCompare}
          aria-label={`Compare ${formatPrice(row.strike)} ${row.type === "CE" ? "call" : "put"}`}
        />
      </td>
      <th scope="row" className="p-2 text-left font-medium tabular-nums">
        {formatPrice(row.strike)}
      </th>
      <td className="p-2 text-left">{row.type === "CE" ? "Call" : "Put"}</td>
      <td
        className="p-2"
        title={`Bid ${item(row.bid, formatPrice)} · Ask ${item(row.ask, formatPrice)}`}
      >
        {item(row.midpointTwice, (v) => formatDecimal(v / 200, 3))}
      </td>
      <td className="p-2">{item(row.oi, formatInt)}</td>
      <td
        className={`p-2 ${change && change > 0 ? "text-gain" : change && change < 0 ? "text-loss" : ""}`}
        title={pattern}
      >
        {change && change > 0 ? "+" : ""}
        {item(change, formatInt)}
      </td>
      <td className="p-2">{item(row.intradayOiChange, formatInt)}</td>
      <td className="p-2">{item(row.volume, formatInt)}</td>
      <td className="p-2">
        <LiquidityBadge liquidity={row.liquidity} />
      </td>
      <td className="p-2">{item(row.iv, pct)}</td>
      <td className="p-2">{item(g?.delta ?? null, (v) => formatDecimal(v, 4))}</td>
      <td className="p-2">{item(g?.gamma ?? null, (v) => formatDecimal(v * 100, 6))}</td>
      <td className="p-2">{item(g?.theta ?? null, (v) => formatDecimal(v / 100, 4))}</td>
      <td className="p-2">{item(g?.vega ?? null, (v) => formatDecimal(v / 100, 4))}</td>
      <td className="p-2">{item(g?.rho ?? null, (v) => formatDecimal(v / 100, 4))}</td>
      <td className="p-2 text-left text-muted-foreground">
        {row.reason ? (REASON[row.reason] ?? "Model value unavailable") : (pattern ?? "—")}
      </td>
    </tr>
  );
}

function ChainTable({
  expiry,
  compared,
  onToggleCompare,
}: {
  expiry: OptionExpiry;
  compared: Map<string, ComparedContract>;
  onToggleCompare: (row: OptionContract) => void;
}) {
  if (expiry.contracts.length === 0)
    return <p className="px-4 py-3 text-sm text-muted-foreground">No contracts for this expiry.</p>;
  return (
    <div className="border-t">
      <div className="flex items-baseline justify-between gap-2 px-3 py-2 sm:px-4">
        <h3 className="text-sm font-medium">Captured contracts</h3>
        <p className="text-xs text-muted-foreground">
          {formatInt(expiry.contracts.length)} contracts · select up to 4 to compare
        </p>
      </div>
      <div
        className="overflow-x-auto"
        tabIndex={0}
        role="region"
        aria-label="Options contract table"
      >
        <table className="w-full text-right text-xs whitespace-nowrap tabular-nums">
          <thead className="bg-muted/60 text-muted-foreground">
            <tr>
              <th scope="col" className="p-2 text-left font-medium">
                Compare
              </th>
              <th scope="col" className="p-2 text-left font-medium">
                Strike
              </th>
              <th scope="col" className="p-2 text-left font-medium">
                Type
              </th>
              {[
                "Mid",
                "OI",
                "Δ OI daily",
                "Δ OI intraday",
                "Volume",
                "Liquidity",
                "IV",
                "Delta",
                "Gamma / ₹",
                "Theta ₹/day",
                "Vega ₹/pt",
                "Rho ₹/pt",
              ].map((heading) => (
                <th key={heading} scope="col" className="p-2 font-medium">
                  {heading}
                </th>
              ))}
              <th scope="col" className="p-2 text-left font-medium">
                Model / OI change
              </th>
            </tr>
          </thead>
          <tbody>
            {expiry.contracts.map((row) => {
              const id = compareId(expiry.date, row);
              return (
                <ContractRow
                  key={id}
                  row={row}
                  compared={compared.has(id)}
                  onToggleCompare={() => onToggleCompare(row)}
                />
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function ComparisonTray({
  items,
  onRemove,
  onUseInBuilder,
}: {
  items: ComparedContract[];
  onRemove: (id: string) => void;
  onUseInBuilder: (item: ComparedContract) => void;
}) {
  return (
    <section aria-label="Contract comparison" className="rounded-xl border bg-card p-3 sm:p-4">
      <div className="mb-3 flex items-baseline justify-between gap-2">
        <h2 className="text-sm font-semibold">Compare contracts</h2>
        <p className="text-xs text-muted-foreground">
          Live quotes as captured — freshness noted per contract.
        </p>
      </div>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {items.map((c) => {
          const g = c.row.greeks;
          return (
            <div key={c.id} className="rounded-lg border p-3 text-xs">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <p className="text-sm font-medium">
                    {formatPrice(c.row.strike)} {c.row.type === "CE" ? "Call" : "Put"}
                  </p>
                  <p className="text-muted-foreground">{c.expiryDate}</p>
                </div>
                <Button
                  variant="ghost"
                  size="icon"
                  className="size-6"
                  onClick={() => onRemove(c.id)}
                >
                  <Trash2 size={14} aria-hidden />
                  <span className="sr-only">Remove from comparison</span>
                </Button>
              </div>
              <dl className="mt-2 grid grid-cols-2 gap-y-1">
                <dt className="text-muted-foreground">Mid</dt>
                <dd className="text-right tabular-nums">
                  {item(c.row.midpointTwice, (v) => formatDecimal(v / 200, 2))}
                </dd>
                <dt className="text-muted-foreground">IV</dt>
                <dd className="text-right tabular-nums">{item(c.row.iv, pct)}</dd>
                <dt className="text-muted-foreground">Delta</dt>
                <dd className="text-right tabular-nums">
                  {item(g?.delta ?? null, (v) => formatDecimal(v, 4))}
                </dd>
                <dt className="text-muted-foreground">Theta ₹/day</dt>
                <dd className="text-right tabular-nums">
                  {item(g?.theta ?? null, (v) => formatDecimal(v / 100, 4))}
                </dd>
                <dt className="text-muted-foreground">Liquidity</dt>
                <dd className="text-right">
                  <LiquidityBadge liquidity={c.row.liquidity} />
                </dd>
              </dl>
              <p className="mt-2 text-muted-foreground">
                As of {formatIstDateTime(c.snapshotAt)}
                {c.stale ? " · stale snapshot" : ""}
              </p>
              <Button
                variant="outline"
                size="sm"
                className="mt-2 w-full"
                onClick={() => onUseInBuilder(c)}
              >
                Use in strategy builder
              </Button>
            </div>
          );
        })}
      </div>
    </section>
  );
}

// ─── Strategy builder tab ─────────────────────────────────────────────────────

type LegDraft = {
  option_type: OptionType;
  side: Side;
  strike: string; // ₹, converted to paisa on submit
  premium: string; // ₹
  quantity: string;
  lot_size: string;
};

function emptyLeg(): LegDraft {
  return {
    option_type: "call",
    side: "buy",
    strike: "",
    premium: "",
    quantity: "1",
    lot_size: "1",
  };
}

function parseLeg(d: LegDraft, idx: number): LegInput {
  const strike_rupees = parseFloat(d.strike);
  const premium_rupees = parseFloat(d.premium);
  const quantity = parseInt(d.quantity, 10);
  const lot_size = parseInt(d.lot_size, 10);
  if (!isFinite(strike_rupees) && d.option_type !== "stock")
    throw new Error(`Leg ${idx + 1}: strike must be a number.`);
  if (!isFinite(premium_rupees) || premium_rupees < 0)
    throw new Error(`Leg ${idx + 1}: premium must be a non-negative number.`);
  if (!Number.isInteger(quantity) || quantity < 1)
    throw new Error(`Leg ${idx + 1}: quantity must be a positive integer.`);
  if (!Number.isInteger(lot_size) || lot_size < 1)
    throw new Error(`Leg ${idx + 1}: lot size must be a positive integer.`);
  return {
    option_type: d.option_type,
    side: d.side,
    strike_paisa: d.option_type === "stock" ? 0 : Math.round(strike_rupees * 100),
    premium_paisa: Math.round(premium_rupees * 100),
    quantity,
    lot_size,
  };
}

const OUTLOOK_COLOR: Record<string, string> = {
  bullish: "text-gain",
  bearish: "text-loss",
  neutral: "text-muted-foreground",
  volatile: "text-warn",
};

function StrategyBuilderTab({
  pendingLeg,
  onConsumePendingLeg,
}: {
  pendingLeg: PendingLeg | null;
  onConsumePendingLeg: () => void;
}) {
  const catalogQuery = useQuery({
    queryKey: ["options-strategy-catalog"],
    queryFn: fetchStrategyCatalog,
    staleTime: Infinity,
  });

  const [legs, setLegs] = useState<LegDraft[]>([emptyLeg()]);
  const [spotInput, setSpotInput] = useState("");
  const [formError, setFormError] = useState<string | null>(null);
  const [liveLegNote, setLiveLegNote] = useState<string | null>(null);

  const payoffMutation = useMutation({
    mutationFn: ({ legs, spot_paisa }: { legs: LegInput[]; spot_paisa: number | null }) =>
      computePayoff(legs, spot_paisa),
  });

  // A contract sent from the Chain tab arrives here as a prefilled leg, appended once.
  useEffect(() => {
    if (!pendingLeg) return;
    setLegs((prev) => {
      const onlyEmpty = prev.length === 1 && prev[0]?.strike === "" && prev[0]?.premium === "";
      return onlyEmpty ? [pendingLeg.leg] : [...prev, pendingLeg.leg];
    });
    setLiveLegNote(pendingLeg.note);
    payoffMutation.reset();
    onConsumePendingLeg();
    // onConsumePendingLeg and payoffMutation are stable enough for this one-shot intake.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pendingLeg]);

  const addLeg = () => {
    if (legs.length < 8) setLegs((prev) => [...prev, emptyLeg()]);
  };
  const removeLeg = (idx: number) => setLegs((prev) => prev.filter((_, i) => i !== idx));
  const updateLeg = (idx: number, patch: Partial<LegDraft>) =>
    setLegs((prev) => prev.map((leg, i) => (i === idx ? { ...leg, ...patch } : leg)));

  const applyTemplate = (legsCount: number, type: string) => {
    // Pre-fill a template with legsCount empty legs typed for common structures
    const templates: Record<string, LegDraft[]> = {
      long_call: [{ ...emptyLeg(), option_type: "call", side: "buy" }],
      long_put: [{ ...emptyLeg(), option_type: "put", side: "buy" }],
      covered_call: [
        { ...emptyLeg(), option_type: "stock", side: "buy" },
        { ...emptyLeg(), option_type: "call", side: "sell" },
      ],
      protective_put: [
        { ...emptyLeg(), option_type: "stock", side: "buy" },
        { ...emptyLeg(), option_type: "put", side: "buy" },
      ],
      bull_call_spread: [
        { ...emptyLeg(), option_type: "call", side: "buy" },
        { ...emptyLeg(), option_type: "call", side: "sell" },
      ],
      bear_put_spread: [
        { ...emptyLeg(), option_type: "put", side: "buy" },
        { ...emptyLeg(), option_type: "put", side: "sell" },
      ],
      straddle: [
        { ...emptyLeg(), option_type: "call", side: "buy" },
        { ...emptyLeg(), option_type: "put", side: "buy" },
      ],
      short_straddle: [
        { ...emptyLeg(), option_type: "call", side: "sell" },
        { ...emptyLeg(), option_type: "put", side: "sell" },
      ],
      strangle: [
        { ...emptyLeg(), option_type: "put", side: "buy" },
        { ...emptyLeg(), option_type: "call", side: "buy" },
      ],
      short_strangle: [
        { ...emptyLeg(), option_type: "put", side: "sell" },
        { ...emptyLeg(), option_type: "call", side: "sell" },
      ],
      iron_condor: [
        { ...emptyLeg(), option_type: "put", side: "buy" },
        { ...emptyLeg(), option_type: "put", side: "sell" },
        { ...emptyLeg(), option_type: "call", side: "sell" },
        { ...emptyLeg(), option_type: "call", side: "buy" },
      ],
      iron_butterfly: [
        { ...emptyLeg(), option_type: "put", side: "buy" },
        { ...emptyLeg(), option_type: "put", side: "sell" },
        { ...emptyLeg(), option_type: "call", side: "sell" },
        { ...emptyLeg(), option_type: "call", side: "buy" },
      ],
    };
    const tpl = templates[type];
    setLegs(tpl ?? Array.from({ length: legsCount }, emptyLeg));
    setFormError(null);
    payoffMutation.reset();
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    setFormError(null);
    try {
      const parsed = legs.map(parseLeg);
      const spotPaisa = spotInput.trim() ? Math.round(parseFloat(spotInput) * 100) : null;
      if (spotInput.trim() && (!isFinite(spotPaisa!) || spotPaisa! <= 0)) {
        throw new Error("Spot price must be a positive number.");
      }
      payoffMutation.mutate(
        { legs: parsed, spot_paisa: spotPaisa ?? null },
        { onError: (err) => setFormError(err instanceof Error ? err.message : String(err)) },
      );
    } catch (err) {
      setFormError(err instanceof Error ? err.message : String(err));
    }
  };

  const result = payoffMutation.data;

  return (
    <div className="flex min-w-0 flex-col gap-4">
      {/* Strategy catalog */}
      {catalogQuery.data && (
        <section className="rounded-xl border bg-card p-3 sm:p-4">
          <h2 className="mb-3 text-sm font-semibold">Strategy templates</h2>
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {catalogQuery.data.map((s) => (
              <button
                key={s.id}
                onClick={() => applyTemplate(s.legs_count, s.id)}
                className="rounded-lg border p-3 text-left hover:bg-muted/40 transition-colors"
              >
                <div className="flex items-start justify-between gap-1">
                  <span className="text-sm font-medium">{s.name}</span>
                  <span className={`text-xs capitalize ${OUTLOOK_COLOR[s.outlook] ?? ""}`}>
                    {s.outlook}
                  </span>
                </div>
                <p className="mt-0.5 text-xs text-muted-foreground line-clamp-1">{s.description}</p>
                <div className="mt-1.5 flex gap-2 text-xs text-muted-foreground">
                  <span>
                    Risk:{" "}
                    <span className={s.max_risk === "unlimited" ? "text-loss" : "text-gain"}>
                      {s.max_risk}
                    </span>
                  </span>
                  <span>
                    Reward:{" "}
                    <span
                      className={
                        s.max_reward === "unlimited" ? "text-gain" : "text-muted-foreground"
                      }
                    >
                      {s.max_reward}
                    </span>
                  </span>
                </div>
              </button>
            ))}
          </div>
        </section>
      )}

      {/* Leg builder form */}
      <form onSubmit={handleSubmit} className="rounded-xl border bg-card p-3 sm:p-4">
        <h2 className="mb-3 text-sm font-semibold">Legs</h2>
        {liveLegNote && (
          <p className="mb-3 rounded-lg border border-primary/30 bg-primary/5 p-2 text-xs text-muted-foreground">
            {liveLegNote}
          </p>
        )}
        <div className="flex flex-col gap-2">
          {legs.map((leg, idx) => (
            <LegRow
              key={idx}
              idx={idx}
              leg={leg}
              onChange={(patch) => updateLeg(idx, patch)}
              onRemove={legs.length > 1 ? () => removeLeg(idx) : undefined}
            />
          ))}
        </div>
        <div className="mt-3 flex flex-wrap items-end gap-3">
          {legs.length < 8 && (
            <Button type="button" variant="outline" size="sm" onClick={addLeg}>
              <Plus data-icon="inline-start" size={14} aria-hidden /> Add leg
            </Button>
          )}
          <label className="grid gap-1 text-xs font-medium">
            Spot price (₹, optional)
            <Input
              value={spotInput}
              onChange={(e) => setSpotInput(e.target.value)}
              inputMode="decimal"
              placeholder="e.g. 24000"
              className="w-36"
              maxLength={10}
            />
          </label>
          <Button type="submit" disabled={payoffMutation.isPending} className="ml-auto">
            {payoffMutation.isPending ? "Computing…" : "Compute payoff"}
          </Button>
        </div>
        {formError && (
          <p className="mt-2 text-sm text-loss" role="alert">
            {formError}
          </p>
        )}
      </form>

      {/* Payoff results */}
      {result && <PayoffDiagram result={result} />}
    </div>
  );
}

function LegRow({
  idx,
  leg,
  onChange,
  onRemove,
}: {
  idx: number;
  leg: LegDraft;
  onChange: (patch: Partial<LegDraft>) => void;
  onRemove?: () => void;
}) {
  return (
    <div className="grid gap-2 rounded-lg border p-2 sm:grid-cols-[auto_auto_1fr_1fr_1fr_1fr_auto] sm:items-center">
      <span className="text-xs font-medium text-muted-foreground w-6">#{idx + 1}</span>
      <select
        value={leg.side}
        onChange={(e) => onChange({ side: e.target.value as Side })}
        className="h-8 rounded-md border border-input bg-background px-2 text-sm focus-visible:outline-ring"
        aria-label={`Leg ${idx + 1} side`}
      >
        <option value="buy">Buy</option>
        <option value="sell">Sell</option>
      </select>
      <select
        value={leg.option_type}
        onChange={(e) => onChange({ option_type: e.target.value as OptionType })}
        className="h-8 rounded-md border border-input bg-background px-2 text-sm focus-visible:outline-ring"
        aria-label={`Leg ${idx + 1} type`}
      >
        <option value="call">Call</option>
        <option value="put">Put</option>
        <option value="stock">Stock</option>
      </select>
      <label className="grid gap-0.5 text-xs font-medium text-muted-foreground">
        Strike (₹)
        <Input
          value={leg.strike}
          onChange={(e) => onChange({ strike: e.target.value })}
          inputMode="decimal"
          placeholder={leg.option_type === "stock" ? "n/a" : "e.g. 24000"}
          disabled={leg.option_type === "stock"}
          maxLength={10}
        />
      </label>
      <label className="grid gap-0.5 text-xs font-medium text-muted-foreground">
        Premium (₹)
        <Input
          value={leg.premium}
          onChange={(e) => onChange({ premium: e.target.value })}
          inputMode="decimal"
          placeholder="e.g. 150"
          maxLength={10}
        />
      </label>
      <label className="grid gap-0.5 text-xs font-medium text-muted-foreground">
        Qty × lot
        <div className="flex gap-1">
          <Input
            value={leg.quantity}
            onChange={(e) => onChange({ quantity: e.target.value })}
            inputMode="numeric"
            placeholder="1"
            maxLength={5}
            className="w-16"
          />
          <Input
            value={leg.lot_size}
            onChange={(e) => onChange({ lot_size: e.target.value })}
            inputMode="numeric"
            placeholder="1"
            maxLength={5}
            className="w-16"
          />
        </div>
      </label>
      {onRemove ? (
        <button
          type="button"
          onClick={onRemove}
          className="text-muted-foreground hover:text-loss transition-colors"
          aria-label={`Remove leg ${idx + 1}`}
        >
          <Minus size={16} aria-hidden />
        </button>
      ) : (
        <span className="w-4" />
      )}
    </div>
  );
}

function fmt(paisa: number): string {
  const rupees = paisa / 100;
  if (Math.abs(rupees) >= 100000) return `₹${(rupees / 100000).toFixed(1)}L`;
  if (Math.abs(rupees) >= 1000) return `₹${(rupees / 1000).toFixed(1)}K`;
  return `₹${rupees.toFixed(2)}`;
}

function PayoffDiagram({ result }: { result: Awaited<ReturnType<typeof computePayoff>> }) {
  const maxPnl = result.max_profit_paisa;
  const maxLoss = result.max_loss_paisa;
  const net = result.net_premium_paisa;
  const breakevens = result.breakeven_prices_paisa;

  // Downsample curve to ~150 points for rendering
  const curve = result.curve;
  const step = Math.max(1, Math.floor(curve.length / 150));
  const chartData = curve
    .filter((_, i) => i % step === 0)
    .map((p) => ({
      price: p.price_paisa / 100,
      pnl: p.pnl_paisa / 100,
    }));

  return (
    <section aria-label="Payoff diagram" className="rounded-xl border bg-card">
      <div className="p-3 sm:p-4">
        <h2 className="mb-3 font-semibold">Payoff at expiry</h2>
        {/* Stats bar */}
        <dl className="mb-4 grid grid-cols-2 gap-px border rounded-lg bg-border lg:grid-cols-4">
          <div className="bg-card px-3 py-2.5">
            <dt className="text-xs font-medium text-muted-foreground">Net premium</dt>
            <dd
              className={`mt-1 text-base font-semibold tabular-nums ${net >= 0 ? "text-gain" : "text-loss"}`}
            >
              {net >= 0 ? "Credit " : "Debit "}
              {fmt(Math.abs(net))}
            </dd>
          </div>
          <div className="bg-card px-3 py-2.5">
            <dt className="text-xs font-medium text-muted-foreground">Max profit</dt>
            <dd className="mt-1 text-base font-semibold tabular-nums text-gain">
              {maxPnl === null ? "Unlimited ▲" : fmt(maxPnl)}
            </dd>
          </div>
          <div className="bg-card px-3 py-2.5">
            <dt className="text-xs font-medium text-muted-foreground">Max loss</dt>
            <dd className="mt-1 text-base font-semibold tabular-nums text-loss">
              {maxLoss === null ? "Unlimited ▼" : fmt(maxLoss)}
            </dd>
          </div>
          <div className="bg-card px-3 py-2.5">
            <dt className="text-xs font-medium text-muted-foreground">Breakeven</dt>
            <dd className="mt-1 text-base font-semibold tabular-nums">
              {breakevens.length > 0
                ? breakevens.map((b) => `₹${(b / 100).toFixed(0)}`).join(" / ")
                : "—"}
            </dd>
          </div>
        </dl>

        {/* Payoff chart */}
        <ChartContainer
          config={{
            pnl: { label: "P&L (₹)", color: "var(--chart-1)" },
          }}
          className="h-64 w-full aspect-auto"
        >
          <LineChart data={chartData} accessibilityLayer>
            <CartesianGrid vertical={false} />
            <XAxis
              dataKey="price"
              tickFormatter={(v) => `₹${v >= 1000 ? `${(v / 1000).toFixed(0)}K` : v}`}
              minTickGap={48}
              tickLine={false}
            />
            <YAxis
              tickFormatter={(v) =>
                `₹${v >= 1000 ? `${(v / 1000).toFixed(0)}K` : v < -1000 ? `${(v / 1000).toFixed(0)}K` : v}`
              }
              width={72}
              tickLine={false}
            />
            <ReferenceLine y={0} stroke="var(--border)" strokeWidth={1.5} />
            {breakevens.map((be) => (
              <ReferenceLine
                key={be}
                x={be / 100}
                stroke="var(--muted-foreground)"
                strokeDasharray="4 2"
                label={{ value: `₹${(be / 100).toFixed(0)}`, position: "top", fontSize: 10 }}
              />
            ))}
            {result.spot_paisa && (
              <ReferenceLine
                x={result.spot_paisa / 100}
                stroke="var(--chart-2)"
                strokeDasharray="4 2"
                label={{ value: "Spot", position: "top", fontSize: 10 }}
              />
            )}
            <ChartTooltip
              content={
                <ChartTooltipContent
                  labelFormatter={(v) => `Price: ₹${Number(v).toFixed(2)}`}
                  formatter={(v) => [`₹${Number(v).toFixed(2)}`, "P&L"]}
                />
              }
            />
            <Line
              dataKey="pnl"
              stroke="var(--color-pnl)"
              strokeWidth={2}
              dot={false}
              isAnimationActive={false}
            />
          </LineChart>
        </ChartContainer>
      </div>

      {/* Leg summary table */}
      {result.curve.length > 0 && (
        <div className="border-t px-3 py-2 sm:px-4">
          <p className="text-xs text-muted-foreground">
            {result.curve.length} price points ·{" "}
            {breakevens.length === 0
              ? "No breakevens in range"
              : `${breakevens.length} breakeven${breakevens.length > 1 ? "s" : ""}`}
          </p>
        </div>
      )}
    </section>
  );
}

// Re-export for tree-shaking clarity
export { Trash2 };
