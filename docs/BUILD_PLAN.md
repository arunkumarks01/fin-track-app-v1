# FinTrack v2 — Build Plan (full scope, sequenced)

> **Active upgrade plan:** [Accelerated three-phase upgrade](UPGRADE_PLAN.md) supersedes the
> phase sequencing below. The original plan remains as historical implementation context;
> its scope and applicable engineering safeguards remain in force.

> Created 2026-11-19. The complete scope (SCOPE.md), ordered by dependency. Everything is in
> scope; this is the order of construction, not a scope cut. Each phase has an exit gate that
> must be green before the next starts — that discipline is what prevents a fixing spree.
> Decisions locked in DECISIONS.md; design in ARCHITECTURE.md.

> Current recovery status: feature code through Phase 5 is present, but presence is not
> exit-gate evidence. Tick export integrity, live intraday inputs and complete derivative/
> approval paper execution remain unresolved. Account-aware risk and equity protective exits
> have database-backed verification. See PHASE_1_5_HANDOFF.md; older
> dated implementation notes below are historical and do not close these gates.

## The rule
Trust is bottom-up: clean data → correct indicators → correct scoring → sound risk → honest
fills → honest backtest → honest UI → forward-test → live. No phase starts until the phase
below is **proven** (gate green), not merely written. `PAPER_MODE=true` throughout; live is
Phase 11 and only after Phase 10 passes.

---

**Phase 0 — Scaffold & foundations (~1 wk).** Repo, `core/config.py` (all from `.env`, paisa
helpers), masked logging, single-process FastAPI, APScheduler `max_instances=1`, DB schema
(hypertables, Apache-build compatible; chunk sizing + in-process `drop_chunks` retention job), in-memory cache layer, test harness (frozen-clock /
mock-Kite / mock-LLM, candle factory), CI. *Gate:* boots; lint/type clean; CI green.

**Phase 1 — Data foundation (~2–3 wk) — keystone.** Ingest equity/index/futures/options
candles (daily→2015, intraday to Kite limit) + **tick storage** + **options chain** +
corporate actions (Kite primary) + fundamentals + FII/DII + bulk deals + economic calendar +
global/VIX + news. Dedup-by-trading-date, **1m as the single intraday source with higher timeframes derived on read by a session-anchored `time_bucket` function** (DEC-1B; supersedes the earlier "scheduled rollup job" fallback for continuous aggregates; same single-source derivation), raw + adjust-on-read,
validation + quarantine, resumable rate-limited extractor, Parquet cold store (the primary space saver; ticks exported before the retention job drops them). *Gate:*
coverage report green (≥95% symbols ≥250 clean daily bars, indices→2015, 0 dupes). **No
scoring before this passes.**

**Phase 1 — remaining work, in order (status 2026-11-21).** Slices 1a, 1b, 1c are built; the data gate
was opened 2026-11-20 (DEC-GATE1). Details live where linked; this list is only the order.
1. **1e — reference data** (DEC-1E-SOURCES, `PROPOSAL_1E_SOURCES.md` "Order of work"). Delivery,
   participant positions, deals, RSS, announcements, board meetings, market cap, calendar import
   and FRED ingestion are implemented. Retry previously errored participant files, load the PR history,
   and verify live coverage. GIFT Nifty and India VIX daily and minute history are wired into the
   extractors.
   MCX commodities are paused at the user's request. CDS history is reachable and requires a
   decision on exact sub-paisa prices.
   Live FRED ingestion waits for the key, and the calendar uses a reviewed CSV.
   **Priority 2026-11-22:** resolve the 27 remaining participant-file errors. Preserve
   fractional NSE contract figures exactly, identify how to surface source totals that
   disagree with their components, verify title/date anomalies against source evidence,
   and retry recoverable files. Keep unresolved reports explicitly flagged.
2. **Monday 2026-11-23:** Kite login → full-session tick probe to size storage under DEC-1D-*.
3. **Daily re-measure** — the full-fit speedup is implemented. Check the full morning job's timing
   before 1d is live so it ends before pre-open capture. Incremental re-fit remains a separate follow-up.
4. **1d — ticks, option chain, Parquet cold tier** — built 2026-11-21 (DEC-1D-*), tested on recorded/synthetic data only.
   **Monday 2026-11-23:** verify on live Kite (real packet layout, tick volume per minute, export of the first full day), then tune
   `TICKS_HOT_DAYS` and the buffer sizes. From 2026-12-07 the window already covers derivatives to 15:45.
