/**
 * Real Kite broker positions/holdings: /api/kite/positions, /api/kite/holdings.
 * Read-only — FinTrack never places or modifies a live order. Parsed strictly: an
 * unexpected shape is an error, never a guessed value (honest surfaces).
 */
export class KitePositionsError extends Error {}

type Rec = Record<string, unknown>;

function isRecord(v: unknown): v is Rec {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}

function fail(what: string): never {
  throw new KitePositionsError(`kite positions contract: ${what}`);
}

function rec(v: unknown, what: string): Rec {
  return isRecord(v) ? v : fail(what);
}

function arr(v: unknown, what: string): unknown[] {
  return Array.isArray(v) ? v : fail(what);
}

function int(v: unknown, what: string): number {
  return typeof v === "number" && Number.isFinite(v) && Number.isInteger(v) ? v : fail(what);
}

function optInt(v: unknown, what: string): number | null {
  return v === null || v === undefined ? null : int(v, what);
}

function str(v: unknown, what: string): string {
  return typeof v === "string" ? v : fail(what);
}

function optStr(v: unknown, what: string): string | null {
  return v === null || v === undefined ? null : str(v, what);
}

function optNum(v: unknown, what: string): number | null {
  return v === null || v === undefined
    ? null
    : typeof v === "number" && Number.isFinite(v)
      ? v
      : fail(what);
}

export type KiteStatus = "ok" | "not_configured" | "not_logged_in" | "unavailable";
export type RiskState = "normal" | "warning" | "breach";

export type ThesisPlan = {
  thesis: string | null;
  stopPaisa: number | null;
  targetPaisa: number | null;
};

function thesisPlan(v: unknown): ThesisPlan | null {
  if (v === null || v === undefined) return null;
  const r = rec(v, "thesis_plan");
  return {
    thesis: optStr(r.thesis, "thesis_plan.thesis"),
    stopPaisa: optInt(r.stop_paisa, "thesis_plan.stop_paisa"),
    targetPaisa: optInt(r.target_paisa, "thesis_plan.target_paisa"),
  };
}

export type SignalMatch = {
  source: "btst" | "scanner";
  direction: string | null;
  at: string;
  strategyId: string | null;
};

function signalMatch(v: unknown): SignalMatch | null {
  if (v === null || v === undefined) return null;
  const r = rec(v, "signal_match");
  const source = str(r.source, "signal_match.source");
  if (source !== "btst" && source !== "scanner") return fail("signal_match.source");
  return {
    source,
    direction: optStr(r.direction, "signal_match.direction"),
    at: str(r.at, "signal_match.at"),
    strategyId: optStr(r.strategy_id, "signal_match.strategy_id"),
  };
}

export type RiskScenarioBump = {
  changePct: number;
  pnlChangePaisa: number;
  projectedPremiumPaisa: number | null;
};

// Present only for basis "black_scholes": the shared assumptions service's resolved
// rate (RBI 91-day T-bill) and dividend (per underlying — never a global default).
export type PricingAssumptions = {
  rateBps: number | null;
  rateSource: string | null;
  rateEffectiveDate: string | null;
  dividendBps: number | null;
  dividendSource: string | null;
  dividendEffectiveDate: string | null;
  cashDividendsUsed: boolean;
};

export type RiskScenarios =
  | {
      available: false;
      reason: string;
      rateUnavailableReason: string | null;
      dividendUnavailableReason: string | null;
    }
  | {
      available: true;
      basis: "linear" | "black_scholes";
      underlyingSymbol: string | null;
      underlyingSpotPaisa: number | null;
      impliedVolatilityPct: number | null;
      assumptions: PricingAssumptions | null;
      bumps: RiskScenarioBump[];
    };

function pricingAssumptions(v: unknown): PricingAssumptions {
  const r = rec(v, "risk_scenarios.assumptions");
  return {
    rateBps: optInt(r.rate_bps, "assumptions.rate_bps"),
    rateSource: optStr(r.rate_source, "assumptions.rate_source"),
    rateEffectiveDate: optStr(r.rate_effective_date, "assumptions.rate_effective_date"),
    dividendBps: optInt(r.dividend_bps, "assumptions.dividend_bps"),
    dividendSource: optStr(r.dividend_source, "assumptions.dividend_source"),
    dividendEffectiveDate: optStr(r.dividend_effective_date, "assumptions.dividend_effective_date"),
    cashDividendsUsed: r.cash_dividends_used === true,
  };
}

