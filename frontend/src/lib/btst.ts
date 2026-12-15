/**
 * BTST (buy-today-sell-tomorrow): /api/scoring/btst and /api/scoring/btst/scan.
 * Research/education only — FinTrack never places or gates an order on a BTST signal.
 * Parsed strictly: an unexpected shape is an error, never a guessed value.
 */
export class BtstError extends Error {}

type Rec = Record<string, unknown>;

function isRecord(v: unknown): v is Rec {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}

function fail(what: string): never {
  throw new BtstError(`btst contract: ${what}`);
}

function rec(v: unknown, what: string): Rec {
  return isRecord(v) ? v : fail(what);
}

function arr(v: unknown, what: string): unknown[] {
  return Array.isArray(v) ? v : fail(what);
}

function int(v: unknown, what: string): number {
  return typeof v === "number" && Number.isFinite(v) && Number.isInteger(v) ? v : fail(what);
}

function optInt(v: unknown, what: string): number | null {
  return v === null || v === undefined ? null : int(v, what);
}

function num(v: unknown, what: string): number {
  return typeof v === "number" && Number.isFinite(v) ? v : fail(what);
}

function optNum(v: unknown, what: string): number | null {
  return v === null || v === undefined
    ? null
    : typeof v === "number" && Number.isFinite(v)
      ? v
      : fail(what);
}

function str(v: unknown, what: string): string {
  return typeof v === "string" ? v : fail(what);
}

function optStr(v: unknown, what: string): string | null {
  return v === null || v === undefined ? null : str(v, what);
}

function bool(v: unknown, what: string): boolean {
  return typeof v === "boolean" ? v : fail(what);
}

function choice<T extends string>(v: unknown, choices: readonly T[], what: string): T {
  const found = choices.find((c) => c === v);
  return found !== undefined ? found : fail(what);
}

export type Direction = "bullish" | "bearish";

export type BtstEvidence = {
  label: string;
  field: string;
  comparison: string;
  observed: number | null;
  threshold: number | null;
  thresholdField: string | null;
  result: "pass" | "fail" | "unavailable";
  previous: boolean;
};

function evidence(v: unknown): BtstEvidence {
  const r = rec(v, "evidence");
  return {
    label: str(r.label, "evidence.label"),
    field: str(r.field, "evidence.field"),
    comparison: str(r.comparison, "evidence.comparison"),
    observed: optNum(r.observed, "evidence.observed"),
    threshold: optNum(r.threshold, "evidence.threshold"),
    thresholdField: optStr(r.threshold_field, "evidence.threshold_field"),
    result: choice(r.result, ["pass", "fail", "unavailable"] as const, "evidence.result"),
    previous: r.previous === true,
  };
}

export type BtstOptionContract = {
  type: "CE" | "PE";
  expiry: string;
  strikePaisa: number;
  bidPaisa: number;
  askPaisa: number;
  ivPct: number | null;
  oi: number | null;
  snapshotAt: string | null;
};

function optionContract(v: unknown): BtstOptionContract {
  const r = rec(v, "option_contract");
  return {
    type: choice(r.type, ["CE", "PE"] as const, "option_contract.type"),
    expiry: str(r.expiry, "option_contract.expiry"),
    strikePaisa: int(r.strike_paisa, "option_contract.strike_paisa"),
    bidPaisa: int(r.bid_paisa, "option_contract.bid_paisa"),
    askPaisa: int(r.ask_paisa, "option_contract.ask_paisa"),
    ivPct: optNum(r.iv_pct, "option_contract.iv_pct"),
    oi: optInt(r.oi, "option_contract.oi"),
    snapshotAt: optStr(r.snapshot_at, "option_contract.snapshot_at"),
  };
}

export type GapStudySummary = {
  sampleSize: number;
  minimumCloseLocationPct: number;
  gapUpPct: number | null;
  gapDownPct: number | null;
  averageGapPct: number | null;
  averageGapUpPct: number | null;
  averageGapDownPct: number | null;
  limitations: string[];
};

function gapStudy(v: unknown): GapStudySummary {
  const r = rec(v, "gap_study");
  const definition = rec(r.definition, "gap_study.definition");
  return {
    sampleSize: int(r.sample_size, "gap_study.sample_size"),
    minimumCloseLocationPct: num(
      definition.minimum_close_location_pct,
      "gap_study.definition.minimum_close_location_pct",
    ),
    gapUpPct: optNum(r.gap_up_pct, "gap_study.gap_up_pct"),
    gapDownPct: optNum(r.gap_down_pct, "gap_study.gap_down_pct"),
    averageGapPct: optNum(r.average_gap_pct, "gap_study.average_gap_pct"),
    averageGapUpPct: optNum(r.average_gap_up_pct, "gap_study.average_gap_up_pct"),
    averageGapDownPct: optNum(r.average_gap_down_pct, "gap_study.average_gap_down_pct"),
    limitations: arr(r.limitations, "gap_study.limitations").map((x) => str(x, "limitation")),
  };
}

