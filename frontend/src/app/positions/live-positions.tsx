"use client";

import { useState } from "react";

import Link from "next/link";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  fetchKiteHoldings,
  fetchKitePositions,
  saveKitePositionPlan,
  type KiteHolding,
  type KitePosition,
  type KiteStatus,
  type PricingAssumptions,
  type RiskScenarios,
  type RiskState,
  type RiskSummary,
} from "@/lib/kite-positions";
import { formatRupees } from "@/lib/format";

const STATUS_MESSAGE: Record<KiteStatus, string> = {
  ok: "",
  not_configured: "Kite is not configured. Add API credentials in Settings.",
  not_logged_in: "Not logged in to Kite. Log in from Settings to see real positions.",
  unavailable: "Kite could not be reached. Positions shown here may be out of date or absent.",
};

const RISK_STATE_STYLE: Record<RiskState, string> = {
  normal: "border-border/60 bg-muted text-muted-foreground",
  warning: "border-warn/50 bg-warn/10 text-warn",
  breach: "border-loss/50 bg-loss/10 text-loss",
};
const RISK_STATE_LABEL: Record<RiskState, string> = {
  normal: "Normal",
  warning: "Warning",
  breach: "Breach",
};

function RiskBadge({ state }: { state: RiskState | null }) {
  if (state === null) {
    return <span className="text-xs text-muted-foreground">—</span>;
  }
  return (
    <span
      className={`rounded-full border px-2 py-0.5 text-xs font-medium ${RISK_STATE_STYLE[state]}`}
    >
      {RISK_STATE_LABEL[state]}
    </span>
  );
}

function Money({ paisa }: { paisa: number | null }) {
  if (paisa === null) return <span className="text-muted-foreground">—</span>;
  const tone = paisa > 0 ? "text-gain" : paisa < 0 ? "text-loss" : "text-muted-foreground";
  const arrow = paisa > 0 ? "▲" : paisa < 0 ? "▼" : "–";
  return (
    <span className={tone}>
      {arrow} {formatRupees(Math.abs(paisa))}
    </span>
  );
}

function SignedMoney({ paisa }: { paisa: number }) {
  const tone = paisa > 0 ? "text-gain" : paisa < 0 ? "text-loss" : "text-muted-foreground";
  const arrow = paisa > 0 ? "▲" : paisa < 0 ? "▼" : "–";
  return (
    <span className={tone}>
      {arrow} {formatRupees(Math.abs(paisa))}
    </span>
  );
}

function AssumptionsNote({ assumptions }: { assumptions: PricingAssumptions | null }) {
  if (assumptions === null) return null;
  const rate =
    assumptions.rateBps !== null
      ? `rate ${(assumptions.rateBps / 100).toFixed(2)}%${
          assumptions.rateSource ? ` (${assumptions.rateSource.replaceAll("_", " ")})` : ""
        }`
      : null;
  const dividend =
    assumptions.dividendBps !== null
      ? `dividend ${(assumptions.dividendBps / 100).toFixed(2)}%${
          assumptions.dividendSource ? ` (${assumptions.dividendSource.replaceAll("_", " ")})` : ""
        }${assumptions.cashDividendsUsed ? " — priced as a discrete payout" : ""}`
      : null;
  const parts = [rate, dividend].filter((p): p is string => p !== null);
  if (parts.length === 0) return null;
  return <p className="text-xs text-muted-foreground">{parts.join(" · ")}</p>;
}

