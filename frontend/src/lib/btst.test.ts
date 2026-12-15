import { describe, expect, it } from "vitest";

import { BtstError, isFullCandidate, parseBtstHistory } from "./btst";

function gapStudy(sampleSize: number) {
  return {
    definition: { event: "x", friday_only: false, minimum_close_location_pct: 60 },
    sample_size: sampleSize,
    gap_up_count: 1,
    gap_down_count: 0,
    unchanged_count: 0,
    gap_up_pct: 100.0,
    gap_down_pct: 0.0,
    average_gap_pct: 0.5,
    average_gap_up_pct: 0.5,
    average_gap_down_pct: null,
    minimum_gap_pct: 0.5,
    maximum_gap_pct: 0.5,
    skipped_missing_session_pairs: 0,
    observations: [],
    limitations: ["Small samples are unreliable."],
  };
}

const COMPARISON = {
  cash: {
    actionable: true,
    note: "Buy today, sell tomorrow in the underlying — the actionable BTST trade.",
    max_loss_note: "Unlimited downside to zero; no time decay; full capital required.",
  },
  options: {
    available: true,
    max_loss_note: "Limited to the premium paid (CE 250000p strike).",
    liquidity: { oi: 12000, spread_bps: 44.4, assessment: "adequate" },
    iv_pct: 22.5,
    time_decay: {
      theta_paisa_per_day: -12.3,
      days_to_expiry: 13.0,
      estimated_decay_to_next_session_paisa: -12,
      note: "Linear extrapolation of today's theta at constant spot and IV, not a quote.",
    },
    weekend_risk: false,
    weekend_risk_note: null,
  },
};

const SCENARIOS = [
  {
    scenario: "gap_up",
    gap_pct: 0.5,
    projected_open_paisa: 251250,
    cash_pnl_per_share_paisa: 1250,
    option_value_paisa: 5200,
  },
  {
    scenario: "flat",
    gap_pct: 0.0,
    projected_open_paisa: 250000,
    cash_pnl_per_share_paisa: 0,
    option_value_paisa: 4600,
  },
  {
    scenario: "gap_down",
    gap_pct: -0.5,
    projected_open_paisa: 248750,
    cash_pnl_per_share_paisa: -1250,
    option_value_paisa: 4000,
  },
];

const EVENT_RISK = {
  recent_announcements: [
    { announced_on: "2026-12-10", category: "other", body: "Investor call scheduled." },
  ],
  upcoming_board_meetings: [{ meeting_date: "2026-12-15", purpose: "Results", is_results: true }],
  economic_events: [
    {
      date: "2026-12-12",
      time: "17:30",
      timezone: "Asia/Kolkata",
      country: "IN",
      kind: "CPI",
      title: "CPI inflation",
      source_url: null,
    },
  ],
  flagged: true,
};

const CANDIDATE = {
  symbol: "NSE:RELIANCE",
  direction: "bullish",
  close_paisa: 250000,
  evidence: [
    {
      label: "Closing above the session VWAP",
      field: "close_paisa",
      comparison: ">",
      observed: 250000,
      threshold: 249000,
      threshold_field: "vwap_paisa",
      result: "pass",
      previous: false,
    },
  ],
  invalidation: "The next session opens back through today's close in the opposite direction.",
  option_contract: {
    type: "CE",
    expiry: "2026-12-24",
    strike_paisa: 250000,
    bid_paisa: 4500,
    ask_paisa: 4700,
    iv_pct: 22.5,
    oi: 12000,
    snapshot_at: "2026-12-11T15:20:00+05:30",
  },
  historical: { overall: gapStudy(42), friday_only: gapStudy(8) },
  rank: 1,
  rank_score: 0.0245,
  rank_change: { status: "new", note: "Newly identified this scan." },
  comparison: COMPARISON,
  scenarios: SCENARIOS,
  event_risk: EVENT_RISK,
  still_active: true,
  invalidated_at: null,
  next_session: "2026-12-12",
  outcome: "pending",
  next_open_paisa: null,
  gap_pct: null,
  reassessed_at: null,
  premarket_outcome: null,
  premarket_price_paisa: null,
  premarket_checked_at: null,
};

const DAY = {
  trade_day: "2026-12-11",
  scanned_at: "2026-12-11T15:20:00+05:30",
  symbols_evaluated: 120,
  candidates_found: 1,
  note: null,
  candidates: [CANDIDATE],
};