function riskScenarios(v: unknown): RiskScenarios {
  const r = rec(v, "risk_scenarios");
  if (r.available === false) {
    return {
      available: false,
      reason: str(r.reason, "risk_scenarios.reason"),
      rateUnavailableReason: optStr(
        r.rate_unavailable_reason,
        "risk_scenarios.rate_unavailable_reason",
      ),
      dividendUnavailableReason: optStr(
        r.dividend_unavailable_reason,
        "risk_scenarios.dividend_unavailable_reason",
      ),
    };
  }
  if (r.available !== true) return fail("risk_scenarios.available");
  const basis = str(r.basis, "risk_scenarios.basis");
  if (basis !== "linear" && basis !== "black_scholes") return fail("risk_scenarios.basis");
  // Linear (equity/futures) bumps carry `change_pct`; option bumps carry `underlying_change_pct`.
  const bumps = arr(r.bumps, "risk_scenarios.bumps").map((b) => {
    const br = rec(b, "risk_scenarios.bumps[]");
    const changePct =
      br.change_pct !== undefined
        ? optNum(br.change_pct, "bump.change_pct")
        : optNum(br.underlying_change_pct, "bump.underlying_change_pct");
    if (changePct === null) return fail("bump.change_pct");
    return {
      changePct,
      pnlChangePaisa: int(br.pnl_change_paisa, "bump.pnl_change_paisa"),
      projectedPremiumPaisa: optInt(br.projected_premium_paisa, "bump.projected_premium_paisa"),
    };
  });
  return {
    available: true,
    basis,
    underlyingSymbol: optStr(r.underlying_symbol, "risk_scenarios.underlying_symbol"),
    underlyingSpotPaisa: optInt(r.underlying_spot_paisa, "risk_scenarios.underlying_spot_paisa"),
    impliedVolatilityPct: optNum(r.implied_volatility_pct, "risk_scenarios.implied_volatility_pct"),
    assumptions: r.assumptions === undefined ? null : pricingAssumptions(r.assumptions),
    bumps,
  };
}

export type KitePosition = {
  tradingsymbol: string;
  exchange: string;
  product: string | null;
  quantity: number;
  averagePricePaisa: number | null;
  lastPricePaisa: number | null;
  pnlPaisa: number | null;
  m2mPaisa: number | null;
  valuePaisa: number | null;
  thesisPlan: ThesisPlan | null;
  signalMatch: SignalMatch | null;
  riskState: RiskState | null;
  flags: string[];
  riskScenarios: RiskScenarios | null;
  underlying: string | null;
  notionalPaisa: number | null;
  correlationBps: number | null;
};

function position(v: unknown): KitePosition {
  const r = rec(v, "position");
  return {
    tradingsymbol: str(r.tradingsymbol, "tradingsymbol"),
    exchange: str(r.exchange, "exchange"),
    product: optStr(r.product, "product"),
    quantity: int(r.quantity, "quantity"),
    averagePricePaisa: optInt(r.average_price_paisa, "average_price_paisa"),
    lastPricePaisa: optInt(r.last_price_paisa, "last_price_paisa"),
    pnlPaisa: optInt(r.pnl_paisa, "pnl_paisa"),
    m2mPaisa: optInt(r.m2m_paisa, "m2m_paisa"),
    valuePaisa: optInt(r.value_paisa, "value_paisa"),
    thesisPlan: thesisPlan(r.thesis_plan),
    signalMatch: signalMatch(r.signal_match),
    riskState: r.risk_state === undefined ? null : (str(r.risk_state, "risk_state") as RiskState),
    flags: r.flags === undefined ? [] : arr(r.flags, "flags").map((f) => str(f, "flags[]")),
    riskScenarios: r.risk_scenarios === undefined ? null : riskScenarios(r.risk_scenarios),
    underlying: optStr(r.underlying, "underlying"),
    notionalPaisa: optInt(r.notional_paisa, "notional_paisa"),
    correlationBps: optInt(r.correlation_bps, "correlation_bps"),
  };
}

export type RiskSummary = {
  state: RiskState;
  totalNotionalPaisa: number | null;
  concentrationPct: number | null;
  overnightExposurePct: number | null;
  maxCorrelationBps: number | null;
  flags: string[];
  note: string;
};

function riskSummary(v: unknown): RiskSummary | null {
  if (v === null || v === undefined) return null;
  const r = rec(v, "risk_summary");
  return {
    state: str(r.state, "risk_summary.state") as RiskState,
    totalNotionalPaisa: optInt(r.total_notional_paisa, "risk_summary.total_notional_paisa"),
    concentrationPct: optNum(r.concentration_pct, "risk_summary.concentration_pct"),
    overnightExposurePct: optNum(r.overnight_exposure_pct, "risk_summary.overnight_exposure_pct"),
    maxCorrelationBps: optInt(r.max_correlation_bps, "risk_summary.max_correlation_bps"),
    flags: arr(r.flags, "risk_summary.flags").map((f) => str(f, "risk_summary.flags[]")),
    note: str(r.note, "risk_summary.note"),
  };
}

