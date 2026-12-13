// ---------------------------------------------------------------------------
// Sector classification (NSE F&O universe, static)
// ---------------------------------------------------------------------------

export const SECTOR_MAP: Record<string, string> = {
  // Banking
  "NSE:HDFCBANK": "Banking",
  "NSE:ICICIBANK": "Banking",
  "NSE:KOTAKBANK": "Banking",
  "NSE:AXISBANK": "Banking",
  "NSE:SBIN": "Banking",
  "NSE:BANKBARODA": "Banking",
  "NSE:CANBK": "Banking",
  "NSE:PNB": "Banking",
  "NSE:INDUSINDBK": "Banking",
  "NSE:FEDERALBNK": "Banking",
  "NSE:IDFCFIRSTB": "Banking",
  "NSE:RBLBANK": "Banking",
  "NSE:BANDHANBNK": "Banking",
  "NSE:AUBANK": "Banking",
  "NSE:KARURVYSYA": "Banking",
  "NSE:DCBBANK": "Banking",
  "NSE:CUB": "Banking",
  "NSE:CSBBANK": "Banking",
  "NSE:INDIANB": "Banking",
  "NSE:UNIONBANK": "Banking",
  "NSE:MAHABANK": "Banking",
  "NSE:YESBANK": "Banking",
  // IT
  "NSE:TCS": "IT",
  "NSE:INFY": "IT",
  "NSE:WIPRO": "IT",
  "NSE:HCLTECH": "IT",
  "NSE:TECHM": "IT",
  "NSE:LTIM": "IT",
  "NSE:MPHASIS": "IT",
  "NSE:PERSISTENT": "IT",
  "NSE:COFORGE": "IT",
  "NSE:OFSS": "IT",
  "NSE:LTTS": "IT",
  "NSE:KPITTECH": "IT",
  "NSE:ZENSARTECH": "IT",
  "NSE:TATAELXSI": "IT",
  "NSE:CYIENT": "IT",
  "NSE:MASTEK": "IT",
  "NSE:NIITLTD": "IT",
  // Auto
  "NSE:MARUTI": "Auto",
  "NSE:TATAMOTORS": "Auto",
  "NSE:M&M": "Auto",
  "NSE:BAJAJ-AUTO": "Auto",
  "NSE:EICHERMOT": "Auto",
  "NSE:HEROMOTOCO": "Auto",
  "NSE:ASHOKLEY": "Auto",
  "NSE:TVSMOTOR": "Auto",
  "NSE:MOTHERSON": "Auto",
  "NSE:BHARATFORG": "Auto",
  "NSE:APOLLOTYRE": "Auto",
  "NSE:MRF": "Auto",
  "NSE:EXIDEIND": "Auto",
  "NSE:CEATLTD": "Auto",
  "NSE:ENDURANCE": "Auto",
  "NSE:BALKRISIND": "Auto",
  "NSE:BOSCHLTD": "Auto",
  "NSE:SUNDRMFAST": "Auto",
  "NSE:MAHINDCIE": "Auto",
  "NSE:TIINDIA": "Auto",
  // Pharma & Healthcare
  "NSE:SUNPHARMA": "Pharma",
  "NSE:DRREDDY": "Pharma",
  "NSE:CIPLA": "Pharma",
  "NSE:DIVISLAB": "Pharma",
  "NSE:BIOCON": "Pharma",
  "NSE:AUROPHARMA": "Pharma",
  "NSE:ALKEM": "Pharma",
  "NSE:TORNTPHARM": "Pharma",
  "NSE:LUPIN": "Pharma",
  "NSE:ABBOTINDIA": "Pharma",
  "NSE:GLENMARK": "Pharma",
  "NSE:IPCALAB": "Pharma",
  "NSE:LALPATHLAB": "Pharma",
  "NSE:METROPOLIS": "Pharma",
  "NSE:MAXHEALTH": "Pharma",
  "NSE:APOLLOHOSP": "Pharma",
  "NSE:NARAYANA": "Pharma",
  "NSE:FORTIS": "Pharma",
  "NSE:LAURUSLABS": "Pharma",
  "NSE:GRANULES": "Pharma",
  "NSE:SANOFI": "Pharma",
  "NSE:PFIZER": "Pharma",
  "NSE:JBCHEPHARM": "Pharma",
  "NSE:AJANTPHARM": "Pharma",
  "NSE:ERIS": "Pharma",
  // FMCG
  "NSE:HINDUNILVR": "FMCG",
  "NSE:ITC": "FMCG",
  "NSE:NESTLEIND": "FMCG",
  "NSE:DABUR": "FMCG",
  "NSE:MARICO": "FMCG",
  "NSE:GODREJCP": "FMCG",
  "NSE:BRITANNIA": "FMCG",
  "NSE:TATACONSUM": "FMCG",
  "NSE:EMAMILTD": "FMCG",
  "NSE:VBL": "FMCG",
  "NSE:RADICO": "FMCG",
  "NSE:UNITDSPR": "FMCG",
  "NSE:MCDOWELL-N": "FMCG",
  "NSE:COLPAL": "FMCG",
  "NSE:PGHH": "FMCG",
  "NSE:ZYDUSWELL": "FMCG",
  "NSE:JYOTHYLAB": "FMCG",
  "NSE:CCL": "FMCG",
  "NSE:TASTY BITE": "FMCG",
  // Oil & Gas
  "NSE:RELIANCE": "Oil & Gas",
  "NSE:ONGC": "Oil & Gas",
  "NSE:BPCL": "Oil & Gas",
  "NSE:IOC": "Oil & Gas",
  "NSE:HINDPETRO": "Oil & Gas",
  "NSE:GAIL": "Oil & Gas",
  "NSE:PETRONET": "Oil & Gas",
  "NSE:MGL": "Oil & Gas",
  "NSE:IGL": "Oil & Gas",
  "NSE:OIL": "Oil & Gas",
  "NSE:MRPL": "Oil & Gas",
  "NSE:CASTROLIND": "Oil & Gas",
  "NSE:GULFOILLUB": "Oil & Gas",
  // Power
  "NSE:NTPC": "Power",
  "NSE:POWERGRID": "Power",
  "NSE:TATAPOWER": "Power",
  "NSE:ADANIPOWER": "Power",
  "NSE:ADANIGREEN": "Power",
  "NSE:CESC": "Power",
  "NSE:NHPC": "Power",
  "NSE:SJVN": "Power",
  "NSE:TORNTPOWER": "Power",
  "NSE:RPOWER": "Power",
  "NSE:JSWENERGY": "Power",
  "NSE:INDIGRID": "Power",
  // Metal
  "NSE:TATASTEEL": "Metal",
  "NSE:HINDALCO": "Metal",
  "NSE:JSPL": "Metal",
  "NSE:SAIL": "Metal",
  "NSE:VEDL": "Metal",
  "NSE:NATIONALUM": "Metal",
  "NSE:HINDCOPPER": "Metal",
  "NSE:WELCORP": "Metal",
  "NSE:APLAPOLLO": "Metal",
  "NSE:JSWSTEEL": "Metal",
  "NSE:NMDC": "Metal",
  "NSE:MOIL": "Metal",
  "NSE:RATNAMANI": "Metal",
  "NSE:ASTERDM": "Metal",
  // Cement
  "NSE:ULTRACEMCO": "Cement",
  "NSE:SHREECEM": "Cement",
  "NSE:AMBUJACEM": "Cement",
  "NSE:ACC": "Cement",
  "NSE:DALMIACEME": "Cement",
  "NSE:RAMCOCEM": "Cement",
  "NSE:HEIDELBC": "Cement",
  "NSE:JKCEMENT": "Cement",
  "NSE:JKLAKSHMI": "Cement",
  "NSE:BIRLACORPN": "Cement",
  "NSE:INDIACEM": "Cement",
  // Capital Goods
  "NSE:LT": "Capital Goods",
  "NSE:ABB": "Capital Goods",
  "NSE:SIEMENS": "Capital Goods",
  "NSE:BHEL": "Capital Goods",
  "NSE:BEL": "Capital Goods",
  "NSE:CUMMINSIND": "Capital Goods",
  "NSE:CGPOWER": "Capital Goods",
  "NSE:THERMAX": "Capital Goods",
  "NSE:HAL": "Capital Goods",
  "NSE:COCHINSHIP": "Capital Goods",
  "NSE:GRINDWELL": "Capital Goods",
  "NSE:SKFINDIA": "Capital Goods",
  "NSE:TIMKEN": "Capital Goods",
  "NSE:RVNL": "Capital Goods",
  "NSE:IRFC": "Capital Goods",
  "NSE:KEC": "Capital Goods",
  "NSE:KALPATPOWR": "Capital Goods",
  "NSE:AIAENGINEERING": "Capital Goods",
  "NSE:ISGEC": "Capital Goods",
  "NSE:ELECON": "Capital Goods",
  "NSE:BEML": "Capital Goods",
  // Chemicals
  "NSE:PIDILITIND": "Chemicals",
  "NSE:SRF": "Chemicals",
  "NSE:DEEPAKNTR": "Chemicals",
  "NSE:AARTIIND": "Chemicals",
  "NSE:VINATIORGA": "Chemicals",
  "NSE:NAVINFLUOR": "Chemicals",
  "NSE:TATACHEM": "Chemicals",
  "NSE:GNFC": "Chemicals",
  "NSE:ALKYLAMINE": "Chemicals",
  "NSE:LAXMICHEM": "Chemicals",
  "NSE:FINEORG": "Chemicals",
  "NSE:NOCIL": "Chemicals",
  "NSE:COROMANDEL": "Chemicals",
  "NSE:CHAMBLFERT": "Chemicals",
  "NSE:GSFC": "Chemicals",
  "NSE:UPL": "Chemicals",
  "NSE:PIIND": "Chemicals",
  "NSE:RALLIS": "Chemicals",
  "NSE:ATUL": "Chemicals",
  "NSE:CLEAN": "Chemicals",
  "NSE:GALAXYSURF": "Chemicals",
  "NSE:HIKAL": "Chemicals",
  "NSE:PCBL": "Chemicals",
  "NSE:CHEMPLASTS": "Chemicals",
  "NSE:SUMICHEM": "Chemicals",
  // Realty
  "NSE:DLF": "Realty",
  "NSE:GODREJPROP": "Realty",
  "NSE:PRESTIGE": "Realty",
  "NSE:OBEROIRLTY": "Realty",
  "NSE:PHOENIXLTD": "Realty",
  "NSE:BRIGADE": "Realty",
  "NSE:SOBHA": "Realty",
  "NSE:IBREALEST": "Realty",
  "NSE:MAHLIFE": "Realty",
  "NSE:KOLTEPATIL": "Realty",
  "NSE:SUNTECK": "Realty",
  "NSE:ANANTRAJ": "Realty",
  // Infrastructure
  "NSE:ADANIENT": "Infrastructure",
  "NSE:ADANIPORTS": "Infrastructure",
  "NSE:IRB": "Infrastructure",
  "NSE:NCC": "Infrastructure",
  "NSE:PFC": "Infrastructure",
  "NSE:RECLTD": "Infrastructure",
  "NSE:HUDCO": "Infrastructure",
  "NSE:GMRINFRA": "Infrastructure",
  "NSE:GPPL": "Infrastructure",
  // Consumer Durables
  "NSE:TITAN": "Consumer Durables",
  "NSE:VOLTAS": "Consumer Durables",
  "NSE:WHIRLPOOL": "Consumer Durables",
  "NSE:BLUESTARCO": "Consumer Durables",
  "NSE:VGUARD": "Consumer Durables",
  "NSE:CROMPTON": "Consumer Durables",
  "NSE:ORIENTELEC": "Consumer Durables",
  "NSE:AMBER": "Consumer Durables",
  "NSE:KAJARIACER": "Consumer Durables",
  "NSE:CERA": "Consumer Durables",
  "NSE:DIXON": "Consumer Durables",
  "NSE:HAVELLS": "Consumer Durables",
  "NSE:POLYCAB": "Consumer Durables",
  "NSE:KEI": "Consumer Durables",
  // Retail
  "NSE:DMART": "Retail",
  "NSE:TRENT": "Retail",
  "NSE:VMART": "Retail",
  "NSE:SHOPERSTOP": "Retail",
  "NSE:ZOMATO": "Retail",
  "NSE:NYKAA": "Retail",
  "NSE:PAYTM": "Retail",
  // Telecom
  "NSE:BHARTIARTL": "Telecom",
  "NSE:VODAINDEA": "Telecom",
  "NSE:TATACOMM": "Telecom",
  "NSE:HFCL": "Telecom",
  // Logistics
  "NSE:CONCOR": "Logistics",
  "NSE:VRL": "Logistics",
  "NSE:BLUEDART": "Logistics",
  "NSE:TCI": "Logistics",
  // Hospitality
  "NSE:INDHOTEL": "Hospitality",
  "NSE:LEMONTTREE": "Hospitality",
  "NSE:EIH": "Hospitality",
  "NSE:CHALET": "Hospitality",
  // Building Materials
  "NSE:SUPREMEIND": "Building Materials",
  "NSE:ASTRAL": "Building Materials",
  "NSE:PRINCEPIPE": "Building Materials",
  "NSE:CENTURYPLY": "Building Materials",
  "NSE:GREENPANEL": "Building Materials",
  "NSE:GREENPLY": "Building Materials",
  // Finance (NBFCs, insurance, AMCs)
  "NSE:BAJFINANCE": "Finance",
  "NSE:BAJAJFINSV": "Finance",
  "NSE:HDFCLIFE": "Finance",
  "NSE:SBILIFE": "Finance",
  "NSE:ICICIGI": "Finance",
  "NSE:HDFCAMC": "Finance",
  "NSE:ICICIPRULI": "Finance",
  "NSE:MUTHOOTFIN": "Finance",
  "NSE:MANAPPURAM": "Finance",
  "NSE:CHOLAFIN": "Finance",
  "NSE:M&MFIN": "Finance",
  "NSE:SHRIRAMFIN": "Finance",
  "NSE:LTFH": "Finance",
  "NSE:PNBHOUSING": "Finance",
  "NSE:CANFINHOME": "Finance",
  "NSE:LICHSGFIN": "Finance",
  "NSE:AAVAS": "Finance",
  "NSE:HOMEFIRST": "Finance",
  "NSE:SBICARD": "Finance",
  "NSE:CREDITACC": "Finance",
};