5. **1f — F&O history** — built 2026-11-21 (NSE F&O archive, `app.fo_daily`); goes live when the backend is restarted after the 1e
   download finishes. Kite active contracts are covered by 1d.
6. **Backfill database safeguards (planned):** configure an idle-in-transaction timeout on
   FinTrack's PostgreSQL connections so an abandoned write releases its locks. Bound lock waits
   during backfill writes and show a specific error in Admin if retries are exhausted. Resume
   from the committed file ledger after a retry. Verify with two database sessions that an
   abandoned transaction releases its lock, committed rows survive, and retrying the interrupted
   file adds no duplicates.
7. **Phase 1 close-out:** every slice's coverage rows green on Admin → Phase 2.

**Phase 2 — Indicators + analytics + tests (~1–2 wk).** Full TA suite (config-driven warmup,
EMA200 only ≥200 bars) + options analytics (PCR, max-pain, gamma, IV rank). Golden tests vs
reference lib, convergence tests, regression-snapshot harness seeded. *Gate:* golden +
convergence green on real Phase-1 data.

**Phase 2 workspace implementation.** Technical analytics and options analytics use read-only
research endpoints. Technical checks use stored NSE candles and a recorded Kite minute fixture.
Options checks use independently priced fixtures and TimescaleDB integration tests. Live
option-chain validation and observations for the configured IV-rank tenor remain part of the
exit gate. Complete the Phase 1 close-out before deploying the analytics.

**Phase 3 — Scoring pipeline + strategies + calibration (~2–3 wk).** Deterministic swing +
intraday pipelines; **full strategy catalogue, long + short** (shorts behind runtime flag);
one calibrated conviction shared across both; News/research LLM agent (fail-closed); custom-
strategy config. *Gate:* every candidate number reproducible by hand; same inputs → same
conviction across paths; regression snapshot blessed.

**Phase 3 candidate explanation.** Each suggestion must include a visible explanation when
it first appears. Use the same evaluated facts as the scorer. Show the strategy and direction,
the trigger and timeframe, each rule's observed value and threshold, the data timestamp and
any missing or stale inputs, and the condition that invalidates the setup when the strategy
defines one. For a futures or options suggestion, show how the specific contract qualified,
including the available expiry, strike, liquidity and pricing checks. Explain the conviction
score with its calibration evidence when available and label it uncalibrated otherwise.
Phase 8 adds guided lessons and the on-demand Explainer agent.

**Phase 3 local preview.** Candidates evaluates stored finalized daily and 5-minute
candles. Validate the live 5-minute input and actual Kite contract snapshots before enabling
scheduled scans. Daily futures checks require verified 1f data. Conviction stays uncalibrated
until backtest evaluation publishes enough outcomes for the applicable strategy revision and
instrument. The news provider needs a live acceptance check before enabling it.

**Phase 4 — Risk & portfolio (~1–2 wk).** Sizing modes (fixed-% default, fixed-lots, Kelly-
gated), risk-% vs notional-cap, lot-aware, correlation-aware sizing, portfolio caps + daily-
loss circuit breaker, structure/ATR targets. *Gate:* sizing reproducible; caps enforced in
tests.

**Phase 4 implementation status.** Paper trade plans and portfolio check calculations are
verified on held fixtures and stored candles. Active portfolio balances/display, measured
correlation and broker margin require their data inputs. Kelly stays gated until measured
outcomes meet the configured validated-history minimum. Active trailing uses an actual
paper fill and subsequent prices in Phase 5.

**Phase 5 — Paper sandbox + safety (~2 wk).** Order types (MARKET/LIMIT/SL-M/GTT), fills with
slippage + full charge stack + partial fills, MTM, TSL, EOD square-off, SEMI/FULL-auto per
strategy; DB-sourced guardrails, idempotency, persisted kill-switch/pause, security
incidents, auth + webhook secret. *Gate:* guardrail/kill-switch/idempotency tests green;
paper P&L matches hand-computed cost example.

**Phase 5 manual replay slice.** The Paper trading workspace simulates NSE equity fills on
finalized as-traded daily bars. Replay accounts, orders, fills, positions, transaction charges,
P&L and safety controls persist in the paper ledger. Account-specific fill assumptions are
fixed at creation so a configuration change does not change an existing replay. Equity
stop/target exits and conservative trailing stops are verified against final daily bars: an
observed high can only tighten the following session's stop, avoiding intrabar look-ahead.
Validate live marking, derivative contracts and approval flows before closing the full phase.

