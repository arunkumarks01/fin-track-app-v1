import { describe, expect, it } from "vitest";

import { parseCandidates } from "./scoring";

const BASE = {
  symbol: "NSE:RELIANCE",
  kind: "equity",
  mode: "swing",
  interval: "D",
  source: "Kite daily (adjusted)",
  as_of: "2026-12-11T10:00:00+00:00",
  latest_bar: 1763663400,
  previous_bar: 1763577000,
  latest_benchmark_session: null,
  data_status: "ok",
  news: { status: "unknown", reason: "News provider is disabled" },
  fundamentals: null,
};

function evaluation(overrides: Record<string, unknown>) {
  return {
    id: "ema_golden_cross_long",
    name: "EMA 50/200 cross",
    revision: 1,
    direction: "long",
    status: "no_match",
    invalidation: "EMA 50 crosses back through EMA 200.",
    reason: null,
    trade_plan: null,
    contract: null,
    conviction: {
      win_probability_pct: null,
      observations: null,
      minimum_observations: null,
      wins: null,
      evaluated_through: null,
    },
    evidence: [],
    ...overrides,
  };
}

describe("parseCandidates lifecycle", () => {
  it("treats a strict no_match with no scan_status as not developing", () => {
    const parsed = parseCandidates({ ...BASE, evaluations: [evaluation({})], score: null });
    expect(parsed.evaluations).toHaveLength(1);
    const [first] = parsed.evaluations;
    expect(first?.status).toBe("no_match");
    expect(first?.lifecycle).toBe("no_match");
  });

  it("surfaces a near-miss as developing via scan_status, distinct from raw status", () => {
    const parsed = parseCandidates({
      ...BASE,
      evaluations: [evaluation({ scan_status: "developing" })],
      score: null,
    });
    expect(parsed.evaluations).toHaveLength(1);
    const [first] = parsed.evaluations;
    // The underlying evidence-based status stays a strict no_match (the scanner's
    // early-warning label is additive, it never changes what the rules actually found).
    expect(first?.status).toBe("no_match");
    expect(first?.lifecycle).toBe("developing");
  });

  it("keeps a matched setup's lifecycle as matched", () => {
    const parsed = parseCandidates({
      ...BASE,
      evaluations: [evaluation({ status: "matched", scan_status: "matched" })],
      score: null,
    });
    expect(parsed.evaluations).toHaveLength(1);
    expect(parsed.evaluations[0]?.lifecycle).toBe("matched");
  });

  it("rejects an unrecognised scan_status rather than guessing", () => {
    expect(() =>
      parseCandidates({
        ...BASE,
        evaluations: [evaluation({ scan_status: "confirmed" })],
        score: null,
      }),
    ).toThrow();
  });
});
