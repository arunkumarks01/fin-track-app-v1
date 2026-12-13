import { afterEach, describe, expect, it, vi } from "vitest";
import {
  fetchEventStudyCatalog,
  parseEventStudyResult,
  parseResult,
  parseRuns,
  runEventStudy,
} from "./backtest";

afterEach(() => vi.unstubAllGlobals());

const run = {
  id: 1,
  strategy_id: "rsi_bounce_long",
  strategy_revision: 1,
  symbol: "NSE:AAA",
  start_day: "2025-01-01",
  end_day: "2025-12-31",
  capital_paisa: 1000000,
  status: "failed",
  detail: "Incomplete coverage",
  assumptions: { quantity: 10 },
  result_state: null,
};

describe("persisted backtest responses", () => {
  it("keeps failed runs distinct from a zero-return result", () => {
    const rows = parseRuns({ runs: [{ ...run, net_paisa: null, closed_trades: null }] });
    expect(rows[0]!.net).toBeNull();
    expect(rows[0]!.status).toBe("failed");
    const result = parseResult({ run, metrics: null, fills: [], equity: [] });
    expect(result.metrics).toBeNull();
    expect(result.run.detail).toBe("Incomplete coverage");
  });
  it("rejects unsafe money and unknown status", () => {
    expect(() => parseRuns({ runs: [{ ...run, capital_paisa: 1.5 }] })).toThrow();
    expect(() => parseRuns({ runs: [{ ...run, status: "successful" }] })).toThrow();
  });
  it("preserves marked equity, costs and partial realized fills", () => {
    const result = parseResult({
      run: { ...run, status: "completed", result_state: { quantity: 6 } },
      metrics: {
        ending_equity_paisa: 990000,
        net_paisa: -10000,
        closed_trades: 0,
        wins: 0,
        losses: 0,
        max_drawdown_numerator: 1,
        max_drawdown_denominator: 100,
        gross_profit_paisa: 0,
        gross_loss_paisa: 0,
      },
      fills: [
        {
          id: 1,
          trade_day: "2025-01-02",
          side: "sell",
          quantity: 4,
          price_paisa: 10000,
          fees_paisa: 100,
          realized_paisa: -500,
          reason: "stop_hit",
        },
      ],
      equity: [{ trade_day: "2025-01-02", equity_paisa: 990000 }],
    });
    expect(result.metrics?.drawdown).toBe(0.01);
    expect(result.fills[0]!.fees).toBe(100);
    expect(result.run.state?.quantity).toBe(6);
  });
});

describe("event study catalog and results", () => {
  it("fetches the catalog's plain-English questions", async () => {
    const fetchMock = vi.fn().mockImplementation(
      async () =>
        new Response(
          JSON.stringify({
            studies: [
              {
                id: "rsi-extension",
                question: "After RSI crosses, what happens next?",
                parameters: { period: "RSI lookback, default 14" },
              },
            ],
          }),
          { status: 200 },
        ),
    );
    vi.stubGlobal("fetch", fetchMock);

    const catalog = await fetchEventStudyCatalog();
    expect(catalog).toEqual([
      {
        id: "rsi-extension",
        question: "After RSI crosses, what happens next?",
        parameters: { period: "RSI lookback, default 14" },
      },
    ]);
  });

  it("parses the shared forward-return distribution shape", () => {
    const result = parseEventStudyResult({
      definition: { event: "x", horizon_sessions: 1 },
      sample_size: 2,
      mean: 1.5,
      median: 1.5,
      stdev: 0.5,
      minimum: 1.0,
      maximum: 2.0,
      up_count: 2,
      down_count: 0,
      unchanged_count: 0,
      skipped_missing_session_pairs: 0,
      observations: [{ signal_date: "2026-01-05", forward_return_pct: 1.5 }],
      limitations: ["Past gaps do not predict future outcomes."],
    });
    expect(result.sampleSize).toBe(2);
    expect(result.mean).toBe(1.5);
    expect(result.upCount).toBe(2);
    expect(result.observations[0]!.signal_date).toBe("2026-01-05");
  });

  it("parses the overnight-gap study's own field names into the same shape", () => {
    const result = parseEventStudyResult({
      definition: { event: "x" },
      sample_size: 1,
      gap_up_count: 1,
      gap_down_count: 0,
      unchanged_count: 0,
      average_gap_pct: 2.0,
      median_gap_pct: 2.0,
      stdev_gap_pct: 0.0,
      minimum_gap_pct: 2.0,
      maximum_gap_pct: 2.0,
      skipped_missing_session_pairs: 0,
      observations: [],
      limitations: [],
    });
    expect(result.mean).toBe(2.0);
    expect(result.upCount).toBe(1);
  });

  it("rejects a non-numeric, non-string observation value", () => {
    expect(() =>
      parseEventStudyResult({
        definition: {},
        sample_size: 1,
        skipped_missing_session_pairs: 0,
        observations: [{ nested: { oops: true } }],
        limitations: [],
      }),
    ).toThrow();
  });

  it("builds the query string and parses the response for runEventStudy", async () => {
    const fetchMock = vi.fn().mockImplementation(
      async () =>
        new Response(
          JSON.stringify({
            definition: { event: "x" },
            sample_size: 0,
            skipped_missing_session_pairs: 0,
            observations: [],
            limitations: [],
          }),
          { status: 200 },
        ),
    );
    vi.stubGlobal("fetch", fetchMock);

    await runEventStudy("rsi-extension", "nse:aaa", "2026-01-01", "2026-02-01", {
      period: 14,
      direction: "oversold",
    });
    const url = fetchMock.mock.calls[0]![0] as string;
    expect(url).toContain("/api/backtest/event-studies/rsi-extension?");
    expect(url).toContain("symbol=NSE%3AAAA");
    expect(url).toContain("period=14");
    expect(url).toContain("direction=oversold");
  });
});
