import { afterEach, describe, expect, it, vi } from "vitest";

import {
  addJournalEvidence,
  fetchJournal,
  fetchJournalEvidence,
  fetchMissedOpportunities,
  upsertJournalEntry,
} from "./paper";

afterEach(() => vi.unstubAllGlobals());

describe("journal decision quality", () => {
  it("parses decision quality distinct from review", async () => {
    const fetchMock = vi.fn().mockImplementation(
      async () =>
        new Response(
          JSON.stringify({
            entries: [
              {
                id: 1,
                symbol: "NSE:AAA",
                open_day: "2026-11-18",
                thesis: "Breakout",
                review: "Stopped out small",
                decision_quality: "good",
                decision_quality_note: "Followed the plan",
                created_at: "2026-11-18T10:00:00+05:30",
                updated_at: "2026-11-18T10:00:00+05:30",
              },
            ],
          }),
          { status: 200 },
        ),
    );
    vi.stubGlobal("fetch", fetchMock);

    const entries = await fetchJournal(1);
    expect(entries[0]!.decision_quality).toBe("good");
    expect(entries[0]!.decision_quality_note).toBe("Followed the plan");
    expect(entries[0]!.review).toBe("Stopped out small");
  });

  it("sends decision quality fields on upsert, defaulting to null", async () => {
    const fetchMock = vi.fn().mockImplementation(
      async () =>
        new Response(
          JSON.stringify({
            id: 1,
            symbol: "NSE:AAA",
            open_day: "2026-11-18",
            thesis: "Breakout",
            review: null,
            decision_quality: null,
            decision_quality_note: null,
            created_at: "2026-11-18T10:00:00+05:30",
            updated_at: "2026-11-18T10:00:00+05:30",
          }),
          { status: 200 },
        ),
    );
    vi.stubGlobal("fetch", fetchMock);

    await upsertJournalEntry(1, "NSE:AAA", "2026-11-18", "Breakout", null, "token");
    const body = JSON.parse(fetchMock.mock.calls[0]![1].body as string);
    expect(body.decision_quality).toBeNull();
    expect(body.decision_quality_note).toBeNull();

    await upsertJournalEntry(1, "NSE:AAA", "2026-11-18", null, null, "token", "poor", "Chased it");
    const second = JSON.parse(fetchMock.mock.calls[1]![1].body as string);
    expect(second.decision_quality).toBe("poor");
    expect(second.decision_quality_note).toBe("Chased it");
  });

  it("rejects an unrecognised decision quality value", async () => {
    const fetchMock = vi.fn().mockImplementation(
      async () =>
        new Response(
          JSON.stringify({
            id: 1,
            symbol: "NSE:AAA",
            open_day: "2026-11-18",
            thesis: "x",
            review: null,
            decision_quality: "excellent",
            decision_quality_note: null,
            created_at: "2026-11-18T10:00:00+05:30",
            updated_at: "2026-11-18T10:00:00+05:30",
          }),
          { status: 200 },
        ),
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(fetchJournal(1)).rejects.toThrow();
  });
});

describe("journal evidence timeline", () => {
  it("fetches and appends timed evidence", async () => {
    const fetchMock = vi
      .fn()
      .mockImplementationOnce(
        async () =>
          new Response(
            JSON.stringify({
              entries: [
                {
                  id: 1,
                  captured_at: "2026-11-18T10:00:00+05:30",
                  source: "manual",
                  note: "Entered",
                },
              ],
            }),
            { status: 200 },
          ),
      )
      .mockImplementationOnce(
        async () =>
          new Response(
            JSON.stringify({
              id: 2,
              captured_at: "2026-11-18T10:15:00+05:30",
              source: "scanner",
              note: "Confirmed",
            }),
            { status: 201 },
          ),
      );
    vi.stubGlobal("fetch", fetchMock);

    const list = await fetchJournalEvidence(1, 5);
    expect(list[0]!.source).toBe("manual");

    const added = await addJournalEvidence(1, 5, "scanner", "Confirmed", "token");
    expect(added.source).toBe("scanner");
    expect(fetchMock.mock.calls[1]![0]).toBe("/api/paper/accounts/1/journal/5/evidence");
  });
});

describe("missed opportunities", () => {
  it("parses entries and an optional note", async () => {
    const fetchMock = vi.fn().mockImplementation(
      async () =>
        new Response(
          JSON.stringify({
            entries: [
              {
                symbol: "NSE:BBB",
                signal_day: "2026-11-18",
                first_confirmed_at: "2026-11-18T14:30:00+05:30",
              },
            ],
            note: null,
          }),
          { status: 200 },
        ),
    );
    vi.stubGlobal("fetch", fetchMock);

    const result = await fetchMissedOpportunities(1);
    expect(result.entries).toEqual([
      {
        symbol: "NSE:BBB",
        signal_day: "2026-11-18",
        first_confirmed_at: "2026-11-18T14:30:00+05:30",
      },
    ]);
    expect(result.note).toBeNull();
  });

  it("surfaces an honest note when scanner retention is unavailable", async () => {
    const fetchMock = vi.fn().mockImplementation(
      async () =>
        new Response(
          JSON.stringify({
            entries: [],
            note: "Scanner observation retention is not available yet.",
          }),
          { status: 200 },
        ),
    );
    vi.stubGlobal("fetch", fetchMock);

    const result = await fetchMissedOpportunities(1);
    expect(result.entries).toEqual([]);
    expect(result.note).toBe("Scanner observation retention is not available yet.");
  });
});
