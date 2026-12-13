import { describe, expect, it } from "vitest";

import {
  TelegramContractError,
  parseDeliveries,
  parsePreference,
  parsePreferences,
  parseQuietHours,
  parseStatus,
} from "./telegram";

describe("parseStatus", () => {
  it("parses configured + verified", () => {
    expect(parseStatus({ telegram_configured: true, delivery_verified: true })).toEqual({
      telegramConfigured: true,
      deliveryVerified: true,
    });
  });

  it("rejects a missing field", () => {
    expect(() => parseStatus({ telegram_configured: true })).toThrow(TelegramContractError);
  });
});

describe("parsePreferences", () => {
  it("parses a category list including the critical flag", () => {
    const body = {
      categories: [
        { category: "btst", enabled: true, cooldown_minutes: 0, critical: false },
        { category: "risk_alert", enabled: true, cooldown_minutes: 0, critical: true },
      ],
    };
    expect(parsePreferences(body)).toEqual([
      { category: "btst", enabled: true, cooldownMinutes: 0, critical: false },
      { category: "risk_alert", enabled: true, cooldownMinutes: 0, critical: true },
    ]);
  });

  it("rejects a non-array categories field", () => {
    expect(() => parsePreferences({ categories: {} })).toThrow(TelegramContractError);
  });
});

describe("parsePreference", () => {
  it("parses a single updated preference", () => {
    expect(parsePreference({ category: "btst", enabled: false, cooldown_minutes: 20 })).toEqual({
      category: "btst",
      enabled: false,
      cooldownMinutes: 20,
    });
  });
});

describe("parseQuietHours", () => {
  it("parses the quiet-hours window", () => {
    expect(
      parseQuietHours({ enabled: true, start_time: "22:00:00", end_time: "07:00:00" }),
    ).toEqual({ enabled: true, startTime: "22:00:00", endTime: "07:00:00" });
  });
});

describe("parseDeliveries", () => {
  it("parses sent and suppressed rows", () => {
    const body = {
      deliveries: [
        {
          category: "btst",
          sent_at: "2026-12-14T09:00:00+00:00",
          status: "sent",
          critical: false,
          dedupe_key: null,
          summary: "BTST: 2 candidates",
        },
        {
          category: "watchlist_signal",
          sent_at: "2026-12-14T09:05:00+00:00",
          status: "suppressed_quiet_hours",
          critical: false,
          dedupe_key: "watchlist:RELIANCE",
          summary: "RELIANCE developing",
        },
      ],
    };
    expect(parseDeliveries(body)).toEqual([
      {
        category: "btst",
        sentAt: "2026-12-14T09:00:00+00:00",
        status: "sent",
        critical: false,
        dedupeKey: null,
        summary: "BTST: 2 candidates",
      },
      {
        category: "watchlist_signal",
        sentAt: "2026-12-14T09:05:00+00:00",
        status: "suppressed_quiet_hours",
        critical: false,
        dedupeKey: "watchlist:RELIANCE",
        summary: "RELIANCE developing",
      },
    ]);
  });

  it("rejects an unknown status value", () => {
    const body = {
      deliveries: [
        {
          category: "btst",
          sent_at: "2026-12-14T09:00:00+00:00",
          status: "delivered",
          critical: false,
          dedupe_key: null,
          summary: "x",
        },
      ],
    };
    expect(() => parseDeliveries(body)).toThrow(TelegramContractError);
  });
});
