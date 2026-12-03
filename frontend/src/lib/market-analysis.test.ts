import { afterEach, describe, expect, it, vi } from "vitest";
import { analyze, isMarketWindow, parseAnalysis } from "./market-analysis";

const REPORT = {
  schema_version: 1,
  analysis_id: 1,
  symbol: "NSE:NIFTY BANK",
  mode: "intraday",
  interval: "5m",
  as_of: "2026-12-03T05:00:00Z",
  status: "partial",
  derivatives_available: true,
  summary: { headline: "Price available", next_step: "Wait for candle close", evidence: [] },
  price: { paisa: 6300000, basis: "last available candle close" },
  freshness: { status: "observed" },
  trend: { direction: "unavailable", values: { ema_20_paisa: null } },
  chart: [
    {
      t: 1796274000,
      open_paisa: 6300000,
      high_paisa: 6310000,
      low_paisa: 6290000,
      close_paisa: 6300000,
      ema_20_paisa: null,
      ema_50_paisa: null,
      state: "forming",
    },
  ],
  limitations: ["Insufficient history"],
  refresh_seconds: 60,
  sections: { structure: { status: "not_implemented", reason: "Phase 2" } },
};

afterEach(() => vi.unstubAllGlobals());
describe("market analysis contracts", () => {
  it("preserves timeframe and breakout timestamps for display", () => {
    const report = parseAnalysis({
      ...REPORT,
      multi_timeframe: {
        agreement: "conflict",
        timeframes: [{ interval: "5m", direction: "bearish", latest_closed_at: 1796274000 }],
      },
      structure: {
        reason: "Confirmed swings",
        levels: [{ kind: "support", price_paisa: 10000 }],
        events: [{ type: "breakdown", price_paisa: 10000, at: 1796274000 }],
      },
      volume_context: { reason: "No volume" },
    });
    expect(report.timeframes[0]?.latestClosedAt).toBe(1796274000);
    expect(report.events[0]?.at).toBe(1796274000);
    expect(report.vwap).toBeNull();
  });
  it("preserves unavailable readings and marks forming price points", () => {
    const report = parseAnalysis(REPORT);
    expect(report.values.ema_20_paisa).toBeNull();
    expect(report.chart[0]).toMatchObject({ open: 6300000, high: 6310000, low: 6290000 });
    expect(report.chart[0]!.forming).toBe(6300000);
    expect(report.sections[0]!.reason).toBe("Phase 2");
  });
  it("rejects unsupported schemas and non-finite chart values", () => {
    expect(() => parseAnalysis({ ...REPORT, schema_version: 2 })).toThrow("version");
    expect(() => parseAnalysis({ ...REPORT, price: { paisa: NaN } })).toThrow();
    expect(() =>
      parseAnalysis({ ...REPORT, chart: [{ ...REPORT.chart[0], close_paisa: Infinity }] }),
    ).toThrow();
  });
  it("blocks saving without credentials", async () => {
    const fetch = vi.fn();
    vi.stubGlobal("fetch", fetch);
    await expect(analyze({ symbol: "NSE:NIFTY BANK", mode: "intraday" }, " ")).rejects.toThrow(
      "token",
    );
    expect(fetch).not.toHaveBeenCalled();
  });
  it("sends the selected historical instant and trims credentials", async () => {
    const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify(REPORT), { status: 201 }));
    vi.stubGlobal("fetch", fetch);
    const input = {
      symbol: "NSE:NIFTY BANK",
      mode: "intraday" as const,
      as_of: "2026-12-02T05:00:00Z",
    };
    await analyze(input, " token ");
    expect(fetch.mock.calls[0]![1].headers.Authorization).toBe("Bearer token");
    expect(JSON.parse(fetch.mock.calls[0]![1].body)).toEqual(input);
  });
  it("explains rejected credentials", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("{}", { status: 401 })));
    await expect(analyze({ symbol: "NSE:TEST", mode: "swing" }, "wrong")).rejects.toThrow(
      "rejected",
    );
  });
  it("uses IST and regular weekdays for automatic refresh", () => {
    expect(isMarketWindow(new Date("2026-12-03T03:45:00Z"))).toBe(true);
    expect(isMarketWindow(new Date("2026-12-03T03:44:00Z"))).toBe(false);
    expect(isMarketWindow(new Date("2026-12-03T10:30:00Z"))).toBe(false);
    expect(isMarketWindow(new Date("2026-12-05T05:00:00Z"))).toBe(false);
  });
});
