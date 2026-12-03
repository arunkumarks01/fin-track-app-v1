type Data = Record<string, unknown>;

function record(v: unknown): Data {
  if (!v || typeof v !== "object" || Array.isArray(v))
    throw new Error("Invalid analysis response.");
  return v as Data;
}
function text(v: unknown): string {
  if (typeof v !== "string") throw new Error("Invalid analysis text.");
  return v;
}
function number(v: unknown): number {
  if (typeof v !== "number" || !Number.isFinite(v)) throw new Error("Invalid analysis number.");
  return v;
}
function optionalNumber(v: unknown): number | null {
  return v === null ? null : number(v);
}
function list(v: unknown): unknown[] {
  if (!Array.isArray(v)) throw new Error("Invalid analysis list.");
  return v;
}

export type AnalysisMode = "intraday" | "swing" | "positional";
export type AnalysisRequest = { symbol: string; mode: AnalysisMode; as_of?: string };
export type AnalysisPoint = {
  t: number;
  open: number;
  high: number;
  low: number;
  close: number;
  ema20: number | null;
  ema50: number | null;
  state: string;
  forming: number | null;
};
export type Analysis = {
  id: number;
  symbol: string;
  mode: string;
  interval: string;
  asOf: string;
  status: string;
  headline: string;
  nextStep: string;
  evidence: string[];
  price: number | null;
  priceBasis: string;
  freshness: string;
  trend: string;
  values: Record<string, number | null>;
  chart: AnalysisPoint[];
  limitations: string[];
  refreshSeconds: number;
  sections: { name: string; reason: string }[];
  derivativesAvailable: boolean;
  agreement: string | null;
  timeframes: { interval: string; direction: string; latestClosedAt: number | null }[];
  levels: { kind: string; price: number }[];
  events: { type: string; price: number; at: number }[];
  structureReason: string | null;
  vwap: number | null;
  volumeReason: string | null;
  relativeVolume: number | null;
  consolidation: string | null;
  strategyDate: number | null;
  strategyReason: string | null;
  strategies: {
    id: string;
    name: string;
    status: string;
    evidence: { label: string; result: string }[];
  }[];
};
export function parseAnalysis(v: unknown): Analysis {
  const d = record(v);
  if (d.schema_version !== 1) throw new Error("Unsupported analysis version.");
  const summary = record(d.summary),
    trend = record(d.trend);
  const values = Object.fromEntries(
    Object.entries(record(trend.values)).map(([k, v]) => [k, optionalNumber(v)]),
  );
  if (typeof d.derivatives_available !== "boolean")
    throw new Error("Invalid derivatives availability.");
  return {
    id: number(d.analysis_id),
    symbol: text(d.symbol),
    mode: text(d.mode),
    interval: text(d.interval),
    asOf: text(d.as_of),
    status: text(d.status),
    headline: text(summary.headline),
    nextStep: text(summary.next_step),
    evidence: list(summary.evidence).map(text),
    price: optionalNumber(record(d.price).paisa),
    priceBasis: text(record(d.price).basis),
    freshness: text(record(d.freshness).status),
    trend: text(trend.direction),
    values,
    chart: list(d.chart).map((v) => {
      const p = record(v),
        close = number(p.close_paisa),
        state = text(p.state);
      return {
        t: number(p.t),
        open: number(p.open_paisa),
        high: number(p.high_paisa),
        low: number(p.low_paisa),
        close,
        ema20: optionalNumber(p.ema_20_paisa),
        ema50: optionalNumber(p.ema_50_paisa),
        state,
        forming: state === "forming" ? close : null,
      };
    }),
    limitations: list(d.limitations).map(text),
    refreshSeconds: number(d.refresh_seconds),
    sections: Object.entries(record(d.sections)).map(([name, v]) => ({
      name,
      reason: text(record(v).reason),
    })),
    derivativesAvailable: d.derivatives_available,
    agreement:
      d.multi_timeframe && Object.keys(record(d.multi_timeframe)).length
        ? text(record(d.multi_timeframe).agreement)
        : null,
    timeframes:
      d.multi_timeframe && Object.keys(record(d.multi_timeframe)).length
        ? list(record(d.multi_timeframe).timeframes).map((v) => ({
            interval: text(record(v).interval),
            direction: text(record(v).direction),
            latestClosedAt: optionalNumber(record(v).latest_closed_at),
          }))
        : [],
    levels:
      d.structure && Object.keys(record(d.structure)).length
        ? list(record(d.structure).levels).map((v) => ({
            kind: text(record(v).kind),
            price: number(record(v).price_paisa),
          }))
        : [],
    events:
      d.structure && Object.keys(record(d.structure)).length
        ? list(record(d.structure).events).map((v) => ({
            type: text(record(v).type),
            price: number(record(v).price_paisa),
            at: number(record(v).at),
          }))
        : [],
    structureReason:
      d.structure && Object.keys(record(d.structure)).length
        ? text(record(d.structure).reason)
        : null,
    vwap:
      d.volume_context && record(d.volume_context).vwap_paisa != null
        ? number(record(d.volume_context).vwap_paisa)
        : null,
    volumeReason:
      d.volume_context && Object.keys(record(d.volume_context)).length
        ? text(record(d.volume_context).reason)
        : null,
    relativeVolume:
      d.volume_context && record(d.volume_context).relative_volume != null
        ? number(record(d.volume_context).relative_volume)
        : null,
    consolidation:
      d.structure && record(d.structure).consolidation
        ? text(record(record(d.structure).consolidation).status)
        : null,
    strategyDate:
      d.strategy_signals && record(d.strategy_signals).as_of != null
        ? number(record(d.strategy_signals).as_of)
        : null,
    strategyReason:
      d.strategy_signals && Object.keys(record(d.strategy_signals)).length
        ? text(record(d.strategy_signals).reason)
        : null,
    strategies:
      d.strategy_signals && Object.keys(record(d.strategy_signals)).length
        ? list(record(d.strategy_signals).signals).map((v) => ({
            id: text(record(v).id),
            name: text(record(v).name),
            status: text(record(v).status),
            evidence: list(record(v).evidence).map((e) => ({
              label: text(record(e).label),
              result: text(record(e).result),
            })),
          }))
        : [],
  };
}
async function request(path: string, body?: AnalysisRequest, token?: string): Promise<unknown> {
  if (body && !token?.trim()) throw new Error("Enter the Admin API token to save an analysis.");
  const r = await fetch(`/api/market-analysis${path}`, {
    method: body ? "POST" : "GET",
    cache: "no-store",
    redirect: "error",
    ...(body
      ? {
          body: JSON.stringify(body),
          headers: { "Content-Type": "application/json", Authorization: `Bearer ${token!.trim()}` },
        }
      : {}),
  });
  if (r.status === 401) throw new Error("Admin API token rejected. Check the token and retry.");
  const data: unknown = await r.json();
  if (!r.ok) {
    const detail = record(data).detail;
    throw new Error(typeof detail === "string" ? detail : `Analysis failed (${r.status}).`);
  }
  return data;
}
export async function analyze(body: AnalysisRequest, token: string) {
  return parseAnalysis(await request("/analyze", body, token));
}
export async function fetchAnalysis(id: number) {
  return parseAnalysis(await request(`/analyses/${id}`));
}
export async function fetchAnalysisSymbols(q: string) {
  return list(record(await request(`/symbols?q=${encodeURIComponent(q)}`)).symbols).map((v) => {
    const d = record(v);
    return { symbol: text(d.symbol), kind: text(d.kind) };
  });
}
export async function fetchAnalysisHistory(symbol: string, mode: string) {
  const d = record(await request(`/history?symbol=${encodeURIComponent(symbol)}&mode=${mode}`));
  return list(d.history).map((v) => {
    const r = record(v);
    return { id: number(r.analysis_id), asOf: text(r.as_of), headline: text(r.headline) };
  });
}
export function isMarketWindow(now: Date): boolean {
  const parts = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Asia/Kolkata",
    weekday: "short",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(now);
  const get = (key: string) => parts.find((p) => p.type === key)?.value ?? "";
  const minutes = Number(get("hour")) * 60 + Number(get("minute"));
  return !["Sat", "Sun"].includes(get("weekday")) && minutes >= 555 && minutes < 960;
}