type Row = Record<string, unknown>;
function row(value: unknown): Row {
  if (value && typeof value === "object" && !Array.isArray(value)) return value as Row;
  throw new Error("Invalid backtest record");
}
function integer(value: unknown): number {
  if (typeof value === "number" && Number.isSafeInteger(value)) return value;
  throw new Error("Invalid backtest number");
}
function text(value: unknown): string {
  if (typeof value === "string") return value;
  throw new Error("Invalid backtest text");
}
function list(value: unknown): Row[] {
  if (!Array.isArray(value)) throw new Error("Invalid backtest table");
  return value.map(row);
}
function optionalInteger(value: unknown): number | null {
  return value == null ? null : integer(value);
}
function run(value: unknown) {
  const r = row(value);
  const status = text(r.status);
  if (!["queued", "running", "completed", "failed"].includes(status))
    throw new Error("Unknown backtest status");
  return {
    id: integer(r.id),
    strategy: text(r.strategy_id),
    revision: integer(r.strategy_revision),
    symbol: text(r.symbol),
    start: text(r.start_day),
    end: text(r.end_day),
    status,
    capital: integer(r.capital_paisa),
    detail: r.detail == null ? null : text(r.detail),
    assumptions: row(r.assumptions),
    state: r.result_state == null ? null : row(r.result_state),
  };
}
export function parseRuns(value: unknown) {
  return list(row(value).runs).map((r) => ({
    ...run(r),
    net: optionalInteger(r.net_paisa),
    trades: optionalInteger(r.closed_trades),
  }));
}
export function parseResult(value: unknown) {
  const r = row(value);
  const m = r.metrics == null ? null : row(r.metrics);
  return {
    run: run(r.run),
    metrics:
      m == null
        ? null
        : {
            ending: integer(m.ending_equity_paisa),
            net: integer(m.net_paisa),
            trades: integer(m.closed_trades),
            wins: integer(m.wins),
            losses: integer(m.losses),
            drawdown: integer(m.max_drawdown_numerator) / integer(m.max_drawdown_denominator),
            grossProfit: integer(m.gross_profit_paisa),
            grossLoss: integer(m.gross_loss_paisa),
          },
    fills: list(r.fills).map((f) => ({
      id: integer(f.id),
      day: text(f.trade_day),
      side: text(f.side),
      quantity: integer(f.quantity),
      price: integer(f.price_paisa),
      fees: integer(f.fees_paisa),
      realized: optionalInteger(f.realized_paisa),
      reason: f.reason == null ? "—" : text(f.reason),
    })),
    equity: list(r.equity).map((e) => ({ day: text(e.trade_day), value: integer(e.equity_paisa) })),
  };
}
async function get(path: string): Promise<unknown> {
  const res = await fetch(`/api/backtest${path}`, { cache: "no-store", redirect: "error" });
  if (!res.ok) throw new Error(`Backtest results unavailable (${res.status}).`);
  return res.json();
}
export async function backtestRuns() {
  return parseRuns(await get("/runs"));
}
export function parseSummary(value: unknown) {
  return list(row(value).runs).map((r) => {
    const wins = optionalInteger(r.wins);
    const losses = optionalInteger(r.losses);
    const gp = optionalInteger(r.gross_profit_paisa);
    const gl = optionalInteger(r.gross_loss_paisa);
    const dNum = optionalInteger(r.max_drawdown_numerator);
    const dDen = optionalInteger(r.max_drawdown_denominator);
    const net = optionalInteger(r.net_paisa);
    const capital = integer(r.capital_paisa);
    const trades = optionalInteger(r.closed_trades);
    const symbol = text(r.symbol);
    return {
      id: integer(r.id),
      symbol,
      strategyId: text(r.strategy_id),
      revision: integer(r.strategy_revision),
      start: text(r.start_day),
      end: text(r.end_day),
      capital,
      net,
      netPct: net != null ? (100 * net) / capital : null,
      trades,
      wins,
      losses,
      winPct: wins != null && trades != null && trades > 0 ? (100 * wins) / trades : null,
      profitFactor: gp != null && gl != null && gl > 0 ? gp / gl : null,
      maxDrawdown: dNum != null && dDen != null && dDen > 0 ? dNum / dDen : null,
      sector: SECTOR_MAP[symbol] ?? "Other",
    };
  });
}
export type SummaryRow = ReturnType<typeof parseSummary>[number];
export async function backtestSummary() {
  return parseSummary(await get("/summary"));
}
export type MonthlyRow = { month: string; strategyId: string; netPaisa: number; trades: number };
export function parseMonthly(value: unknown): MonthlyRow[] {
  return list(row(value).rows).map((r) => ({
    month: text(r.month),
    strategyId: text(r.strategy_id),
    netPaisa: optionalInteger(r.net_paisa) ?? 0,
    trades: optionalInteger(r.trades) ?? 0,
  }));
}
export async function backtestMonthly(): Promise<MonthlyRow[]> {
  return parseMonthly(await get("/monthly"));
}
export async function backtestResult(id: number) {
  return parseResult(await get(`/runs/${id}`));
}
export function parseStrategies(value: unknown) {
  return list(row(value).strategies).map((s) => ({
    id: text(s.id),
    strategyId: text(s.strategy_id),
    revision: integer(s.revision),
    isV2: integer(s.stop_lookback_bars) > 0,
  }));
}
export async function backtestStrategies() {
  return parseStrategies(await get("/strategies"));
}
/** Last verified NIFTY trading session date as YYYY-MM-DD, or null on error. */
export async function fetchLastVerifiedSession(): Promise<string | null> {
  try {
    const res = await fetch("/api/data/candles?symbol=NSE%3ANIFTY+50&interval=D&count=1", {
      cache: "no-store",
    });
    if (!res.ok) return null;
    const d = row(await res.json());
    const bars = d.bars;
    if (!Array.isArray(bars) || bars.length === 0) return null;
    const last = bars[bars.length - 1];
    if (!isRecord(last)) return null;
    const t = last.t;
    if (typeof t !== "number") return null;
    // Convert epoch seconds in IST to YYYY-MM-DD
    const ist = new Date(t * 1000);
    const y = ist.toLocaleDateString("sv-SE", { timeZone: "Asia/Kolkata" });
    return y; // sv-SE locale gives YYYY-MM-DD
  } catch {
    return null;
  }
}
function isRecord(v: unknown): v is Record<string, unknown> {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}
export async function createRun(
  params: {
    identifier: string;
    symbol: string;
    startDay: string;
    endDay: string;
    capitalPaisa: number;
    quantity: number;
  },
  token: string,
): Promise<ReturnType<typeof parseResult>> {
  const res = await fetch("/api/backtest/runs", {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
    body: JSON.stringify({
      identifier: params.identifier,
      symbol: params.symbol,
      start_day: params.startDay,
      end_day: params.endDay,
      capital_paisa: params.capitalPaisa,
      quantity: params.quantity,
    }),
    cache: "no-store",
  });
  if (!res.ok) {
    const body = await res.text();
    let msg = `Run failed (${res.status})`;
    try {
      const j = JSON.parse(body) as Record<string, unknown>;
      if (typeof j.detail === "string") msg = j.detail;
    } catch {
      /* ignore */
    }
    throw new Error(msg);
  }
  return parseResult(await res.json());
}

