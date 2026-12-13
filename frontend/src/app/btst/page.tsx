"use client";

import { useState } from "react";

import Link from "next/link";

import { useQuery, useQueryClient } from "@tanstack/react-query";

import { Button } from "@/components/ui/button";
import {
  fetchBtstHistory,
  isFullCandidate,
  triggerBtstScan,
  type BtstCandidate,
  type BtstCandidateSnapshot,
  type BtstEvidence,
  type BtstOutcome,
  type BtstScanDay,
  type Comparison,
  type EventRisk,
  type GapScenario,
  type GapStudySummary,
  type PremarketOutcome,
  type RankChange,
} from "@/lib/btst";
import { formatRupees } from "@/lib/format";

function Money({ paisa }: { paisa: number | null }) {
  if (paisa === null) return <span className="text-muted-foreground">—</span>;
  return <span>{formatRupees(paisa)}</span>;
}

function Gap({ pct }: { pct: number | null }) {
  if (pct === null) return <span className="text-muted-foreground">—</span>;
  const tone = pct > 0 ? "text-gain" : pct < 0 ? "text-loss" : "text-muted-foreground";
  const arrow = pct > 0 ? "▲" : pct < 0 ? "▼" : "–";
  return (
    <span className={tone}>
      {arrow} {Math.abs(pct).toFixed(2)}%
    </span>
  );
}

const OUTCOME_LABEL: Record<BtstOutcome, string> = {
  pending: "Pending next session",
  gap_as_expected: "Gapped as expected",
  gap_against: "Gapped against",
  flat: "Flat open",
  no_next_session: "No next session found",
};

const PREMARKET_LABEL: Record<PremarketOutcome, string> = {
  gap_up: "Premarket gapping up",
  gap_down: "Premarket gapping down",
  flat: "Premarket flat",
  unavailable: "Premarket quote unavailable",
};

function RankBadge({
  rank,
  rankScore,
  change,
}: {
  rank: number | null;
  rankScore: number | null;
  change: RankChange | null;
}) {
  if (rank === null) return null;
  const title =
    change?.status === "new" || change?.status === "reappeared" || change?.status === "moved"
      ? change.note
      : undefined;
  return (
    <span className="flex items-center gap-1 text-xs text-muted-foreground" title={title}>
      <span className="rounded-full bg-muted px-1.5 py-0.5 font-medium text-foreground">
        #{rank}
      </span>
      {rankScore !== null && <span>margin {rankScore.toFixed(1)}%</span>}
      {change?.status === "moved" && (
        <span className={change.newRank < change.previousRank ? "text-gain" : "text-loss"}>
          {change.newRank < change.previousRank ? "▲" : "▼"} was #{change.previousRank}
        </span>
      )}
      {change?.status === "new" && <span className="text-warn">new</span>}
      {change?.status === "reappeared" && <span className="text-warn">reappeared</span>}
    </span>
  );
}

function ComparisonPanel({ comparison }: { comparison: Comparison }) {
  const { cash, options } = comparison;
  return (
    <div className="mt-2 grid gap-2 sm:grid-cols-2">
      <div className="rounded-md border p-2 text-xs">
        <div className="font-medium text-foreground">
          Cash {cash.actionable ? "(actionable)" : "(context only)"}
        </div>
        <p className="mt-1 text-muted-foreground">{cash.note}</p>
        <p className="text-muted-foreground">{cash.maxLossNote}</p>
      </div>
      <div className="rounded-md border p-2 text-xs">
        <div className="font-medium text-foreground">Options</div>
        {!options.available ? (
          <p className="mt-1 text-muted-foreground">{options.reason}</p>
        ) : (
          <div className="mt-1 space-y-1 text-muted-foreground">
            <div>
              IV {options.ivPct?.toFixed(1) ?? "—"}% · OI{" "}
              {options.liquidity.oi?.toLocaleString("en-IN") ?? "—"} ({options.liquidity.assessment}
              ) · spread {options.liquidity.spreadBps?.toFixed(0) ?? "—"} bps
            </div>
            {options.timeDecay && (
              <div>
                Theta {formatRupees(Math.round(options.timeDecay.thetaPaisaPerDay))}/day ·{" "}
                {options.timeDecay.daysToExpiry.toFixed(1)}d to expiry
                {options.timeDecay.estimatedDecayToNextSessionPaisa !== null && (
                  <>
                    {" "}
                    · est. overnight decay{" "}
                    {formatRupees(options.timeDecay.estimatedDecayToNextSessionPaisa)}
                  </>
                )}
              </div>
            )}
            {options.weekendRisk && <p className="text-warn">{options.weekendRiskNote}</p>}
            <p>{options.maxLossNote}</p>
          </div>
        )}
      </div>
    </div>
  );
}