export type BtstOutcome =
  "pending" | "gap_as_expected" | "gap_against" | "flat" | "no_next_session";

export type PremarketOutcome = "gap_up" | "gap_down" | "flat" | "unavailable";

export type RankChange =
  | { status: "new"; note: string }
  | { status: "reappeared"; note: string }
  | { status: "unchanged"; previousRank: number; newRank: number }
  | {
      status: "moved";
      previousRank: number;
      newRank: number;
      previousScore: number;
      newScore: number;
      note: string;
    };

function rankChange(v: unknown): RankChange {
  const r = rec(v, "rank_change");
  const status = choice(
    r.status,
    ["new", "reappeared", "unchanged", "moved"] as const,
    "rank_change.status",
  );
  switch (status) {
    case "new":
    case "reappeared":
      return { status, note: str(r.note, "rank_change.note") };
    case "unchanged":
      return {
        status,
        previousRank: int(r.previous_rank, "rank_change.previous_rank"),
        newRank: int(r.new_rank, "rank_change.new_rank"),
      };
    case "moved":
      return {
        status,
        previousRank: int(r.previous_rank, "rank_change.previous_rank"),
        newRank: int(r.new_rank, "rank_change.new_rank"),
        previousScore: num(r.previous_score, "rank_change.previous_score"),
        newScore: num(r.new_score, "rank_change.new_score"),
        note: str(r.note, "rank_change.note"),
      };
  }
}

export type TimeDecay = {
  thetaPaisaPerDay: number;
  daysToExpiry: number;
  estimatedDecayToNextSessionPaisa: number | null;
  note: string;
};

function timeDecay(v: unknown): TimeDecay {
  const r = rec(v, "time_decay");
  return {
    thetaPaisaPerDay: num(r.theta_paisa_per_day, "time_decay.theta_paisa_per_day"),
    daysToExpiry: num(r.days_to_expiry, "time_decay.days_to_expiry"),
    estimatedDecayToNextSessionPaisa: optInt(
      r.estimated_decay_to_next_session_paisa,
      "time_decay.estimated_decay_to_next_session_paisa",
    ),
    note: str(r.note, "time_decay.note"),
  };
}

export type Comparison = {
  cash: { actionable: boolean; note: string; maxLossNote: string };
  options:
    | { available: false; reason: string }
    | {
        available: true;
        maxLossNote: string;
        liquidity: {
          oi: number | null;
          spreadBps: number | null;
          assessment: "adequate" | "unknown";
        };
        ivPct: number | null;
        timeDecay: TimeDecay | null;
        weekendRisk: boolean;
        weekendRiskNote: string | null;
      };
};

function comparison(v: unknown): Comparison {
  const r = rec(v, "comparison");
  const cash = rec(r.cash, "comparison.cash");
  const options = rec(r.options, "comparison.options");
  const available = bool(options.available, "comparison.options.available");
  if (!available) {
    return {
      cash: {
        actionable: bool(cash.actionable, "comparison.cash.actionable"),
        note: str(cash.note, "comparison.cash.note"),
        maxLossNote: str(cash.max_loss_note, "comparison.cash.max_loss_note"),
      },
      options: { available: false, reason: str(options.reason, "comparison.options.reason") },
    };
  }
  const liquidity = rec(options.liquidity, "comparison.options.liquidity");
  return {
    cash: {
      actionable: bool(cash.actionable, "comparison.cash.actionable"),
      note: str(cash.note, "comparison.cash.note"),
      maxLossNote: str(cash.max_loss_note, "comparison.cash.max_loss_note"),
    },
    options: {
      available: true,
      maxLossNote: str(options.max_loss_note, "comparison.options.max_loss_note"),
      liquidity: {
        oi: optInt(liquidity.oi, "comparison.options.liquidity.oi"),
        spreadBps: optNum(liquidity.spread_bps, "comparison.options.liquidity.spread_bps"),
        assessment: choice(
          liquidity.assessment,
          ["adequate", "unknown"] as const,
          "comparison.options.liquidity.assessment",
        ),
      },
      ivPct: optNum(options.iv_pct, "comparison.options.iv_pct"),
      timeDecay: options.time_decay == null ? null : timeDecay(options.time_decay),
      weekendRisk: bool(options.weekend_risk, "comparison.options.weekend_risk"),
      weekendRiskNote: optStr(options.weekend_risk_note, "comparison.options.weekend_risk_note"),
    },
  };
}