**Phase 6 — Backtesting (~2–3 wk).** Signal + **portfolio** backtesting, walk-forward
(in/out-of-sample), same cost model, chronological drawdown, **backtest↔live↔paper parity**,
segment analysis (strategy×beta×sector×time×regime), slippage calibration from ticks.
Calibration output feeds Phase 3 conviction + the explainer. *Gate:* parity green; backtest
P&L == paper P&L same trade+costs; zero-edge fixture net-negative after costs.

**Historical backtest cadence (user direction):** run a historical backtest for each strategy
as part of its validation, then evaluate it through forward paper testing. A daily historical
backtest is not required. Reruns are needed when the strategy, data, cost assumptions or
validation method materially changes, or when a reviewer requests them; record the inputs
and version for each run.

**Phase 6 runnable daily-long slice.** Verified NSE as-traded bars and aligned NIFTY
sessions now feed the five materialised strategies into a fixed-quantity single-symbol engine.
A signal completed at a close can enter only at the following session open. Entry-day
stop/target protection is active; ambiguous double touches choose the stop. Trails earned from
a high become effective next session, and the time exit follows the configured number of
completed holding sessions. Version-1 study specs retain their original fixed stops (trailing
is implemented and tested but disabled by default). Shared paper fees, slippage rounding and
cost basis apply; market slippage is deliberately not improved using a later high/low.

**Phase 6 current implementation status (updated 2026-11-28).** The v2 engine (ATR-buffered
swing-low stops, confirmed pivot resistance, 2R target, 1R-activated trail, gap-aware adverse
execution, per-signal lookbacks) is implemented and tested. Replacement studies for
NSE:ASIANPAINT, NSE:ICICIBANK, NSE:SBIN and NSE:SUNPHARMA ran on 2026-11-28 (10 baselines ×
4 symbols = 40 runs; 2025-01-01–2026-11-20, 10 shares fixed; `scoring_calibrations` populated).
Two swing strategies reached the 30-observation threshold: bollinger_squeeze_long (56%) and
relative_strength_long (48%). The remaining three fire too rarely over 4 symbols in this
period to calibrate; a broader run is a Phase 6 follow-on. The ConvictionChip shows real
calibrated win rates for matched bollinger_squeeze_long and relative_strength_long signals.
Portfolio replay, walk-forward validation and full scanner/paper parity remain outstanding.

**Phase 6 first cohort.** The initial historical studies are the five daily long signals:
52-week breakout, EMA 50/200 cross, RSI bounce, Bollinger squeeze and relative strength.
Each uses a versioned baseline with next-session entry, explicit stop/target and maximum
holding-session assumptions. These assumptions are research inputs, not calibrated claims;
results must record the exact strategy revision before they can be compared or promoted to
forward paper testing.

**Baseline reset — 2026-11-24 (user direction).** The original 20 fixed-percentage
baseline runs (IDs 1–20), their 269 fills, 9,380 daily equity rows and 20 metric rows were
removed from the production backtest ledger. The comparison JSON was removed from the current
checkout and deployment evidence; its forward-paper candidate suggestions are withdrawn.
The engine, automated software tests, verified source history, paper accounts, migrations and
prior Git commits remain. This was an explicit result-data deletion, not a destructive test
against the application database. The API now returns zero runs. Removal receipt:
`docs/data/phase6_reset_20261124.json`.

**Confirmed replacement-study scope (now executed, 2026-11-28).** 10 shares per entry, no
risk-budget-based position sizing. 2025-01-01–2026-11-20 on NSE:ASIANPAINT, NSE:ICICIBANK,
NSE:SBIN and NSE:SUNPHARMA. Extended v1 calibration runs (2018-06-01–2026-11-20) provide the
30-observation floor for bollinger_squeeze_long and relative_strength_long. Broader symbols
and historical context (beta, P/E, market regime) remain Phase 6 follow-ons.

**Implemented execution rules (approved and live as of 2026-11-28).** Signal definitions at
revision 1 unchanged; execution assumptions at revision 2. All prices, ranges and
indicator values used to form the plan must come from completed sessions through the signal
close. Entry remains the following actual session open with adverse modeled slippage.

| Signal | Proposed initial stop anchor | Proposed maximum completed holding sessions |
|---|---|---:|
| 52-week breakout | Lowest low of the 20 completed bars ending with the signal bar | 20 |
| EMA 50/200 cross | Lowest low of the 20 completed bars ending with the signal bar | 20 |
| RSI bounce | Lowest low of the 5 completed bars ending with the signal bar | 15 |
| Bollinger squeeze | Lowest low of the 5 completed bars ending with the signal bar | 15 |
| Relative strength | Lowest low of the 10 completed bars ending with the signal bar | 20 |

