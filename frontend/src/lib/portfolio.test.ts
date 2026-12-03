import { afterEach, describe, expect, it, vi } from "vitest";

import { createPortfolio, deletePortfolio, removeHolding, upsertHolding } from "./portfolio";

afterEach(() => vi.unstubAllGlobals());

describe("portfolio mutation authentication", () => {
  it("sends the entered token on every portfolio mutation", async () => {
    const fetchMock = vi
      .fn()
      .mockImplementation(async () => new Response(JSON.stringify({ id: 7 }), { status: 201 }));
    vi.stubGlobal("fetch", fetchMock);

    expect(await createPortfolio("Savings", null, "  test-token  ")).toBe(7);
    await deletePortfolio(7, "test-token");
    await upsertHolding(7, "NSE:RELIANCE", 10, 2500000, "test-token");
    await removeHolding(7, "NSE:RELIANCE", "test-token");

    expect(fetchMock.mock.calls.map((call) => [call[0], call[1].method])).toEqual([
      ["/api/portfolio/portfolios", "POST"],
      ["/api/portfolio/portfolios/7", "DELETE"],
      ["/api/portfolio/portfolios/7/holdings", "PUT"],
      ["/api/portfolio/portfolios/7/holdings/NSE%3ARELIANCE", "DELETE"],
    ]);
    for (const [, options] of fetchMock.mock.calls) {
      expect(options.headers.Authorization).toBe("Bearer test-token");
    }
  });

  it("blocks missing credentials before sending a mutation", async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);

    await expect(createPortfolio("Savings", null, "  ")).rejects.toThrow(
      "Enter your Admin API token",
    );
    await expect(deletePortfolio(7, "")).rejects.toThrow("Enter your Admin API token");
    await expect(upsertHolding(7, "NSE:RELIANCE", 10, 2500000, "")).rejects.toThrow(
      "Enter your Admin API token",
    );
    await expect(removeHolding(7, "NSE:RELIANCE", "")).rejects.toThrow(
      "Enter your Admin API token",
    );
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("explains rejected credentials", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response('{"detail":"unauthorized"}', { status: 401 })),
    );
    await expect(createPortfolio("Savings", null, "wrong-token")).rejects.toThrow(
      "Admin API token rejected. Check the token and try again.",
    );
  });
});