export type KiteHolding = {
  tradingsymbol: string;
  exchange: string;
  quantity: number;
  averagePricePaisa: number | null;
  lastPricePaisa: number | null;
  pnlPaisa: number | null;
  dayChangePercentage: number | null;
};

function holding(v: unknown): KiteHolding {
  const r = rec(v, "holding");
  return {
    tradingsymbol: str(r.tradingsymbol, "tradingsymbol"),
    exchange: str(r.exchange, "exchange"),
    quantity: int(r.quantity, "quantity"),
    averagePricePaisa: optInt(r.average_price_paisa, "average_price_paisa"),
    lastPricePaisa: optInt(r.last_price_paisa, "last_price_paisa"),
    pnlPaisa: optInt(r.pnl_paisa, "pnl_paisa"),
    dayChangePercentage: optNum(r.day_change_percentage, "day_change_percentage"),
  };
}

export type KitePositionsReport = {
  status: KiteStatus;
  net: KitePosition[];
  day: KitePosition[];
  unparseableCount: number;
  generatedAt: string;
  riskSummary: RiskSummary | null;
};

export type KiteHoldingsReport = {
  status: KiteStatus;
  holdings: KiteHolding[];
  unparseableCount: number;
  generatedAt: string;
};

function status(v: unknown): KiteStatus {
  const s = str(v, "status");
  if (s === "ok" || s === "not_configured" || s === "not_logged_in" || s === "unavailable") {
    return s;
  }
  return fail("status");
}

export function parseKitePositions(body: unknown): KitePositionsReport {
  const r = rec(body, "root");
  return {
    status: status(r.status),
    net: arr(r.net ?? [], "net").map(position),
    day: arr(r.day ?? [], "day").map(position),
    unparseableCount: r.unparseable ? arr(r.unparseable, "unparseable").length : 0,
    generatedAt: str(r.generated_at, "generated_at"),
    riskSummary: riskSummary(r.risk_summary),
  };
}

export type KitePositionPlan = {
  exchange: string;
  tradingsymbol: string;
  thesis: string | null;
  stopPaisa: number | null;
  targetPaisa: number | null;
  updatedAt: string;
};

function positionPlan(v: unknown): KitePositionPlan {
  const r = rec(v, "plan");
  return {
    exchange: str(r.exchange, "plan.exchange"),
    tradingsymbol: str(r.tradingsymbol, "plan.tradingsymbol"),
    thesis: optStr(r.thesis, "plan.thesis"),
    stopPaisa: optInt(r.stopPaisa, "plan.stopPaisa"),
    targetPaisa: optInt(r.targetPaisa, "plan.targetPaisa"),
    updatedAt: str(r.updatedAt, "plan.updatedAt"),
  };
}

export function parseKitePositionPlans(body: unknown): KitePositionPlan[] {
  const r = rec(body, "root");
  return arr(r.plans, "plans").map(positionPlan);
}

export function parseKiteHoldings(body: unknown): KiteHoldingsReport {
  const r = rec(body, "root");
  return {
    status: status(r.status),
    holdings: arr(r.holdings ?? [], "holdings").map(holding),
    unparseableCount: r.unparseable ? arr(r.unparseable, "unparseable").length : 0,
    generatedAt: str(r.generated_at, "generated_at"),
  };
}

async function getJson(path: string, f: typeof fetch): Promise<unknown> {
  const res = await f(path, { cache: "no-store" });
  if (!res.ok) throw new KitePositionsError(`${path} returned HTTP ${res.status}`);
  return res.json();
}

export const fetchKitePositions = async (f: typeof fetch = fetch) =>
  parseKitePositions(await getJson("/api/kite/positions", f));
export const fetchKiteHoldings = async (f: typeof fetch = fetch) =>
  parseKiteHoldings(await getJson("/api/kite/holdings", f));
export const fetchKitePositionPlans = async (f: typeof fetch = fetch) =>
  parseKitePositionPlans(await getJson("/api/kite/positions/plans", f));

export async function saveKitePositionPlan(
  input: {
    exchange: string;
    tradingsymbol: string;
    thesis?: string | null;
    stopPaisa?: number | null;
    targetPaisa?: number | null;
  },
  token: string,
  f: typeof fetch = fetch,
): Promise<KitePositionPlan> {
  const res = await f("/api/kite/positions/plan", {
    method: "PUT",
    cache: "no-store",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
    body: JSON.stringify({
      exchange: input.exchange,
      tradingsymbol: input.tradingsymbol,
      thesis: input.thesis ?? null,
      stop_paisa: input.stopPaisa ?? null,
      target_paisa: input.targetPaisa ?? null,
    }),
  });
  if (!res.ok) {
    if (res.status === 401) throw new KitePositionsError("Admin token rejected.");
    throw new KitePositionsError(`Couldn't save the position plan (HTTP ${res.status}).`);
  }
  return positionPlan(await res.json());
}