- Initial stop: anchor minus 0.25 × Wilder ATR(14), rounded down to integer paisa. Reject an
  entry at/below its stop or with unavailable inputs; record the exact reason. The buffer
  and lookbacks are explicit research hypotheses, not optimized or proven parameters.
- Define resistance deterministically: a strict pivot high exceeding each of its two
  neighbouring highs on either side, confirmed only after those two later sessions close.
  Search pivots in the preceding 252 sessions through the signal close; select the nearest
  confirmed price strictly above the actual slipped entry. No future-confirmed pivot is used.
- Target: use that resistance if it offers at least 2 × initial per-share risk (2R); reject
  the entry if the nearest resistance offers less. If no qualifying overhead resistance
  exists in the defined history, propose a 2R target. Record the chosen level/source and
  whether the fallback was used. Resolve the target and eligibility at entry using the
  previously frozen resistance candidates and the known open, never that day's high/low.
- Trail: activate only after a completed close reaches entry + 1R. At that close, propose
  `max(previous stop, highest high since entry − 2 × current Wilder ATR(14))`, rounded down.
  Apply it only from the following session. Never loosen it. Keep the original target fixed.
- Protection is active from entry. A stop/target double touch uses the stop; gap-through stops
  receive gap-aware adverse execution. Keep the shared daily participation budget and
  latched next-open liquidation for partial exits. Time exits occur at the open after the
  specified number of completed holding sessions. Mark remaining positions at the study end.
- Record beta/P/E/regime as analysis context initially, not new entry filters. Additional
  filters must be declared and versioned before evaluation; do not pick thresholds after
  inspecting winners. Retain the v1 baseline code/tests as regression coverage, but do not
  regenerate withdrawn v1 results as a substitute for agreed replacement studies.

**Required per-session, signal, entry and exit evidence (to implement after agreement).**
Store an immutable context snapshot for every evaluated symbol/session and every signal,
including rejected/skipped signals and their reasons, not just executed trades. Link fills to
the originating signal/plan. Store data values and formulas in addition to labels. The results
UI must let a user inspect this evidence and compare results by captured context.

| Context | Required historical values and provenance |
|---|---|
| Market setup | NIFTY OHLC, 1/5/20-session returns, SMA50/SMA200 and distances, 20-session realized volatility; numerical regime definition/version. Sector index and India VIX only when dated coverage is verified. |
| Stock setup | Signal-day OHLCV, body/wick/range/gap measures, RSI, EMAs, bands/width, ATR14, preceding range, relative volume, benchmark-relative returns and every passed/failed detector condition. |
| Beta | Rolling 60- and 252-return beta versus NIFTY, `cov(stock returns, market returns) / var(market returns)`; aligned simple daily returns through the signal date, exact sample counts/window/basis. Missing sessions, share actions or zero benchmark variance must be flagged rather than producing a number. Classification thresholds remain unapproved. |
| Price position | Distance from preceding 252-session high/low, range position, new-high flag and distances to relevant moving averages/support/resistance. Store inclusion/exclusion of the signal bar explicitly; prior-range breakout position may exceed 100%, so do not silently clamp it. |
| Valuation | Historical P/E, its price date, EPS value, trailing earnings periods, consolidated/standalone and basic/diluted basis, original results publication/availability time, source URL/document hash, calculation version and observation age. A high/low label requires a defined historical or dated-peer comparison; never a universal fixed P/E cutoff. Non-positive EPS is not a meaningful positive P/E. |
| Wider context | Dated delivery percentage, market cap/share count, corporate actions, results/board-meeting calendar, available announcement/news metadata, sector/industry and derivatives positioning where verified. Derivative FII/DII positioning is not cash flow. Missing/stale fields remain explicit. |
| Execution path | Signal/decision timestamp, next eligible session, planned anchors/buffer/ATR/resistance, entry gap, slipped fill, stop/target at entry, each daily trail update and its effective session, holding count, participation/expiry/skip decisions, fees, allocated cost, exit reason, realized P&L, open marked equity, and optional maximum favourable/adverse excursion clearly labelled as post-entry outcome. |

Every contextual observation needs its historical observation date, availability cutoff,
source identifier/URL, import time, method/window and quality/status (`available`, `missing`,
`stale`, `not_applicable` or `ambiguous_availability`). Outcome-only fields must be segregated
from decision inputs and never fed back into the same trade's rules. Capture entry-open gap
separately from signal-close context; do not attach the entry day's final data to the entry.
Events with only a publication date, but no time, cannot be assumed available before that
session's signal: use a documented conservative lag or mark the availability ambiguous.

