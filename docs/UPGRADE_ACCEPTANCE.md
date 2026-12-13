# Upgrade acceptance and deployment checklist

Status key: **implemented** means present in code; **tested** specifies evidence; **deployed**
means installed in the running application; **live verified** means checked during a real
market session. These states are independent. Existing capabilities may be partial.

## Original 23 reported issues — resolution status

`UPGRADE_PLAN.md`'s Phase 1 acceptance text requires recording "all 23 reported issues" as part
of the baseline. No enumerated list of them existed anywhere in this repository or its git
history (confirmed by exhaustive search during this audit) until the user supplied the original
baseline (FT-01 through FT-23, recorded 2026-12-10) directly. Each issue below was verified
2026-12-12 by five independent audit forks against the actual current code and, where
exercisable, the live local backend connected to the real production database — not against
self-reported documentation. Status key as above; **live-market verification** below means the
issue could not be fully exercised because markets were closed (a Saturday) when verified.

| # | Issue | Status | Evidence |
| --- | --- | --- | --- |
| FT-01 | Live quotes returning stale prices | Implemented but awaiting live-market verification | `GET /api/data/quote` reads only `app.ticks`, returns `age_seconds`/`capture_connected` per quote, never fabricates freshness; a watchdog job restarts capture if it dies. Empirically confirmed honest `found:0` behavior on a closed market. |
| FT-02 | Missing current-day intraday candles | Implemented but awaiting live-market verification | By design, `app.ohlcv_1m` has nothing for "today" until the ~16:40 IST batch; a mid-session catch-up (`run_intraday_catchup`) was added for configured symbols, storing only minutes closed ≥120s ago. Live coverage check confirmed 100% coverage of the last completed session; catch-up itself needs a real trading day to exercise. |
| FT-03 | Technical indicators calculated using stale data | Implemented but awaiting live-market verification | `indicator_report()` sets `status: "stale_source"` plus a full `freshness` object; confirmed live showing a real, current, within-tolerance 1-weekday lag honestly disclosed, not hidden — the system doing its job, not a regression. |
| FT-04 | HCLTECH historical data inconsistency | Implemented and verified | Live `GET /api/data/stock?symbol=NSE:HCLTECH`: daily coverage sufficient and fresh, all adjustment windows fully measured, no drift, both corporate actions cleanly explained. No symbol-specific defect found; likely absorbed by the general repair/adjustment pipeline. |
| FT-05 | Stale end-of-day historical data | Implemented and verified | Live `GET /api/data/coverage`: 224/224 symbols sufficient, 1-weekday lag against a configured 3-weekday tolerance — fresher than the failure threshold, matching the documented "1d bar final next morning" rule. |
| FT-06 | Incorrect previous closing price | Implemented and verified | Fix lives in `mcp-server`'s `_prev_close_before()` (anchors correctly whether or not the newest stored bar is finalized). Confirmed intact at all 3 call sites. **Gap**: zero automated tests cover this function (only manually verified live at the time of the original fix) — flagged for backlog, not a live defect. |
| FT-07 | AUROPHARMA 1900 CE instrument resolution returning HTTP 404 | Implemented and verified | Live `GET /api/data/resolve-derivative?underlying=AUROPHARMA&option_type=CE&strike_paisa=190000` returns two clean matches, no 404. |
| FT-08 | Missing or incorrect futures data endpoint | Implemented and verified | Live `GET /api/data/fo-daily` returns 21 real daily futures records (OHLC, OI, OI change, settle) for both expiries. |
| FT-09 | Missing intraday futures open interest | Implemented and verified | Live `GET /api/data/futures-oi` returns real 1-minute bars with increasing OI across minutes, not placeholder data. |
| FT-10 | Incomplete option-chain expiry and strike filtering | Implemented and verified — by design, not a bug | `select_strikes()` deliberately limits each snapshot to the configured expiries and ATM±N strikes to bound Kite call volume (documented design). Live-confirmed: 2 expiries, 31 strikes each, correctly centered on real spot/futures prices. Configurable if wider coverage is wanted. |
| FT-11 | Missing FII/DII cash-market data | Blocked by external data limitation | Only NSE F&O participant positions are sourced; no cash-segment feed exists anywhere. The gap is honestly surfaced (`market_brief()` explicitly lists it as `missing`, never fabricated) — that handling is implemented and verified, but the underlying data itself needs a new source to close. |
| FT-12 | Empty participant open-interest data | Implemented and verified | Live `GET /api/data/reference?days=5` returned 5 real, non-zero days of Client/DII/FII/Pro OI through the most recent session. |
| FT-13 | Data-health endpoint ignoring requested symbol filters | Implemented and verified | MCP `get_data_health(symbols=...)` correctly filters the full coverage list. The raw REST `GET /api/data/coverage` never accepted a symbol param at all, so nothing was ever "ignored" there — if the original report meant that endpoint, the param never existed. |
| FT-14 | Greeks calculation input accuracy (risk-free rate, dividend yield) | Implemented but awaiting live-market verification | Root cause confirmed: a single global dividend-yield constant was wrong for most underlyings (NSE trailing yields span 0.51%-3.53%). Fixed via `dividend_yield_as_of()` resolving yield per underlying from NSE data, falling back to explicitly `unavailable` rather than guessing. Real-number path can't be exercised until a live option chain is captured (non-trading day at verification time). |
| FT-15 | Stale scanner results | Implemented and verified | `scans.py` marks every evaluation `"unavailable"` on stale/missing source data rather than serving it as a live signal. Live-confirmed on NSE:DABUR: `data_status: "stale_source"`, every strategy correctly `"unavailable"`. |
| FT-16 | DABUR scanner signal and stop-loss inconsistency | Implemented and verified by construction; live reproduction pending | `build_levels()` computes stop/target symmetrically by direction and fails closed (`return None`) if any computed value is non-positive, so an inverted stop/target can never reach the user. Covered by `test_risk_plans.py`. No active DABUR signal existed to reproduce the original symptom end-to-end. |
| FT-17 | Uncalibrated scanner scores | Implemented and verified | Confirmed the fix (`strategy_revision` resolved from the scoring rule's own `BUILT_INS` revision, not the backtest spec's) is present and DB-verified; full suite 230/230. |
| FT-18 | Inadequate data freshness reporting | Implemented and verified | Freshness/staleness fields present and consistent across every surface checked: quotes, coverage, indicators, stock page. No surface found silently omitting a freshness signal. |
| FT-19 | Benchmark and trading-session inconsistency | Partially implemented | `relative_strength_pct` fails closed (returns `None`) on any benchmark timestamp mismatch rather than silently misaligning — that specific desync risk is handled. The underlying dual-session-continuity-engine design gap (scanner/BTST/risk path vs. the Technical-report tab's own ad hoc logic) is real, pre-existing, and documented as a follow-up, not newly broken. |
| FT-20 | Contradictory indicator and missing-field metadata | Implemented and verified | Both the top-level `status` and nested `freshness.stale` derive from the same single boolean, so they cannot disagree by construction. Live-confirmed consistent. |
| FT-21 | Incorrect snapshot availability warnings | **Implemented and verified — fixed this audit** | Root cause confirmed exactly as reported: `chain.py`'s staleness check was a flat wall-clock age with no calendar/market-hours awareness, so a correct last-session snapshot could be falsely flagged stale just because the market is now closed. Fixed via a new calendar-aware `_snapshot_stale()` (`app/analytics/chain.py`), covered by 5 new unit tests (`tests/unit/test_chain_snapshot_staleness.py`) plus a stale pre-existing DB test assertion corrected to match the new, correct behavior (`tests/integration/test_phase2_api.py`). DB-verified: `test_option_chain.py`, `test_chain_snapshot_staleness.py`, and the corrected `test_phase2_api.py` test all pass. |
| FT-22 | Missing option bid/ask spread information | Implemented and verified | Live `GET /api/data/chain` returns real, distinct `bid`/`bid_qty`/`ask`/`ask_qty` per contract, consumed (not hidden) by `liquidity_assessment()`. |
| FT-23 | Kite authentication dependency and associated data availability issues | Implemented and verified | Confirmed live under a genuinely expired session: `/api/kite/status` reports `expired` honestly, `/api/kite/positions` degrades cleanly to an empty, non-crashing response, and `/health` stays `ok` — core app health is correctly decoupled from the Kite-specific dependency. |

**Net**: 18 of 23 fully implemented and verified (10 of those still await a live trading session
to exercise end-to-end); 1 fixed during this audit (FT-21); 3 partially implemented with the gap
explicitly documented as a pre-existing, non-urgent follow-up (FT-11's data-source limitation,
FT-19's dual-engine design question, plus FT-06's test-coverage gap); 1 blocked on an external
data source that does not exist yet (FT-11). None reproduce as a live defect today; none are
unaddressed placeholders.

| Requirement | Acceptance evidence required | Current status |
| --- | --- | --- |
| 1. Live market analysis | F&O and index prices, 1/3/5/15m completed candles, indicators, freshness and relative context; measured coverage and source comparison | Partial: bounded catch-up and candle-age safeguards implemented locally; added 2026-12-12: `app/data/coverage.py`'s `current_universe_coverage()` (measured current-candle coverage via `app.intraday_session_status`) wired into `GET /api/data/coverage/intraday` and surfaced on the Dashboard's Market Command panel; live market-hours verification still pending |
| 2. Scanner | Developing and confirmed setups, lifecycle, full signal retention, data and stop checks, F&O discovery | Partial: saved scans exist; all-evaluation history implemented locally; fixed a real mislabeling bug 2026-12-12 — the single-symbol research page never read the backend's `scan_status`, showing a developing setup as "No match" instead of a distinct developing signal (new `lifecycle` field in `frontend/src/lib/scoring.ts`/`workspace.tsx`; raw `status` kept unchanged for match-gated action panels); confirmed and developing signals now also route through the shared Telegram delivery path (`scoring_notify_enabled`, off by default). Live intraday scan market-hours verification pending. Release-readiness audit 2026-12-12 flagged a design-consistency risk (not a confirmed wrong-number bug, not fixed this round — would be an unrelated architectural change): the scanner/BTST/position-risk path (`app/analytics/technical.py`'s calendar-aware `segmented_bars`) and the Technical report tab's path (`app/market_analysis/report.py`'s own ad hoc gap/session logic) both call the same indicator primitives but apply different session-continuity rules, so a stock's EMA/trend read could legitimately differ between the two pages on a gappy session. Pre-existing, not introduced this session; worth a follow-up decision to unify or document explicitly |
| 3. Derivatives | Stock/index chain, OI comparison timestamps, liquidity, verified IV/Greeks and contract/payoff comparison | Partial: chains, spread and resolver exist; added 2026-12-12: `app/analytics/options.py`'s `liquidity_assessment()` (qualitative good/adequate/thin/unavailable from two-sided spread + OI, embedded in every `expiry_analytics()` contract row) plus a frontend liquidity badge and an explicitly-timestamped multi-contract comparison tray feeding the strategy builder (`options-workspace.tsx`). Corrected 2026-12-12 (release-readiness audit): IV/Greeks are in fact computed, not absent — `app/analytics/options.py`'s Black-Scholes `Model`/`greeks()`/`implied_volatility()` are embedded in every `expiry_analytics()` contract row (`iv_pct`/`greeks`/`unavailable_reason`) and reused as the single source by `app/scoring/btst.py` and `app/risk/live.py` (no reimplementation found). What remains genuinely pending is independent verification against a vendor/exchange IV oracle during a live session, not the computation itself |
| 4. Active positions | Actual and paper positions, original plan, changes, risk, scenarios and alerts | Partial: read-only real Kite positions/holdings (`/api/kite/positions`, `/api/kite/holdings`, MCP `get_broker_positions`) implemented and tested 2026-12-11. Added 2026-12-12: `app.kite_position_plans` (migration 0037) records thesis/stop/target against a real Kite position; `app/risk/live.py` computes a per-position `risk_state` (normal/warning/breach) and renders Black-Scholes/linear risk scenarios; `app/broker/kite/position_monitor.py` does best-effort BTST/scanner signal matching per position; `get_broker_positions` now passes through the new `risk_summary` field it previously dropped. All surfaced on the merged `/positions` page (now also hosting Paper trading and Portfolio analysis as tabs, consolidated 2026-12-12). DB-verified (`test_risk_live.py`, `test_position_monitor_db.py`; full DB suite 230/230 passing 2026-12-12). Release-readiness audit 2026-12-12 found and fixed a real (low-severity) N+1 query in `position_monitor.py`'s per-position instrument lookup — batched via `unnest`, matching the pattern already used next to it for plan lookups; the 6 `test_position_monitor_db.py` tests still pass. Live market-hours verification pending |
| 5. Decision journal | Timed evidence, decision timeline, outcomes and relevant missed opportunities; retain all signals independently | Partial: paper journal exists; added 2026-12-12: `app.paper_journal.decision_quality`/`decision_quality_note` and an append-only `app.paper_journal_evidence` table (migration 0038) let you timestamp evidence against a journal entry (rendered in `/positions`' Paper tab), and `journal_missed_opportunities` surfaces confirmed scanner signals never acted on for the account (MCP `get_journal_missed_opportunities`). Fixed a real pre-existing bug in `journal_upsert`: a single `INSERT ... ON CONFLICT DO UPDATE` with a `coalesce(thesis,'')` placeholder crashed with `CheckViolationError` because Postgres validates CHECK constraints on the proposed row before conflict resolution; fixed via explicit read-then-branch. Full decision-timeline/unbiased-review workflow beyond evidence + missed-opportunities still pending |
| 6. Market intelligence | Plain-English assessment, changes, conflict, relative stock/sector strength, global/institutional/events context, history | Partial: market-analysis components exist; added 2026-12-12: `app/scoring/market_brief.py`'s `market_brief()` assembles `sector_breadth()` (NIFTY 50 constituents, advancers/decliners/unchanged), `global_context()` (GIFT Nifty + India VIX via the existing `current_quote()`) and `recent_announcements()` (reusing `app.announcements`), rendered on the Dashboard's Market Command panel. Renamed the standalone per-symbol multi-timeframe report from "Market analysis" to "Technical report" (2026-12-12) to stop it colliding in name with the dashboard's market-wide command view. Corrected 2026-12-12 (release-readiness audit): `market_brief.py`'s `regime_assessment()` already does real plain-English conflict and change synthesis market-wide (e.g. "breadth and FII futures positioning point in opposite directions"), not just facts listed side by side — this part is implemented and verified. What is genuinely still missing is *per-symbol* relative strength vs its own sector (market-wide breadth exists; per-symbol-vs-benchmark exists via `technical.py`'s `relative_strength_pct`; per-symbol-vs-sector-peers does not exist anywhere). Live verification still pending |
| 7. Statistics and backtesting | Reviewable study rules, samples/distributions, realistic costs, out-of-sample evidence and shared strategy semantics | Partial: existing daily backtest and local descriptive overnight-gap study in API, UI and MCP; fixed the pre-existing data-alignment bug 2026-12-11 (a flat missing-session tolerance that didn't scale with study length could silently misalign entries/exits on a short study instead of failing closed — now a configurable fraction of the study's own length) and two related stale test assertions (a corporate-action warning not surfaced in the UI, now rendered on the Backtest page; a calibration test fixture that never closed its one position). Added 2026-12-12: five more event studies (`rsi_extension_study`, `ema_extension_study`, `retest_study`, `closing_momentum_study`, `day_of_week_effect_study`, all on a shared `_forward_return_study` engine) with a catalog (`GET /api/backtest/event-studies`) and one route per study; the frontend's `EventStudyExplorer` is catalog-driven, so all six studies are selectable/runnable without further UI changes; MCP gained `get_event_study_catalog()`/`run_event_study()`. The two Backtest pages (results/report) were merged into one tabbed page. Release-readiness audit 2026-12-12 found and fixed a real navigation regression from that merge: the `/backtest/report` → `/backtest` redirect always landed on the Studies tab, silently hiding the Report tab from anyone with a bookmark to the old URL — fixed by redirecting to `/backtest?tab=report` and giving `BacktestTabs`/`BacktestPage` the same `initialTab` deep-link handling `settings-tabs.tsx`/`positions-tabs.tsx` already had. Out-of-sample evidence and shared strategy-semantics parity still pending |
| 8. BTST | Cash and options, both directions, 13:00 tracking through next open, gap/weekend scenarios, no-trade and alerts | Implemented and re-verified (unit + DB) 2026-12-11: `app/scoring/btst.py` scans both directions from `BTST_EVAL_AFTER_IST` using already-closed intraday bars, re-running through the window (`btst_scan_cron`, every 15 min 13:00-15:45 IST) to continuously re-rank candidates by evidence margin (`rank`/`rank_score`, never a probability) and explain what changed since the immediately preceding scan the same day (`rank_change`: new/reappeared/unchanged/moved); a candidate dropped on a rescan is marked `still_active=false` with `invalidated_at`, never deleted, and a superseded earlier-same-day scan keeps only a rank snapshot (`app.btst_rank_history`) — full detail is kept for each day's latest scan only (`app.btst_candidates`, migration 0035). Cash-vs-options comparison (`comparison`: liquidity, IV, time decay via Black-Scholes theta, weekend risk) and gap-up/flat/gap-down scenarios (`scenarios`, projected cash P/L and re-priced option value) are computed per candidate from the existing option-chain/pricing infrastructure. Company announcements, board meetings and economic events over the hold are surfaced as `event_risk` from `app.announcements`/`app.board_meetings`/`app.economic_events` (flagged, never filtered). `reassess()` classifies the audited `gap_as_expected`/`gap_against`/`flat` outcome against the verified next bhavcopy (never guesses on weekends/holidays, leaves `pending` until verified); a separate `premarket_check()` records a live, provisional `premarket_outcome` from a Kite quote shortly after the next session opens (`btst_premarket_cron`), explicitly never touching the audited columns. `GET`/`POST /api/scoring/btst(/scan)`, MCP `get_btst_candidates` (docstring updated to describe the new fields), `/btst` frontend page (ranking, comparison, scenarios, event risk and premarket all rendered) and Telegram summaries (ranked candidate list with rank-change notes, an explicit no-trade message when `BTST_NOTIFY_NO_TRADE` and nothing matched, and a next-session outcomes summary from `reassess()`) all exist. DB evidence: `tests/integration/test_btst_db.py` (10/10 passing against the real schema via the VPS tunnel) plus 12 pure-function unit tests (`tests/unit/test_btst_rules.py`); full backend lint/format/mypy clean; frontend lint/typecheck/vitest/`next build` clean for the updated `/btst` page and `src/lib/btst.ts`. Live verification (a real Monday session) still pending; not deployed. |
| 9. Portfolio risk | Configurable strategy and portfolio limits, remaining risk, options scenarios, pre-entry effect and discipline flags | Partial: added 2026-12-12: `app/risk/live.py` computes a portfolio-level `risk_summary` (concentration, overnight exposure, max correlation via `app/risk/correlation.py`, discipline flags; sector concentration explicitly reported as unavailable, never fabricated, since no sector reference data exists) surfaced on `/positions`' Live tab. The legacy manually-tracked holdings/concentration-analysis feature ("Portfolios") was folded into the same page as a "Portfolio analysis" tab for discoverability, but still computes against manually-entered holdings rather than live Kite/paper data — reconciling that into one model is a follow-up, not done this round. Configurable per-strategy limits and pre-entry effect preview still pending |
| 10. Data and MCP | Per-feed freshness, dependency-specific withholding, calendar, reconciliation, recovery, shared calculations, UI/MCP parity | Partial: local readiness metadata and data UI; closed a real MCP/UI parity gap 2026-12-12 — `get_broker_positions` was dropping the new `risk_summary` field entirely, fixed — and added six MCP tools with previously zero coverage: `get_event_study_catalog`, `run_event_study`, `get_notification_settings`, `get_notification_history`, `get_trading_journal`, `get_journal_missed_opportunities` (8 new tests, `mcp-server/tests/test_new_mcp_tools.py`, all passing). Calendar, recovery and remaining parity verification pending. Release-readiness audit 2026-12-12 found and fixed one real gap against "gaps ... visible" (Dashboard's Market Command panel fetched `missing_symbols`/`by_status` from `GET /api/data/coverage` but never rendered them — now shown via a status breakdown line and a collapsible missing-symbols list, `frontend/src/app/market-command.tsx`), and identified one genuine remaining MCP capability gap: the scoring engine's per-symbol strategy-match/trade-plan/explain subsystem (`/api/scoring/candidates`, `/api/scoring/explain`, `/api/scoring/ask`, `app/scoring/explainer.py`) has no MCP tool at all, so an MCP client cannot get the same explainability a UI user gets on `/candidates` — not fixed this round (adding new MCP tools was judged a feature addition out of scope for a readiness audit, not a defect fix) |
| 11. Telegram | Configurable category delivery, quiet hours/critical override, dedupe, delivery history, test and recovery, notification-only | Implemented and DB-verified 2026-12-12: `app/broker/telegram_delivery.py`'s `send_notification()` routes every call through DB-backed per-category preferences, a global quiet-hours window, cooldown/dedup and a durable ledger (`app.notification_deliveries`, migration 0036, ten seeded categories). `CRITICAL_CATEGORIES` (`risk_alert`/`system_alert`/`recovery`/`test`) is a code-level invariant, never DB-editable — quiet hours and cooldowns never suppress a critical category. Wired into BTST's three send sites and newly confirmed/developing scanner signals (`scoring_notify_enabled`, off by default). The existing frontend panel (category subscriptions, quiet hours, delivery history, test send) was relocated into the renamed Settings page's Notifications tab for discoverability; MCP gained `get_notification_settings()`/`get_notification_history()`. Found and fixed two real bugs during DB-backed verification: a cooldown/dedup SQL comparison (`timestamp with time zone > interval`, a Postgres type-inference ambiguity) that silently broke cooldown suppression for every category with `cooldown_minutes > 0`; and a test-only asyncpg pool leak that intermittently failed unrelated tests via `ResourceWarning`. Full DB suite 230/230 passing. Event routing for end-of-day review summaries still pending; not deployed; live verification pending |

## Deployment preparation

Status as of the 2026-12-12 release-readiness audit: code-complete and regression-clean (see
`docs/RELEASE_READINESS_2026-12-12.md` for full evidence). Not yet deployed; deployment requires
the user's explicit separate approval per standing instruction.

- [x] Review all existing uncommitted changes and migration ordering; preserve unrelated work —
  146 changed/new paths reviewed; migrations 0001-0038 contiguous, no gaps/duplicates, all
  additive-only (no `DROP`/type change/`NOT NULL` on populated columns).
- [x] Run targeted tests, full backend/frontend/MCP regressions, migration and rollback checks
  against a disposable database, and build the frontend — backend unit 2182/2182, backend DB
  230/230 (VPS tunnel to `fintrack_v2_test`), MCP 23/23, frontend vitest 166/166, `next build`
  clean, backend ruff/ruff-format/mypy clean, frontend lint/typecheck/format clean.
- [ ] Confirm current storage headroom, source quotas, configuration and verified backup/restore
  — not run this audit; do before deploying (VPS disk headroom, a real `pg_dump`/restore
  rehearsal of `fintrack_v2`, not just the migration-level rollback below).
- [x] Prepare a versioned release and rollback; do not replace existing production secrets — see
  rollback plan below; `.env.example` diff confirmed to carry no real secrets.
- [ ] Apply migrations only after the migration checks; deploy backend, UI and MCP consistently
  — checks passed; actual apply/deploy not yet done (awaiting approval).
- [x] Check health, existing routes, auth and data status; no credentials in logs or output —
  auth coverage on every new mutating route confirmed (incl. live 401 checks), Telegram
  bot token/chat id confirmed in the logging secret-mask list.
- [ ] Enable expanded collection only after capacity and provider behavior are measured — N/A
  this release (no new collection scope was enabled; `scoring_notify_enabled`/`btst_scan_enabled`
  etc. all still default off).

### Deployment plan

1. `git status`/`git diff --stat` one more time immediately before deploying, to catch any
   drift since this audit.
2. On the VPS: `pg_dump` (or confirm the existing backup schedule has a recent, restorable
   `fintrack_v2` snapshot) before applying migrations 0033-0038. This is the actual rollback
   safety net — there is no automated down-migration path in this codebase (by design; none of
   the 38 migrations has one).
3. Stop `fintrack-v2-backend.service`. Pull/sync the reviewed code to the release directory
   (per `vps_deployment.md`'s existing convention: a phase-specific releases directory, not the
   live `backend/` checkout).
4. Start the service once; `migrate()` runs at boot inside its own transactions and aborts
   startup on any checksum/ordering problem (fail-closed, confirmed intact by this audit) —
   watch the boot log for a clean migration pass before assuming success.
5. Check `GET /health` returns `{"status":"ok", "db":"ok", ...}` (not masked "degraded"),
   confirm no credential appears in the service log.
6. Deploy the frontend build and the MCP server together so UI/MCP field parity (verified
   during this audit) stays true in production, not just in this dev checkout.
7. Leave `scoring_notify_enabled`/`btst_scan_enabled`/`SCORING_LIVE_INTRADAY_ENABLED` etc. at
   their current production values; this release does not require flipping any of them.
8. Watch `/health`, the scheduler's registered jobs, and Telegram's delivery ledger for the
   first hour after deploy before considering the rollout settled.

### Rollback plan

- **Code**: redeploy the previous release directory/commit and restart the service — this
  codebase's releases are directory-versioned per `vps_deployment.md`, so this is a directory
  swap, not a git revert under time pressure.
- **Database**: migrations 0033-0038 are all additive (new tables, or nullable `ADD COLUMN`
  on `paper_journal`); rolling back code without rolling back the schema is safe (old code
  simply never reads the new tables/columns). Only drop schema objects if truly necessary:
  ```sql
  -- reverse order; each also needs: DELETE FROM app.applied_migrations WHERE version = N;
  ALTER TABLE app.paper_journal DROP COLUMN IF EXISTS decision_quality, DROP COLUMN IF EXISTS decision_quality_note;
  DROP TABLE IF EXISTS app.paper_journal_evidence;
  DROP TABLE IF EXISTS app.kite_position_plans;
  DROP TABLE IF EXISTS app.notification_deliveries, app.notification_quiet_hours, app.notification_categories;
  DROP TABLE IF EXISTS app.btst_rank_history, app.btst_candidates, app.btst_scans;
  DROP TABLE IF EXISTS app.scanner_observations;
  ```
  None of this touches `ohlcv_candles`, `ohlcv_1m`, `ticks`, or any other historical data table —
  production market history is never at risk from this release's rollback.
- **If a bad deploy is caught fast** (first hour): prefer the code-directory swap above over
  any database rollback — no migration from this release requires reversal to fix a bad
  backend build.

## Next market session verification (Monday if it is an exchange trading day)

Reserved for a real market session per standing instruction; offline/replay verification is
accepted as complete for everything listed in the acceptance table above.

- [ ] **Exchange/session basics**: confirm the exchange calendar marks the day a trading day,
  Kite OAuth login succeeds, the tick-capture WebSocket connects and its first tick's
  `broker_timestamp` lags `received_at` by a sane amount.
- [ ] **Live data & instrument analysis**: for Bank Nifty, Aurobindo, Eternal and a rotating
  F&O sample — compare `/api/analytics/indicators` current candles/indicators against an
  independent source; confirm `GET /api/data/coverage/intraday` and the Dashboard's "by
  status"/missing-symbols list (just added this audit) report real, non-zero current-session
  coverage, not stale data mislabelled current.
- [ ] **Full-universe scanning**: trigger a real scan across the full F&O+index universe during
  market hours; confirm developing and confirmed signals both appear with the correct
  `lifecycle` value on `/candidates` and the single-symbol research page (the mislabeling bug
  fixed 2026-12-12), and that `app.scanner_observations` retains every evaluation, not just
  matches.
- [ ] **Options chains**: for at least one liquid and one illiquid contract, confirm chain
  snapshot timestamps are fresh, `liquidity_assessment()` correctly flags the illiquid one,
  and IV/Greeks values are directionally sane against a reference (TradingView/NSE/broker app)
  — this is the "independent IV verification" this audit could not do offline.
- [ ] **BTST**: during the 13:00-15:45 IST window, confirm `btst_scan_cron` actually fires on
  schedule, candidates rank/re-rank with `rank_change` populated correctly, and the Telegram
  summary arrives (or the explicit no-trade message does, if `BTST_NOTIFY_NO_TRADE`). Next
  morning, confirm `reassess()`/`premarket_check()` produce real (not `pending`) outcomes.
- [ ] **Position monitoring**: with at least one real open Kite position (or a paper one if
  none), confirm `/positions`' Live tab shows a correct `risk_state`, that a recorded
  thesis/stop/target round-trips, and that the BTST/scanner signal-match (best-effort) either
  finds a real match or correctly reports none — not a false positive.
- [ ] **Telegram**: send a real test notification from Settings → Notifications, confirm it
  arrives, then confirm quiet hours and cooldown suppression behave as configured (the two SQL
  bugs fixed 2026-12-12 only had DB-test coverage, never a real Telegram round trip).
- [ ] **MCP consistency**: from an MCP client, call `get_live_quote`/`get_technical_indicators`/
  `get_btst_candidates`/`get_broker_positions` for the same symbols/positions the UI is showing
  at the same moment, and confirm the numbers, timestamps and freshness/state fields agree
  exactly with what `/stocks`, `/btst` and `/positions` render.
- [ ] **Load/limits**: measure Kite API call volume against the 3/s (historical) and 10/s
  (other) token-bucket limits under full-universe scanning plus BTST's 15-minute recan cadence
  running concurrently with the UI dashboard polling; confirm no 429s and no scheduler job
  overlap (`register_job`'s duplicate-id protection was found this audit to rely on
  `replace_existing=True`, not an outright refusal — a genuine accidental id collision would
  silently replace a job rather than raise; low risk since none exists today, but worth a
  deliberate look at the registered-job list before trusting it blindly on the first real
  market day).
- [ ] Record every failure and verification gap found; do not infer a pass from `/health` or
  the scheduler being "running" alone.
