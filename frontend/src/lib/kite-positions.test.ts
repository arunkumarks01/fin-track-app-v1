import { describe, expect, it } from "vitest";

import {
  KitePositionsError,
  parseKiteHoldings,
  parseKitePositionPlans,
  parseKitePositions,
} from "./kite-positions";

const POSITION = {
  tradingsymbol: "RELIANCE",
  exchange: "NSE",
  product: "CNC",
  quantity: 10,
  average_price_paisa: 250050,
  last_price_paisa: 251525,
  pnl_paisa: 14750,
  m2m_paisa: 14750,
  value_paisa: -2500500,
};

const HOLDING = {
  tradingsymbol: "INFY",
  exchange: "NSE",
  quantity: 5,
  average_price_paisa: 151050,
  last_price_paisa: 151250,
  pnl_paisa: 1000,
  day_change_percentage: 0.17,
};

describe("parseKitePositions", () => {
  it("parses ok status with both books and keeps a negative value exact", () => {
    const result = parseKitePositions({
      status: "ok",
      net: [POSITION],
      day: [],
      generated_at: "2026-12-11T10:00:00+05:30",
    });
    expect(result.status).toBe("ok");
    expect(result.net).toEqual([
      {
        tradingsymbol: "RELIANCE",
        exchange: "NSE",
        product: "CNC",
        quantity: 10,
        averagePricePaisa: 250050,
        lastPricePaisa: 251525,
        pnlPaisa: 14750,
        m2mPaisa: 14750,
        valuePaisa: -2500500,
        thesisPlan: null,
        signalMatch: null,
        riskState: null,
        flags: [],
        riskScenarios: null,
        underlying: null,
        notionalPaisa: null,
        correlationBps: null,
      },
    ]);
    expect(result.day).toEqual([]);
    expect(result.unparseableCount).toBe(0);
    expect(result.riskSummary).toBeNull();
  });

  it("parses a fully risk-enriched position, never fabricating a thesis or signal", () => {
    const result = parseKitePositions({
      status: "ok",
      net: [
        {
          ...POSITION,
          thesis_plan: { thesis: "Breakout continuation", stop_paisa: 240000, target_paisa: null },
          signal_match: { source: "btst", direction: "bullish", at: "2026-12-11T13:05:00+05:30" },
          risk_state: "warning",
          flags: ["unrealised_loss_beyond_default_threshold"],
          risk_scenarios: {
            available: true,
            basis: "linear",
            bumps: [{ change_pct: -5, pnl_change_paisa: -12500 }],
          },
          underlying: "RELIANCE",
          notional_paisa: 2515250,
          correlation_bps: 8200,
        },
      ],
      day: [],
      generated_at: "2026-12-11T10:00:00+05:30",
      risk_summary: {
        state: "warning",
        total_notional_paisa: 2515250,
        concentration_pct: 100,
        overnight_exposure_pct: 100,
        max_correlation_bps: 8200,
        flags: ["Concentration in RELIANCE (100.0%)"],
        note: "Sector concentration is not shown: no verified sector reference data exists.",
      },
    });
    const row = result.net[0]!;
    expect(row.thesisPlan).toEqual({
      thesis: "Breakout continuation",
      stopPaisa: 240000,
      targetPaisa: null,
    });
    expect(row.signalMatch).toEqual({
      source: "btst",
      direction: "bullish",
      at: "2026-12-11T13:05:00+05:30",
      strategyId: null,
    });
    expect(row.riskState).toBe("warning");
    expect(row.riskScenarios).toEqual({
      available: true,
      basis: "linear",
      underlyingSymbol: null,
      underlyingSpotPaisa: null,
      impliedVolatilityPct: null,
      assumptions: null,
      bumps: [{ changePct: -5, pnlChangePaisa: -12500, projectedPremiumPaisa: null }],
    });
    expect(result.riskSummary?.state).toBe("warning");
    expect(result.riskSummary?.concentrationPct).toBe(100);
  });

  it("surfaces an unavailable risk scenario with its reason, never a guessed number", () => {
    const result = parseKitePositions({
      status: "ok",
      net: [
        {
          ...POSITION,
          risk_scenarios: {
            available: false,
            reason: "rate_or_dividend_assumption_not_configured",
            rate_unavailable_reason: null,
            dividend_unavailable_reason: "missing_coverage",
          },
        },
      ],
      day: [],
      generated_at: "2026-12-11T10:00:00+05:30",
    });
    expect(result.net[0]!.riskScenarios).toEqual({
      available: false,
      reason: "rate_or_dividend_assumption_not_configured",
      rateUnavailableReason: null,
      dividendUnavailableReason: "missing_coverage",
    });
  });

  it("parses the resolved rate/dividend assumptions behind a Black-Scholes scenario", () => {
    const result = parseKitePositions({
      status: "ok",
      net: [
        {
          ...POSITION,
          risk_scenarios: {
            available: true,
            basis: "black_scholes",
            underlying_symbol: "NSE:RELIANCE",
            underlying_spot_paisa: 252000_00,
            implied_volatility_pct: 24.5,
            assumptions: {
              rate_bps: 606,
              rate_source: "config_fallback",
              rate_effective_date: null,
              dividend_bps: 198,
              dividend_source: "corporate_actions_trailing",
              dividend_effective_date: "2026-12-05",
              cash_dividends_used: false,
            },
            bumps: [
              { underlying_change_pct: 5, pnl_change_paisa: 9000, projected_premium_paisa: 9500 },
            ],
          },
        },
      ],
      day: [],
      generated_at: "2026-12-11T10:00:00+05:30",
    });
    expect(result.net[0]!.riskScenarios).toEqual({
      available: true,
      basis: "black_scholes",
      underlyingSymbol: "NSE:RELIANCE",
      underlyingSpotPaisa: 25200000,
      impliedVolatilityPct: 24.5,
      assumptions: {
        rateBps: 606,
        rateSource: "config_fallback",
        rateEffectiveDate: null,
        dividendBps: 198,
        dividendSource: "corporate_actions_trailing",
        dividendEffectiveDate: "2026-12-05",
        cashDividendsUsed: false,
      },
      bumps: [{ changePct: 5, pnlChangePaisa: 9000, projectedPremiumPaisa: 9500 }],
    });
  });

  it("surfaces a non-ok status without requiring net/day", () => {
    const result = parseKitePositions({
      status: "not_logged_in",
      net: [],
      day: [],
      generated_at: "2026-12-11T10:00:00+05:30",
    });
    expect(result.status).toBe("not_logged_in");
  });

  it("counts unparseable rows the backend flagged", () => {
    const result = parseKitePositions({
      status: "ok",
      net: [POSITION],
      day: [],
      unparseable: [{ tradingsymbol: "X", book: "net", reason: "sub-paisa" }],
      generated_at: "2026-12-11T10:00:00+05:30",
    });
    expect(result.unparseableCount).toBe(1);
  });

  it("rejects an unexpected shape rather than guessing", () => {
    expect(() => parseKitePositions({ status: "ok" })).toThrow(KitePositionsError);
    expect(() => parseKitePositions(null)).toThrow(KitePositionsError);
  });
});