function ScenarioTable({ scenarios }: { scenarios: RiskScenarios }) {
  if (!scenarios.available) {
    return (
      <p className="text-xs text-muted-foreground">
        Risk scenarios unavailable: {scenarios.reason.replaceAll("_", " ")}
        {scenarios.dividendUnavailableReason
          ? ` (dividend: ${scenarios.dividendUnavailableReason.replaceAll("_", " ")})`
          : ""}
        .
      </p>
    );
  }
  return (
    <div className="flex flex-col gap-1">
      <p className="text-xs text-muted-foreground">
        {scenarios.basis === "black_scholes"
          ? `Black-Scholes reprice vs ${scenarios.underlyingSymbol ?? "the underlying"}${
              scenarios.impliedVolatilityPct !== null
                ? ` (implied vol ${scenarios.impliedVolatilityPct.toFixed(1)}%)`
                : ""
            }`
          : "Linear P&L at each move"}
      </p>
      {scenarios.basis === "black_scholes" && (
        <AssumptionsNote assumptions={scenarios.assumptions} />
      )}
      <table className="text-xs">
        <thead>
          <tr className="text-left text-muted-foreground">
            <th className="pr-3">Move</th>
            <th className="pr-3 text-right">P&amp;L change</th>
          </tr>
        </thead>
        <tbody>
          {scenarios.bumps.map((b) => (
            <tr key={b.changePct}>
              <td className="pr-3 tabular-nums">
                {b.changePct > 0 ? "+" : ""}
                {b.changePct}%
              </td>
              <td className="pr-3 text-right tabular-nums">
                <SignedMoney paisa={b.pnlChangePaisa} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function PlanEditor({ row, onSaved }: { row: KitePosition; onSaved: () => void }) {
  const [editing, setEditing] = useState(false);
  const [thesis, setThesis] = useState(row.thesisPlan?.thesis ?? "");
  const [stop, setStop] = useState(
    row.thesisPlan?.stopPaisa !== null && row.thesisPlan?.stopPaisa !== undefined
      ? (row.thesisPlan.stopPaisa / 100).toString()
      : "",
  );
  const [target, setTarget] = useState(
    row.thesisPlan?.targetPaisa !== null && row.thesisPlan?.targetPaisa !== undefined
      ? (row.thesisPlan.targetPaisa / 100).toString()
      : "",
  );
  const [token, setToken] = useState("");
  const mutation = useMutation({
    mutationFn: () =>
      saveKitePositionPlan(
        {
          exchange: row.exchange,
          tradingsymbol: row.tradingsymbol,
          thesis: thesis.trim() === "" ? null : thesis.trim(),
          stopPaisa: stop.trim() === "" ? null : Math.round(Number(stop) * 100),
          targetPaisa: target.trim() === "" ? null : Math.round(Number(target) * 100),
        },
        token,
      ),
    onSuccess: () => {
      setEditing(false);
      setToken("");
      onSaved();
    },
  });

  if (!editing) {
    return (
      <div className="flex flex-col gap-1 text-xs">
        {row.thesisPlan?.thesis ? (
          <p>{row.thesisPlan.thesis}</p>
        ) : (
          <p className="text-muted-foreground">No thesis recorded.</p>
        )}
        <p className="text-muted-foreground">
          Stop {row.thesisPlan?.stopPaisa ? formatRupees(row.thesisPlan.stopPaisa) : "—"} · Target{" "}
          {row.thesisPlan?.targetPaisa ? formatRupees(row.thesisPlan.targetPaisa) : "—"}
        </p>
        <button type="button" onClick={() => setEditing(true)} className="self-start underline">
          {row.thesisPlan ? "Edit" : "Record thesis/stop/target"}
        </button>
      </div>
    );
  }
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        mutation.mutate();
      }}
      className="flex flex-col gap-1 text-xs"
    >
      <textarea
        value={thesis}
        onChange={(e) => setThesis(e.target.value)}
        placeholder="Thesis"
        className="rounded border bg-background p-1"
        rows={2}
      />
      <div className="flex gap-2">
        <input
          value={stop}
          onChange={(e) => setStop(e.target.value)}
          placeholder="Stop ₹"
          inputMode="decimal"
          className="h-7 w-20 rounded border bg-background px-1"
        />
        <input
          value={target}
          onChange={(e) => setTarget(e.target.value)}
          placeholder="Target ₹"
          inputMode="decimal"
          className="h-7 w-20 rounded border bg-background px-1"
        />
      </div>
      <input
        value={token}
        onChange={(e) => setToken(e.target.value)}
        type="password"
        placeholder="Admin API token"
        autoComplete="off"
        required
        className="h-7 rounded border bg-background px-1"
      />
      <div className="flex gap-2">
        <button
          type="submit"
          disabled={mutation.isPending}
          className="rounded border border-primary px-2 py-0.5 text-primary hover:bg-accent disabled:opacity-50"
        >
          {mutation.isPending ? "Saving…" : "Save"}
        </button>
        <button type="button" onClick={() => setEditing(false)} className="underline">
          Cancel
        </button>
      </div>
      {mutation.isError && (
        <p role="alert" className="text-loss">
          {mutation.error instanceof Error ? mutation.error.message : "Save failed."}
        </p>
      )}
    </form>
  );
}

function PositionDetailRow({ row, onPlanSaved }: { row: KitePosition; onPlanSaved: () => void }) {
  return (
    <tr className="border-b bg-muted/30">
      <td colSpan={8} className="p-3">
        <div className="grid gap-4 sm:grid-cols-3">
          <div>
            <h3 className="mb-1 text-xs font-semibold text-muted-foreground">
              Thesis / stop / target
            </h3>
            <PlanEditor row={row} onSaved={onPlanSaved} />
          </div>
          <div>
            <h3 className="mb-1 text-xs font-semibold text-muted-foreground">Signal match</h3>
            {row.signalMatch ? (
              <p className="text-xs">
                {row.signalMatch.source === "btst" ? "BTST" : "Scanner"} ·{" "}
                {row.signalMatch.direction ?? "unknown direction"} ·{" "}
                {new Date(row.signalMatch.at).toLocaleString("en-IN")}
              </p>
            ) : (
              <p className="text-xs text-muted-foreground">No matching FinTrack signal found.</p>
            )}
          </div>
          <div>
            <h3 className="mb-1 text-xs font-semibold text-muted-foreground">Risk scenarios</h3>
            {row.riskScenarios ? (
              <ScenarioTable scenarios={row.riskScenarios} />
            ) : (
              <p className="text-xs text-muted-foreground">Not computed.</p>
            )}
          </div>
        </div>
        {row.flags.length > 0 && <p className="mt-2 text-xs text-warn">{row.flags.join(" · ")}</p>}
      </td>
    </tr>
  );
}

function PositionsTable({
  rows,
  caption,
  onPlanSaved,
}: {
  rows: KitePosition[];
  caption: string;
  onPlanSaved: () => void;
}) {
  const [expanded, setExpanded] = useState<string | null>(null);
  if (rows.length === 0) {
    return <p className="text-sm text-muted-foreground">No {caption.toLowerCase()}.</p>;
  }
  return (
    <table className="w-full text-sm">
      <caption className="sr-only">{caption}</caption>
      <thead>
        <tr className="border-b text-left text-muted-foreground">
          <th className="p-2">Symbol</th>
          <th className="p-2">Product</th>
          <th className="p-2 text-right">Qty</th>
          <th className="p-2 text-right">Avg price</th>
          <th className="p-2 text-right">Last price</th>
          <th className="p-2 text-right">P&amp;L</th>
          <th className="p-2 text-right">M2M</th>
          <th className="p-2">Risk</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((row, i) => {
          const key = `${row.exchange}:${row.tradingsymbol}-${i}`;
          return (
            <>
              <tr
                key={key}
                className="cursor-pointer border-b hover:bg-muted/40"
                onClick={() => setExpanded(expanded === key ? null : key)}
              >
                <td className="p-2">
                  {row.exchange}:{row.tradingsymbol}
                </td>
                <td className="p-2 text-muted-foreground">{row.product ?? "—"}</td>
                <td className="p-2 text-right tabular-nums">{row.quantity}</td>
                <td className="p-2 text-right tabular-nums">
                  {row.averagePricePaisa === null ? "—" : formatRupees(row.averagePricePaisa)}
                </td>
                <td className="p-2 text-right tabular-nums">
                  {row.lastPricePaisa === null ? "—" : formatRupees(row.lastPricePaisa)}
                </td>
                <td className="p-2 text-right tabular-nums">
                  <Money paisa={row.pnlPaisa} />
                </td>
                <td className="p-2 text-right tabular-nums">
                  <Money paisa={row.m2mPaisa} />
                </td>
                <td className="p-2">
                  <div className="flex items-center gap-2">
                    <RiskBadge state={row.riskState} />
                    {(row.riskState === "warning" || row.riskState === "breach") && (
                      <Link
                        href={`/positions?tab=paper&symbol=${encodeURIComponent(`${row.exchange}:${row.tradingsymbol}`)}`}
                        onClick={(e) => e.stopPropagation()}
                        className="text-xs text-primary underline-offset-2 hover:underline"
                      >
                        Journal
                      </Link>
                    )}
                  </div>
                </td>
              </tr>
              {expanded === key && <PositionDetailRow row={row} onPlanSaved={onPlanSaved} />}
            </>
          );
        })}
      </tbody>
    </table>
  );
}

function HoldingsTable({ rows }: { rows: KiteHolding[] }) {
  if (rows.length === 0) {
    return <p className="text-sm text-muted-foreground">No holdings.</p>;
  }
  return (
    <table className="w-full text-sm">
      <caption className="sr-only">Holdings</caption>
      <thead>
        <tr className="border-b text-left text-muted-foreground">
          <th className="p-2">Symbol</th>
          <th className="p-2 text-right">Qty</th>
          <th className="p-2 text-right">Avg price</th>
          <th className="p-2 text-right">Last price</th>
          <th className="p-2 text-right">P&amp;L</th>
          <th className="p-2 text-right">Day change</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((row, i) => (
          <tr key={`${row.tradingsymbol}-${i}`} className="border-b">
            <td className="p-2">
              {row.exchange}:{row.tradingsymbol}
            </td>
            <td className="p-2 text-right tabular-nums">{row.quantity}</td>
            <td className="p-2 text-right tabular-nums">
              {row.averagePricePaisa === null ? "—" : formatRupees(row.averagePricePaisa)}
            </td>
            <td className="p-2 text-right tabular-nums">
              {row.lastPricePaisa === null ? "—" : formatRupees(row.lastPricePaisa)}
            </td>
            <td className="p-2 text-right tabular-nums">
              <Money paisa={row.pnlPaisa} />
            </td>
            <td className="p-2 text-right tabular-nums">
              {row.dayChangePercentage === null ? (
                "—"
              ) : (
                <span
                  className={
                    row.dayChangePercentage > 0
                      ? "text-gain"
                      : row.dayChangePercentage < 0
                        ? "text-loss"
                        : "text-muted-foreground"
                  }
                >
                  {row.dayChangePercentage > 0 ? "▲" : row.dayChangePercentage < 0 ? "▼" : "–"}{" "}
                  {Math.abs(row.dayChangePercentage).toFixed(2)}%
                </span>
              )}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function PortfolioRiskPanel({ summary }: { summary: RiskSummary }) {
  return (
    <section className="rounded-xl border bg-card p-4 shadow-xs">
      <div className="mb-3 flex items-center gap-3">
        <h2 className="text-lg font-semibold">Portfolio risk</h2>
        <RiskBadge state={summary.state} />
      </div>
      <dl className="grid grid-cols-2 gap-x-6 gap-y-1 text-sm sm:grid-cols-4">
        <dt className="text-muted-foreground">Open notional</dt>
        <dd className="tabular-nums">
          {summary.totalNotionalPaisa === null ? "—" : formatRupees(summary.totalNotionalPaisa)}
        </dd>
        <dt className="text-muted-foreground">Concentration</dt>
        <dd className="tabular-nums">
          {summary.concentrationPct === null ? "—" : `${summary.concentrationPct}%`}
        </dd>
        <dt className="text-muted-foreground">Overnight exposure</dt>
        <dd className="tabular-nums">
          {summary.overnightExposurePct === null ? "—" : `${summary.overnightExposurePct}%`}
        </dd>
        <dt className="text-muted-foreground">Max correlation</dt>
        <dd className="tabular-nums">
          {summary.maxCorrelationBps === null
            ? "—"
            : `${(summary.maxCorrelationBps / 100).toFixed(1)}%`}
        </dd>
      </dl>
      {summary.flags.length > 0 && (
        <ul className="mt-2 list-inside list-disc text-sm text-warn">
          {summary.flags.map((f) => (
            <li key={f}>{f}</li>
          ))}
        </ul>
      )}
      <p className="mt-2 text-xs text-muted-foreground">{summary.note}</p>
    </section>
  );
}

export function LivePositions() {
  const queryClient = useQueryClient();
  const positions = useQuery({
    queryKey: ["kite-positions"],
    queryFn: () => fetchKitePositions(),
    refetchInterval: 30_000,
  });
  const holdings = useQuery({
    queryKey: ["kite-holdings"],
    queryFn: () => fetchKiteHoldings(),
    refetchInterval: 30_000,
  });
  const onPlanSaved = () => {
    void queryClient.invalidateQueries({ queryKey: ["kite-positions"] });
  };

  const status = positions.data?.status ?? holdings.data?.status ?? null;

  return (
    <div className="flex w-full flex-col gap-6">
      <p className="text-muted-foreground">
        Read-only view of your real Kite account. FinTrack never places or modifies a live order
        here — manage orders directly in Kite.
      </p>

      {(positions.isError || holdings.isError) && (
        <p role="alert" className="text-sm text-loss">
          {positions.error instanceof Error ? positions.error.message : null}
          {holdings.error instanceof Error ? holdings.error.message : null}
        </p>
      )}

      {status && status !== "ok" && (
        <p role="status" className="rounded-md border border-warn/40 bg-warn/10 p-3 text-sm">
          {STATUS_MESSAGE[status]}
        </p>
      )}

      {positions.data?.riskSummary && <PortfolioRiskPanel summary={positions.data.riskSummary} />}

      <section className="rounded-xl border bg-card p-4 shadow-xs">
        <h2 className="mb-3 text-lg font-semibold">Day positions</h2>
        {positions.isPending ? (
          <p className="text-sm text-muted-foreground">Loading…</p>
        ) : (
          <PositionsTable
            rows={positions.data?.day ?? []}
            caption="Day positions"
            onPlanSaved={onPlanSaved}
          />
        )}
      </section>

      <section className="rounded-xl border bg-card p-4 shadow-xs">
        <h2 className="mb-3 text-lg font-semibold">Net positions</h2>
        <p className="mb-2 text-xs text-muted-foreground">
          Click a row for its recorded thesis/stop/target, any matching FinTrack signal and risk
          scenarios.
        </p>
        {positions.isPending ? (
          <p className="text-sm text-muted-foreground">Loading…</p>
        ) : (
          <PositionsTable
            rows={positions.data?.net ?? []}
            caption="Net positions"
            onPlanSaved={onPlanSaved}
          />
        )}
        {(positions.data?.unparseableCount ?? 0) > 0 && (
          <p className="mt-2 text-xs text-warn">
            {positions.data?.unparseableCount} position(s) from Kite could not be parsed exactly and
            are excluded above.
          </p>
        )}
      </section>

      <section className="rounded-xl border bg-card p-4 shadow-xs">
        <h2 className="mb-3 text-lg font-semibold">Holdings</h2>
        {holdings.isPending ? (
          <p className="text-sm text-muted-foreground">Loading…</p>
        ) : (
          <HoldingsTable rows={holdings.data?.holdings ?? []} />
        )}
        {(holdings.data?.unparseableCount ?? 0) > 0 && (
          <p className="mt-2 text-xs text-warn">
            {holdings.data?.unparseableCount} holding(s) from Kite could not be parsed exactly and
            are excluded above.
          </p>
        )}
      </section>
    </div>
  );
}