export type GapScenario = {
  scenario: "gap_up" | "flat" | "gap_down";
  gapPct: number;
  projectedOpenPaisa: number;
  cashPnlPerSharePaisa: number;
  optionValuePaisa: number | null;
};

function gapScenario(v: unknown): GapScenario {
  const r = rec(v, "scenario");
  return {
    scenario: choice(r.scenario, ["gap_up", "flat", "gap_down"] as const, "scenario.scenario"),
    gapPct: num(r.gap_pct, "scenario.gap_pct"),
    projectedOpenPaisa: int(r.projected_open_paisa, "scenario.projected_open_paisa"),
    cashPnlPerSharePaisa: int(r.cash_pnl_per_share_paisa, "scenario.cash_pnl_per_share_paisa"),
    optionValuePaisa: optInt(r.option_value_paisa, "scenario.option_value_paisa"),
  };
}

export type EventRisk = {
  recentAnnouncements: { announcedOn: string; category: string; body: string }[];
  upcomingBoardMeetings: { meetingDate: string; purpose: string; isResults: boolean }[];
  economicEvents: {
    date: string;
    time: string | null;
    timezone: string;
    country: string;
    kind: string;
    title: string;
    sourceUrl: string | null;
  }[];
  flagged: boolean;
};

function eventRisk(v: unknown): EventRisk {
  const r = rec(v, "event_risk");
  return {
    recentAnnouncements: arr(r.recent_announcements, "event_risk.recent_announcements").map((x) => {
      const a = rec(x, "event_risk.recent_announcements[]");
      return {
        announcedOn: str(a.announced_on, "announced_on"),
        category: str(a.category, "category"),
        body: str(a.body, "body"),
      };
    }),
    upcomingBoardMeetings: arr(r.upcoming_board_meetings, "event_risk.upcoming_board_meetings").map(
      (x) => {
        const m = rec(x, "event_risk.upcoming_board_meetings[]");
        return {
          meetingDate: str(m.meeting_date, "meeting_date"),
          purpose: str(m.purpose, "purpose"),
          isResults: bool(m.is_results, "is_results"),
        };
      },
    ),
    economicEvents: arr(r.economic_events, "event_risk.economic_events").map((x) => {
      const e = rec(x, "event_risk.economic_events[]");
      return {
        date: str(e.date, "date"),
        time: optStr(e.time, "time"),
        timezone: str(e.timezone, "timezone"),
        country: str(e.country, "country"),
        kind: str(e.kind, "kind"),
        title: str(e.title, "title"),
        sourceUrl: optStr(e.source_url, "source_url"),
      };
    }),
    flagged: bool(r.flagged, "event_risk.flagged"),
  };
}

export type BtstCandidate = {
  symbol: string;
  direction: Direction;
  closePaisa: number;
  evidence: BtstEvidence[];
  invalidation: string | null;
  optionContract: BtstOptionContract | null;
  historical: { overall: GapStudySummary; friday_only: GapStudySummary };
  rank: number | null;
  rankScore: number | null;
  rankChange: RankChange | null;
  comparison: Comparison | null;
  scenarios: GapScenario[] | null;
  eventRisk: EventRisk | null;
  stillActive: boolean;
  invalidatedAt: string | null;
  nextSession: string | null;
  outcome: BtstOutcome;
  nextOpenPaisa: number | null;
  gapPct: number | null;
  reassessedAt: string | null;
  premarketOutcome: PremarketOutcome | null;
  premarketPricePaisa: number | null;
  premarketCheckedAt: string | null;
};