describe("parseKitePositionPlans", () => {
  it("parses recorded thesis/stop/target notes", () => {
    const result = parseKitePositionPlans({
      plans: [
        {
          exchange: "NSE",
          tradingsymbol: "WIPRO",
          thesis: "Range breakout",
          stopPaisa: 240000,
          targetPaisa: 270000,
          updatedAt: "2026-12-11T10:00:00+05:30",
        },
      ],
    });
    expect(result).toEqual([
      {
        exchange: "NSE",
        tradingsymbol: "WIPRO",
        thesis: "Range breakout",
        stopPaisa: 240000,
        targetPaisa: 270000,
        updatedAt: "2026-12-11T10:00:00+05:30",
      },
    ]);
  });
});

describe("parseKiteHoldings", () => {
  it("parses holdings and keeps day_change_percentage as a plain number", () => {
    const result = parseKiteHoldings({
      status: "ok",
      holdings: [HOLDING],
      generated_at: "2026-12-11T10:00:00+05:30",
    });
    expect(result.holdings[0]).toEqual({
      tradingsymbol: "INFY",
      exchange: "NSE",
      quantity: 5,
      averagePricePaisa: 151050,
      lastPricePaisa: 151250,
      pnlPaisa: 1000,
      dayChangePercentage: 0.17,
    });
  });

  it("rejects a non-array holdings field", () => {
    expect(() =>
      parseKiteHoldings({ status: "ok", holdings: {}, generated_at: "2026-12-11T10:00:00+05:30" }),
    ).toThrow(KitePositionsError);
  });
});
