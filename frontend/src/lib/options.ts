/** Strict client for the options payoff and strategy catalog API. */

type RecordValue = Record<string, unknown>;

export class OptionsRequestError extends Error {}

function fail(field: string): never {
  throw new OptionsRequestError(`Unexpected options response (${field}).`);
}

function record(value: unknown, field: string): RecordValue {
  if (!value || typeof value !== "object" || Array.isArray(value)) fail(field);
  return value as RecordValue;
}

function rows(value: unknown, field: string): RecordValue[] {
  if (!Array.isArray(value)) fail(field);
  return value.map((v, i) => record(v, `${field}[${i}]`));
}

function text(r: RecordValue, field: string): string {
  if (typeof r[field] !== "string") fail(field);
  return r[field] as string;
}

function integer(r: RecordValue, field: string): number {
  if (typeof r[field] !== "number" || !Number.isInteger(r[field])) fail(field);
  return r[field] as number;
}

function optionalInteger(r: RecordValue, field: string): number | null {
  if (r[field] === null || r[field] === undefined) return null;
  if (typeof r[field] !== "number" || !Number.isInteger(r[field])) fail(field);
  return r[field] as number;
}

function integerList(r: RecordValue, field: string): number[] {
  if (!Array.isArray(r[field])) fail(field);
  return (r[field] as unknown[]).map((v, i) => {
    if (typeof v !== "number" || !Number.isInteger(v)) fail(`${field}[${i}]`);
    return v as number;
  });
}

// ─── strategy catalog ─────────────────────────────────────────────────────────

export interface StrategyMeta {
  id: string;
  name: string;
  legs_count: number;
  description: string;
  outlook: string;
  max_risk: "limited" | "unlimited";
  max_reward: "limited" | "unlimited";
  typical_use: string;
}

export async function fetchStrategyCatalog(): Promise<StrategyMeta[]> {
  const resp = await fetch("/api/options/strategies");
  if (!resp.ok) throw new OptionsRequestError(`HTTP ${resp.status}`);
  const root = record(await resp.json(), "root");
  return rows(root["strategies"], "strategies").map((r) => ({
    id: text(r, "id"),
    name: text(r, "name"),
    legs_count: integer(r, "legs_count"),
    description: text(r, "description"),
    outlook: text(r, "outlook"),
    max_risk: text(r, "max_risk") as "limited" | "unlimited",
    max_reward: text(r, "max_reward") as "limited" | "unlimited",
    typical_use: text(r, "typical_use"),
  }));
}

// ─── payoff calculation ───────────────────────────────────────────────────────

export type OptionType = "call" | "put" | "stock";
export type Side = "buy" | "sell";

export interface LegInput {
  option_type: OptionType;
  side: Side;
  strike_paisa: number;
  premium_paisa: number;
  quantity: number;
  lot_size: number;
}

export interface CurvePoint {
  price_paisa: number;
  pnl_paisa: number;
}

export interface PayoffResult {
  curve: CurvePoint[];
  breakeven_prices_paisa: number[];
  max_profit_paisa: number | null;
  max_loss_paisa: number | null;
  net_premium_paisa: number;
  spot_paisa: number | null;
}

export async function computePayoff(
  legs: LegInput[],
  spot_paisa?: number | null,
): Promise<PayoffResult> {
  const resp = await fetch("/api/options/payoff", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ legs, spot_paisa: spot_paisa ?? null }),
  });
  if (!resp.ok) {
    const body = await resp.json().catch(() => null);
    const detail =
      body && typeof body === "object" && "detail" in body
        ? String(body.detail)
        : `HTTP ${resp.status}`;
    throw new OptionsRequestError(detail);
  }
  const root = record(await resp.json(), "root");
  const curveRaw = rows(root["curve"], "curve");
  return {
    curve: curveRaw.map((r) => ({
      price_paisa: integer(r, "price_paisa"),
      pnl_paisa: integer(r, "pnl_paisa"),
    })),
    breakeven_prices_paisa: integerList(root, "breakeven_prices_paisa"),
    max_profit_paisa: optionalInteger(root, "max_profit_paisa"),
    max_loss_paisa: optionalInteger(root, "max_loss_paisa"),
    net_premium_paisa: integer(root, "net_premium_paisa"),
    spot_paisa: optionalInteger(root, "spot_paisa"),
  };
}