const SCENARIO_LABEL: Record<GapScenario["scenario"], string> = {
  gap_up: "Gap up",
  flat: "Flat",
  gap_down: "Gap down",
};

function ScenarioTable({ scenarios }: { scenarios: GapScenario[] }) {
  return (
    <div className="mt-2 overflow-x-auto">
      <table className="w-full text-xs">
        <thead>
          <tr className="text-left text-muted-foreground">
            <th className="pr-3">Scenario</th>
            <th className="pr-3">Projected open</th>
            <th className="pr-3">Cash P/L per share</th>
            <th>Option value</th>
          </tr>
        </thead>
        <tbody>
          {scenarios.map((s) => (
            <tr key={s.scenario} className="border-t">
              <td className="pr-3 py-1">
                {SCENARIO_LABEL[s.scenario]} (<Gap pct={s.gapPct} />)
              </td>
              <td className="pr-3">
                <Money paisa={s.projectedOpenPaisa} />
              </td>
              <td className="pr-3">
                <Money paisa={s.cashPnlPerSharePaisa} />
              </td>
              <td>
                <Money paisa={s.optionValuePaisa} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function EventRiskPanel({ eventRisk }: { eventRisk: EventRisk }) {
  if (!eventRisk.flagged) {
    return (
      <p className="mt-2 text-xs text-muted-foreground">
        No announcements, board meetings or economic events flagged over the hold.
      </p>
    );
  }
  return (
    <div className="mt-2 space-y-1 rounded-md border border-warn/40 bg-warn/5 p-2 text-xs">
      {eventRisk.recentAnnouncements.map((a, i) => (
        <div key={`a${i}`} className="text-warn">
          Announcement ({a.announcedOn}): {a.body}
        </div>
      ))}
      {eventRisk.upcomingBoardMeetings.map((m, i) => (
        <div key={`m${i}`} className="text-warn">
          Board meeting {m.meetingDate}
          {m.isResults ? " (results)" : ""}: {m.purpose}
        </div>
      ))}
      {eventRisk.economicEvents.map((e, i) => (
        <div key={`e${i}`} className="text-warn">
          {e.date} {e.time ?? ""} {e.country} — {e.title}
        </div>
      ))}
    </div>
  );
}

function EvidenceList({ rows }: { rows: BtstEvidence[] }) {
  return (
    <ul className="space-y-1 text-xs">
      {rows.map((row, i) => (
        <li key={i} className="flex items-center gap-2">
          <span
            className={
              row.result === "pass"
                ? "text-gain"
                : row.result === "fail"
                  ? "text-loss"
                  : "text-warn"
            }
          >
            {row.result === "pass" ? "▲" : row.result === "fail" ? "▼" : "–"}
          </span>
          <span className="text-muted-foreground">{row.label}</span>
        </li>
      ))}
    </ul>
  );
}

function GapStudyCard({ title, study }: { title: string; study: GapStudySummary }) {
  if (study.sampleSize === 0) {
    return (
      <div className="rounded-md border p-2 text-xs text-muted-foreground">
        {title}: no qualifying historical sessions.
      </div>
    );
  }
  return (
    <div className="rounded-md border p-2 text-xs">
      <div className="font-medium text-foreground">
        {title} (n={study.sampleSize})
      </div>
      <div className="mt-1 grid grid-cols-2 gap-1 text-muted-foreground">
        <span>Gapped up: {study.gapUpPct?.toFixed(1) ?? "—"}%</span>
        <span>Gapped down: {study.gapDownPct?.toFixed(1) ?? "—"}%</span>
        <span>
          Avg gap: <Gap pct={study.averageGapPct} />
        </span>
      </div>
    </div>
  );
}

function CandidateCard({ candidate }: { candidate: BtstCandidate }) {
  const contract = candidate.optionContract;
  return (
    <div
      className={`rounded-lg border bg-card p-3 shadow-xs ${candidate.stillActive ? "" : "opacity-60"}`}
    >
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2 font-medium">
          {candidate.symbol}{" "}
          <span className={candidate.direction === "bullish" ? "text-gain" : "text-loss"}>
            {candidate.direction === "bullish" ? "▲ bullish" : "▼ bearish"}
          </span>
          <RankBadge
            rank={candidate.rank}
            rankScore={candidate.rankScore}
            change={candidate.rankChange}
          />
        </div>
        <Money paisa={candidate.closePaisa} />
      </div>
      {!candidate.stillActive && (
        <p className="mt-1 text-xs text-warn">
          No longer matching as of {candidate.invalidatedAt ?? "a later scan"} — kept for research,
          not acted on.
        </p>
      )}

      <div className="mt-2 grid gap-2 sm:grid-cols-2">
        <div>
          <div className="mb-1 text-xs font-medium text-muted-foreground">Cash evidence</div>
          <EvidenceList rows={candidate.evidence} />
        </div>
        <div>
          <div className="mb-1 text-xs font-medium text-muted-foreground">Options side</div>
          {contract ? (
            <div className="text-xs">
              {contract.type} {formatRupees(contract.strikePaisa)} exp {contract.expiry}
              <div className="text-muted-foreground">
                Bid <Money paisa={contract.bidPaisa} /> · Ask <Money paisa={contract.askPaisa} />
                {contract.oi !== null && <> · OI {contract.oi.toLocaleString("en-IN")}</>}
              </div>
            </div>
          ) : (
            <p className="text-xs text-muted-foreground">No eligible contract — cash only.</p>
          )}
        </div>
      </div>

      {candidate.comparison && (
        <>
          <div className="mt-3 text-xs font-medium text-muted-foreground">
            Cash vs options comparison
          </div>
          <ComparisonPanel comparison={candidate.comparison} />
        </>
      )}

      {candidate.scenarios && (
        <>
          <div className="mt-3 text-xs font-medium text-muted-foreground">
            Gap-up / flat / gap-down scenarios
          </div>
          <ScenarioTable scenarios={candidate.scenarios} />
        </>
      )}

      <div className="mt-2 grid gap-2 sm:grid-cols-2">
        <GapStudyCard title="Overnight gaps, overall" study={candidate.historical.overall} />
        <GapStudyCard title="Overnight gaps, Fridays" study={candidate.historical.friday_only} />
      </div>

      {candidate.eventRisk && (
        <>
          <div className="mt-3 text-xs font-medium text-muted-foreground">
            Announcement &amp; economic event risk
          </div>
          <EventRiskPanel eventRisk={candidate.eventRisk} />
        </>
      )}

      <div className="mt-2 flex flex-wrap items-center justify-between gap-1 border-t pt-2 text-xs">
        <span className="text-muted-foreground">
          Next session {candidate.nextSession ?? "—"} · {OUTCOME_LABEL[candidate.outcome]}
        </span>
        <Link
          href={`/positions?tab=paper&symbol=${encodeURIComponent(candidate.symbol)}`}
          className="text-primary underline-offset-2 hover:underline"
        >
          Open {candidate.symbol} in Paper trading
        </Link>
        {candidate.outcome !== "pending" && candidate.outcome !== "no_next_session" && (
          <span>
            Open <Money paisa={candidate.nextOpenPaisa} /> (<Gap pct={candidate.gapPct} />)
          </span>
        )}
        {candidate.premarketOutcome && (
          <span className="text-muted-foreground">
            {PREMARKET_LABEL[candidate.premarketOutcome]}
            {candidate.premarketPricePaisa !== null && (
              <>
                {" "}
                (<Money paisa={candidate.premarketPricePaisa} />)
              </>
            )}
          </span>
        )}
      </div>
    </div>
  );
}

function SnapshotCard({ candidate }: { candidate: BtstCandidateSnapshot }) {
  return (
    <div className="rounded-lg border bg-card p-3 text-xs text-muted-foreground shadow-xs">
      <div className="flex items-center justify-between">
        <span className="font-medium text-foreground">
          {candidate.symbol}{" "}
          <span className={candidate.direction === "bullish" ? "text-gain" : "text-loss"}>
            {candidate.direction === "bullish" ? "▲ bullish" : "▼ bearish"}
          </span>
        </span>
        <span>
          #{candidate.rank} · margin {candidate.rankScore.toFixed(1)}%
        </span>
      </div>
      <p className="mt-1">Superseded by a later scan the same day — full detail unavailable.</p>
    </div>
  );
}

function ScanDayCard({ day }: { day: BtstScanDay }) {
  return (
    <section className="rounded-xl border bg-card p-4 shadow-xs">
      <div className="flex items-center justify-between">
        <h2 className="text-lg font-semibold">{day.tradeDay}</h2>
        <span className="text-sm text-muted-foreground">
          {day.symbolsEvaluated} evaluated · {day.candidatesFound} candidate(s)
        </span>
      </div>
      {day.candidates.length === 0 ? (
        <p className="mt-2 text-sm text-muted-foreground">
          {day.note ?? "No symbol met the BTST criteria this session."}
        </p>
      ) : (
        <div className="mt-3 space-y-3">
          {day.candidates.map((c) =>
            isFullCandidate(c) ? (
              <CandidateCard key={`${c.symbol}-${c.direction}`} candidate={c} />
            ) : (
              <SnapshotCard key={`${c.symbol}-${c.direction}`} candidate={c} />
            ),
          )}
        </div>
      )}
    </section>
  );
}

export default function BtstPage() {
  const queryClient = useQueryClient();
  const [token, setToken] = useState("");
  const [pending, setPending] = useState(false);
  const [result, setResult] = useState<{ text: string; error: boolean } | null>(null);

  const history = useQuery({
    queryKey: ["btst-history"],
    queryFn: () => fetchBtstHistory(30),
  });

  async function runScan() {
    setPending(true);
    setResult(null);
    try {
      await triggerBtstScan(token);
      setResult({ text: "BTST scan triggered.", error: false });
      setToken("");
      await queryClient.invalidateQueries({ queryKey: ["btst-history"] });
    } catch (error) {
      setResult({ text: error instanceof Error ? error.message : "Scan failed.", error: true });
    } finally {
      setPending(false);
    }
  }

  return (
    <div className="flex w-full flex-col gap-6 p-4 sm:p-6">
      <div>
        <h1 className="text-2xl font-semibold">BTST — buy today, sell tomorrow</h1>
        <p className="text-muted-foreground">
          Late-session directional candidates from already-closed intraday bars, with historical
          overnight-gap context and next-day reassessment once the session is verified. Research and
          education only — FinTrack never places or gates an order on a BTST signal.
        </p>
      </div>

      {!history.isPending && history.data && !history.data.enabled && (
        <p role="status" className="rounded-md border border-warn/40 bg-warn/10 p-3 text-sm">
          Scheduled BTST scanning is disabled (BTST_SCAN_ENABLED=false). You can still trigger a
          scan on demand below.
        </p>
      )}

      <div className="flex flex-wrap items-end gap-2 rounded-xl border bg-card p-4 shadow-xs">
        <label className="grid gap-1 text-sm">
          Admin API token
          <input
            type="password"
            autoComplete="off"
            className="rounded-md border border-border bg-background px-2 py-1.5"
            value={token}
            onChange={(e) => setToken(e.target.value)}
            disabled={pending}
          />
        </label>
        <Button size="sm" disabled={pending || !token.trim()} onClick={() => void runScan()}>
          Run BTST scan now
        </Button>
        {result && (
          <span className={result.error ? "text-sm text-loss" : "text-sm text-gain"}>
            {result.text}
          </span>
        )}
      </div>

      {history.isError && (
        <p role="alert" className="text-sm text-loss">
          {history.error instanceof Error ? history.error.message : "Failed to load BTST history."}
        </p>
      )}

      {history.isPending ? (
        <p className="text-sm text-muted-foreground">Loading…</p>
      ) : history.data && history.data.history.length === 0 ? (
        <p className="text-sm text-muted-foreground">No BTST scans recorded yet.</p>
      ) : (
        <div className="space-y-4">
          {history.data?.history.map((day) => (
            <ScanDayCard key={day.tradeDay} day={day} />
          ))}
        </div>
      )}
    </div>
  );
}