**Historical P/E dependency.** The current schema stores market cap and fundamentals-lite
announcements/dates, not a point-in-time earnings/P/E series. Need a verified dated P/E source
or original financial results with availability timestamps and consistent trailing EPS before
claiming P/E capture. Never backfill 2025 trades with today's P/E, present-day peer membership,
or later-restated earnings that were not known then. Define own-history percentile/peer basis,
minimum history and high/low thresholds before using the label. This new requirement extends
the earlier fundamentals-lite scope; no paid vendor/dependency has been selected or authorized.
Missing optional context may be recorded as missing only under an agreed coverage policy;
missing execution inputs must reject a trade/run. Do not silently imply complete coverage.

**Next gate.** Agree the proposed stop lookbacks/buffer, resistance/target rule, trailing
activation/distance, holding limits and the treatment of unavailable historical context.
Then implement versioned plans/context persistence/results inspection, add causal and
point-in-time fixtures on `_test`, and rerun the same period/four symbols. Compare only after
that evidence exists. No replacement strategy result or forward-paper candidate is asserted.
Portfolio, independent out-of-sample, corporate-action/dividend handling and full parity remain
Phase 6 follow-ons. PAPER_MODE must stay true; no real orders or Telegram messages.

**Phase 7 — Options multi-leg (~2 wk).** Spreads, iron condor, straddle/strangle, covered
call, calendar; payoff-diagram engine; phase-unlock progression. *Gate:* payoff math
validated; multi-leg fills + margin modeled in the sandbox.

**Phase 8 — Frontend + learning layer + agents (~3–4 wk).** Design system (one formatter,
primitives, Beginner/Pro, dark/light), honest-UI, full nav (Dashboard, Journal, Backtest,
Analytics, **Options** flow, Learn, Settings, Admin), charts (openalgo-charts per DEC-CHART + Recharts +
payoff), responsive + mobile tabs + PWA. Learning: "Why this trade?" w/ history, risk slider,
payoff diagrams, pre-open tutorial, prediction-vs-outcome journal, glossary, curriculum.
Explainer + Q&A + commentary agents. *Gate:* `tsc` clean; a beginner understands any
candidate's why + ₹-risk; no UI number contradicts the backend.

**Phase 9 — Observability & ops hardening (~1–2 wk).** Metrics, error tracking, dead-man's-
switch, health dashboard; backups/PITR + replica; native prod deploy (systemd units + Caddy/nginx reverse proxy) behind
Tailscale. *Gate:* restore-from-backup tested; dead-man's-switch fires on a stalled scheduler.

**Phase 10 — Forward-test gate (4–6 wk paper, calendar).** Reconciliation (signal vs fill vs
modeled slippage), realized win-rate/expectancy vs backtest, monitoring, daily candidate-
quality report. **Pass criteria (all must hold; tune #2/#5 to risk appetite):**
(1) ≥100 closed paper trades total, ≥20/strategy, ≥4 weeks, profitable in ≥3 of 4 weeks;
(2) expectancy **≥ +0.25R net of costs**, still positive after dropping the top 2 winners;
(3) profit factor ≥ 1.3; (4) win-rate within ±10pp of the strategy's backtest (consistency,
not an absolute gate); (5) max drawdown ≤ 12% of paper capital; (6) modeled fill within ±25%
of the real printed post-signal price, no systematic optimism; (7) forward expectancy ≥ 65%
of backtested (overfit check); (8) zero unexplained orders/incidents, kill-switch + dead-
man's-switch verified, 100% trades reconciled; (9) a **small live pilot** (min size, semi-
auto, real orders) to measure real slippage before full-size live. *Gate:* all nine → go/no-go.

**Phase 11 — Live trading (gated).** Kite order placement, funds/margin, recovery, live P&L;
semi-auto first; Telegram confirm on first live trade. *Only after Phase 10 passes.*

**Phase 12 — Advanced.** Sector rotation, correlation/portfolio heatmaps, options-flow
dashboards (IV surface, max-pain heatmap), Kelly (post-data), multi-broker, native app.

---

## Standing rules
`PAPER_MODE=true` until Phase 10 passes · every change lands with its test, CI gates merges ·
nothing hardcoded, integer paisa · update `CHANGELOG.md` · destructive/outward ops snapshot-
first + confirm · a phase's gate must be green before the next starts.

## Timeline (rough)
~16–22 engineering weeks through Phase 9, + the 4–6 week forward-test window, before live is
on the table. Front-loaded on data (Phases 0–1) so the back half is assembly, not firefighting.
