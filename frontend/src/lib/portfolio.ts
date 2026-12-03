type Data = Record<string, unknown>;

function record(value: unknown): Data {
  if (value && typeof value === "object" && !Array.isArray(value)) return value as Data;
  throw new Error("Invalid portfolio response.");
}
function rows(value: unknown): Data[] {
  if (!Array.isArray(value)) throw new Error("Invalid portfolio list.");
  return value.map(record);
}
function integer(value: unknown): number {
  if (typeof value === "number" && Number.isSafeInteger(value)) return value;
  throw new Error("Invalid portfolio amount.");
}
function text(value: unknown): string {
  if (typeof value === "string") return value;
  throw new Error("Invalid portfolio text.");
}
function optional(value: unknown): string | null {
  return value == null ? null : text(value);
}
function optionalInt(value: unknown): number | null {
  return value == null ? null : integer(value);
}

export type Recommendation = "buy_more" | "hold" | "consider_sell" | "review";

export interface PortfolioSummary {
  id: number;
  name: string;
  description: string | null;
  holding_count: number;
}

export interface Holding {
  id: number;
  symbol: string;
  quantity: number;
  cost_paisa: number;
}

export interface HoldingAnalysis {
  symbol: string;
  quantity: number;
  cost_paisa: number;
  mark_paisa: number | null;
  unrealized_paisa: number | null;
  unrealized_pct: number | null;
  data_status: string;
  score: { total: number; blocked: boolean } | null;
  recommendation: Recommendation;
}

export interface PortfolioAnalysis {
  portfolio_id: number;
  name: string;
  total_cost_paisa: number;
  total_unrealized_paisa: number;
  holdings: HoldingAnalysis[];
}

async function request(path: string, method = "GET", payload?: unknown, token?: string) {
  const credential = token?.trim();
  if (method !== "GET" && !credential) {
    throw new Error("Enter your Admin API token to change portfolios.");
  }
  const res = await fetch(`/api/portfolio${path}`, {
    method,
    cache: "no-store",
    redirect: "error",
    ...(payload !== undefined ? { body: JSON.stringify(payload) } : {}),
    headers: {
      "Content-Type": "application/json",
      ...(credential ? { Authorization: `Bearer ${credential}` } : {}),
    },
  });
  if (res.status === 401) {
    throw new Error("Admin API token rejected. Check the token and try again.");
  }
  if (res.status === 204) return {};
  const body: unknown = await res.json().catch(() => null);
  if (!res.ok) {
    const detail = body && typeof body === "object" && "detail" in body ? body.detail : undefined;
    throw new Error(
      typeof detail === "string" ? detail : `Portfolio request failed (${res.status}).`,
    );
  }
  return record(body);
}

export async function listPortfolios(): Promise<PortfolioSummary[]> {
  const body = await request("/portfolios");
  return rows(body.portfolios).map((p) => ({
    id: integer(p.id),
    name: text(p.name),
    description: optional(p.description),
    holding_count: integer(p.holding_count),
  }));
}

export async function getPortfolio(
  id: number,
): Promise<{ id: number; name: string; description: string | null; holdings: Holding[] }> {
  const body = await request(`/portfolios/${id}`);
  return {
    id: integer(body.id),
    name: text(body.name),
    description: optional(body.description),
    holdings: rows(body.holdings).map((h) => ({
      id: integer(h.id),
      symbol: text(h.symbol),
      quantity: integer(h.quantity),
      cost_paisa: integer(h.cost_paisa),
    })),
  };
}

export async function createPortfolio(
  name: string,
  description: string | null,
  token: string,
): Promise<number> {
  const body = await request("/portfolios", "POST", { name, description }, token);
  return integer(body.id);
}

export async function deletePortfolio(id: number, token: string): Promise<void> {
  await request(`/portfolios/${id}`, "DELETE", undefined, token);
}

export async function upsertHolding(
  portfolioId: number,
  symbol: string,
  quantity: number,
  cost_paisa: number,
  token: string,
): Promise<void> {
  await request(
    `/portfolios/${portfolioId}/holdings`,
    "PUT",
    { symbol, quantity, cost_paisa },
    token,
  );
}

export async function removeHolding(
  portfolioId: number,
  symbol: string,
  token: string,
): Promise<void> {
  await request(
    `/portfolios/${portfolioId}/holdings/${encodeURIComponent(symbol)}`,
    "DELETE",
    undefined,
    token,
  );
}

export async function analysePortfolio(id: number): Promise<PortfolioAnalysis> {
  const body = await request(`/portfolios/${id}/analysis`);
  const hs = rows(body.holdings).map((h) => {
    const scoreRaw = h.score && typeof h.score === "object" ? record(h.score) : null;
    return {
      symbol: text(h.symbol),
      quantity: integer(h.quantity),
      cost_paisa: integer(h.cost_paisa),
      mark_paisa: optionalInt(h.mark_paisa),
      unrealized_paisa: optionalInt(h.unrealized_paisa),
      unrealized_pct: h.unrealized_pct == null ? null : (h.unrealized_pct as number),
      data_status: text(h.data_status),
      score: scoreRaw
        ? { total: integer(scoreRaw.total), blocked: scoreRaw.blocked === true }
        : null,
      recommendation: text(h.recommendation) as Recommendation,
    };
  });
  return {
    portfolio_id: integer(body.portfolio_id),
    name: text(body.name),
    total_cost_paisa: integer(body.total_cost_paisa),
    total_unrealized_paisa: integer(body.total_unrealized_paisa),
    holdings: hs,
  };
}