// ─── event studies ──────────────────────────────────────────────────────────

function optionalFloat(value: unknown): number | null {
  if (value == null) return null;
  if (typeof value === "number" && Number.isFinite(value)) return value;
  throw new Error("Invalid backtest number");
}

export type EventStudyCatalogEntry = {
  id: string;
  question: string;
  parameters: Record<string, string>;
};

/** Every study's plain-English research question and parameters, inspectable before running. */
export async function fetchEventStudyCatalog(): Promise<EventStudyCatalogEntry[]> {
  const body = row(await get("/event-studies"));
  return list(body.studies).map((s) => ({
    id: text(s.id),
    question: text(s.question),
    parameters: row(s.parameters) as Record<string, string>,
  }));
}

export type EventStudyObservation = Record<string, string | number>;

export type EventStudyResult = {
  definition: Record<string, unknown>;
  sampleSize: number;
  mean: number | null;
  median: number | null;
  stdev: number | null;
  minimum: number | null;
  maximum: number | null;
  upCount: number | null;
  downCount: number | null;
  unchangedCount: number | null;
  skippedMissingSessionPairs: number;
  observations: EventStudyObservation[];
  limitations: string[];
};

function observation(value: unknown): EventStudyObservation {
  const r = row(value);
  const out: EventStudyObservation = {};
  for (const [key, v] of Object.entries(r)) {
    if (typeof v === "string" || typeof v === "number") out[key] = v;
    else throw new Error("Invalid event study observation");
  }
  return out;
}