describe("parseBtstHistory", () => {
  it("parses a scan day with a matched candidate", () => {
    const result = parseBtstHistory({ enabled: true, history: [DAY] });
    expect(result.enabled).toBe(true);
    const c = result.history[0]!.candidates[0]!;
    expect(isFullCandidate(c)).toBe(true);
    if (!isFullCandidate(c)) throw new Error("expected full candidate");
    expect(c.symbol).toBe("NSE:RELIANCE");
    expect(c.optionContract?.type).toBe("CE");
    expect(c.historical.overall.sampleSize).toBe(42);
    expect(c.rank).toBe(1);
    expect(c.invalidation).toBe(
      "The next session opens back through today's close in the opposite direction.",
    );
    expect(c.rankChange).toEqual({ status: "new", note: "Newly identified this scan." });
    expect(c.comparison?.options.available).toBe(true);
    expect(c.scenarios).toHaveLength(3);
    expect(c.eventRisk?.flagged).toBe(true);
    expect(c.stillActive).toBe(true);
  });

  it("keeps a no-trade day instead of hiding it", () => {
    const noTrade = {
      ...DAY,
      candidates_found: 0,
      candidates: [],
      note: "No symbol met the BTST criteria this session.",
    };
    const result = parseBtstHistory({ enabled: true, history: [noTrade] });
    expect(result.history[0]!.candidates).toEqual([]);
    expect(result.history[0]!.note).toContain("No symbol met");
  });

  it("accepts a cash-only candidate with no eligible contract", () => {
    const cashOnly = {
      ...CANDIDATE,
      option_contract: null,
      comparison: {
        cash: COMPARISON.cash,
        options: { available: false, reason: "No eligible contract." },
      },
      scenarios: SCENARIOS.map((s) => ({ ...s, option_value_paisa: null })),
    };
    const result = parseBtstHistory({
      enabled: true,
      history: [{ ...DAY, candidates: [cashOnly] }],
    });
    const c = result.history[0]!.candidates[0]!;
    if (!isFullCandidate(c)) throw new Error("expected full candidate");
    expect(c.optionContract).toBeNull();
    expect(c.comparison?.options).toEqual({ available: false, reason: "No eligible contract." });
  });

  it("parses a reassessed outcome, distinct from a premarket check", () => {
    const reassessed = {
      ...CANDIDATE,
      outcome: "gap_against",
      next_open_paisa: 248000,
      gap_pct: -0.8,
      reassessed_at: "2026-12-12T09:16:00+05:30",
      premarket_outcome: "gap_down",
      premarket_price_paisa: 248500,
      premarket_checked_at: "2026-12-12T09:18:00+05:30",
    };
    const result = parseBtstHistory({
      enabled: true,
      history: [{ ...DAY, candidates: [reassessed] }],
    });
    const c = result.history[0]!.candidates[0]!;
    if (!isFullCandidate(c)) throw new Error("expected full candidate");
    expect(c.outcome).toBe("gap_against");
    expect(c.gapPct).toBe(-0.8);
    expect(c.premarketOutcome).toBe("gap_down");
    expect(c.premarketPricePaisa).toBe(248500);
  });

  it("parses a rank-only snapshot from a scan superseded the same day", () => {
    const snapshot = {
      symbol: "NSE:RELIANCE",
      direction: "bullish",
      rank: 1,
      rank_score: 0.0245,
      still_active: true,
      detail: "superseded_by_a_later_scan_the_same_day",
    };
    const result = parseBtstHistory({
      enabled: true,
      history: [{ ...DAY, candidates: [snapshot] }],
    });
    const c = result.history[0]!.candidates[0]!;
    expect(isFullCandidate(c)).toBe(false);
    if (isFullCandidate(c)) throw new Error("expected a snapshot");
    expect(c.detail).toBe("superseded_by_a_later_scan_the_same_day");
    expect(c.rank).toBe(1);
  });

  it("rejects an unexpected shape rather than guessing", () => {
    expect(() => parseBtstHistory(null)).toThrow(BtstError);
    expect(() => parseBtstHistory({ enabled: true, history: "nope" })).toThrow(BtstError);
    expect(() => parseBtstHistory({ enabled: true, history: [{ ...DAY, trade_day: 1 }] })).toThrow(
      BtstError,
    );
  });
});