function candidate(v: unknown): BtstCandidate {
  const r = rec(v, "candidate");
  const historical = rec(r.historical, "candidate.historical");
  return {
    symbol: str(r.symbol, "candidate.symbol"),
    direction: choice(r.direction, ["bullish", "bearish"] as const, "candidate.direction"),
    closePaisa: int(r.close_paisa, "candidate.close_paisa"),
    evidence: arr(r.evidence, "candidate.evidence").map(evidence),
    invalidation: optStr(r.invalidation, "candidate.invalidation"),
    optionContract: r.option_contract == null ? null : optionContract(r.option_contract),
    historical: {
      overall: gapStudy(historical.overall),
      friday_only: gapStudy(historical.friday_only),
    },
    rank: optInt(r.rank, "candidate.rank"),
    rankScore: optNum(r.rank_score, "candidate.rank_score"),
    rankChange: r.rank_change == null ? null : rankChange(r.rank_change),
    comparison: r.comparison == null ? null : comparison(r.comparison),
    scenarios:
      r.scenarios == null ? null : arr(r.scenarios, "candidate.scenarios").map(gapScenario),
    eventRisk: r.event_risk == null ? null : eventRisk(r.event_risk),
    stillActive: bool(r.still_active, "candidate.still_active"),
    invalidatedAt: optStr(r.invalidated_at, "candidate.invalidated_at"),
    nextSession: optStr(r.next_session, "candidate.next_session"),
    outcome: choice(
      r.outcome,
      ["pending", "gap_as_expected", "gap_against", "flat", "no_next_session"] as const,
      "candidate.outcome",
    ),
    nextOpenPaisa: optInt(r.next_open_paisa, "candidate.next_open_paisa"),
    gapPct: optNum(r.gap_pct, "candidate.gap_pct"),
    reassessedAt: optStr(r.reassessed_at, "candidate.reassessed_at"),
    premarketOutcome:
      r.premarket_outcome == null
        ? null
        : choice(
            r.premarket_outcome,
            ["gap_up", "gap_down", "flat", "unavailable"] as const,
            "candidate.premarket_outcome",
          ),
    premarketPricePaisa: optInt(r.premarket_price_paisa, "candidate.premarket_price_paisa"),
    premarketCheckedAt: optStr(r.premarket_checked_at, "candidate.premarket_checked_at"),
  };
}

export type BtstCandidateSnapshot = {
  symbol: string;
  direction: Direction;
  rank: number;
  rankScore: number;
  stillActive: boolean;
  detail: "superseded_by_a_later_scan_the_same_day";
};

function candidateSnapshot(v: unknown): BtstCandidateSnapshot {
  const r = rec(v, "candidate_snapshot");
  return {
    symbol: str(r.symbol, "candidate_snapshot.symbol"),
    direction: choice(r.direction, ["bullish", "bearish"] as const, "candidate_snapshot.direction"),
    rank: int(r.rank, "candidate_snapshot.rank"),
    rankScore: num(r.rank_score, "candidate_snapshot.rank_score"),
    stillActive: bool(r.still_active, "candidate_snapshot.still_active"),
    detail: choice(
      r.detail,
      ["superseded_by_a_later_scan_the_same_day"] as const,
      "candidate_snapshot.detail",
    ),
  };
}

function scanCandidate(v: unknown): BtstCandidate | BtstCandidateSnapshot {
  const r = rec(v, "candidate");
  return typeof r.detail === "string" ? candidateSnapshot(v) : candidate(v);
}

export type BtstScanDay = {
  tradeDay: string;
  scannedAt: string;
  symbolsEvaluated: number;
  candidatesFound: number;
  note: string | null;
  candidates: (BtstCandidate | BtstCandidateSnapshot)[];
};

export function isFullCandidate(c: BtstCandidate | BtstCandidateSnapshot): c is BtstCandidate {
  return !("detail" in c);
}

function scanDay(v: unknown): BtstScanDay {
  const r = rec(v, "scan_day");
  return {
    tradeDay: str(r.trade_day, "scan_day.trade_day"),
    scannedAt: str(r.scanned_at, "scan_day.scanned_at"),
    symbolsEvaluated: int(r.symbols_evaluated, "scan_day.symbols_evaluated"),
    candidatesFound: int(r.candidates_found, "scan_day.candidates_found"),
    note: optStr(r.note, "scan_day.note"),
    candidates: arr(r.candidates, "scan_day.candidates").map(scanCandidate),
  };
}

export type BtstHistory = {
  enabled: boolean;
  history: BtstScanDay[];
};

export function parseBtstHistory(body: unknown): BtstHistory {
  const r = rec(body, "root");
  return {
    enabled: bool(r.enabled, "enabled"),
    history: arr(r.history, "history").map(scanDay),
  };
}

export async function fetchBtstHistory(limit = 30, f: typeof fetch = fetch): Promise<BtstHistory> {
  const res = await f(`/api/scoring/btst?limit=${limit}`, { cache: "no-store" });
  if (!res.ok) throw new BtstError(`/api/scoring/btst returned HTTP ${res.status}`);
  return parseBtstHistory(await res.json());
}

export async function triggerBtstScan(token: string, f: typeof fetch = fetch): Promise<unknown> {
  if (!token.trim()) throw new BtstError("Enter the Admin API token to run a scan.");
  const res = await f("/api/scoring/btst/scan", {
    method: "POST",
    headers: { Authorization: `Bearer ${token.trim()}` },
  });
  if (res.status === 401)
    throw new BtstError("Admin API token rejected. Check the token and retry.");
  if (!res.ok) throw new BtstError(`/api/scoring/btst/scan returned HTTP ${res.status}`);
  return res.json();
}