function stringList(value: unknown): string[] {
  if (!Array.isArray(value)) throw new Error("Invalid event study limitations list");
  return value.map(text);
}

/** Every study (overnight-gap's own naming or the shared forward-return shape) reports a
 * sample size and distribution shape, never a single point estimate alone. */
export function parseEventStudyResult(value: unknown): EventStudyResult {
  const r = row(value);
  return {
    definition: row(r.definition),
    sampleSize: integer(r.sample_size),
    mean: optionalFloat(r.mean ?? r.average_gap_pct),
    median: optionalFloat(r.median ?? r.median_gap_pct),
    stdev: optionalFloat(r.stdev ?? r.stdev_gap_pct),
    minimum: optionalFloat(r.minimum ?? r.minimum_gap_pct),
    maximum: optionalFloat(r.maximum ?? r.maximum_gap_pct),
    upCount: optionalInteger(r.up_count ?? r.gap_up_count),
    downCount: optionalInteger(r.down_count ?? r.gap_down_count),
    unchangedCount: optionalInteger(r.unchanged_count),
    skippedMissingSessionPairs: integer(r.skipped_missing_session_pairs),
    observations: list(r.observations).map(observation),
    limitations: stringList(r.limitations),
  };
}

/** Run one catalog study against verified daily history. Params are the study's own named
 * parameters (see fetchEventStudyCatalog); horizon_sessions and the common filters are passed
 * through unchanged — the backend validates and rejects anything it does not recognise. */
export async function runEventStudy(
  studyId: string,
  symbol: string,
  startDay: string,
  endDay: string,
  params: Record<string, string | number | boolean>,
): Promise<EventStudyResult> {
  const query = new URLSearchParams({
    symbol: symbol.toUpperCase(),
    start_day: startDay,
    end_day: endDay,
  });
  for (const [key, v] of Object.entries(params)) query.set(key, String(v));
  return parseEventStudyResult(await get(`/event-studies/${studyId}?${query}`));
}
