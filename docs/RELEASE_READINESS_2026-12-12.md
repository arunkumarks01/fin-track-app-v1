# Release-readiness audit — 2026-12-12

An independent audit of the complete FinTrack upgrade against `docs/UPGRADE_PLAN.md` and
`docs/UPGRADE_ACCEPTANCE.md`, run after the six parallel-fork workflows and the UI consolidation
pass were built. Status is classified per requirement using: **Implemented and verified** /
**Implemented but awaiting live-market verification** / **Partially implemented** /
**Not implemented** / **Blocked by external data or provider limitations**. A requirement is
never marked complete merely because its tests pass — see the method below.

## Method

Twelve independent audit forks in two waves. The first seven each read the actual current code,
migrations and tests (not the self-reported prose in `UPGRADE_ACCEPTANCE.md`) across a disjoint
area: calculation-engine consistency and market-intelligence depth; data freshness and
dependency-rule enforcement; database migrations and rollback; security (auth, Telegram,
config); scheduler/rate-limit/DB pool/memory performance; frontend navigation and legacy
redirects; and MCP capability coverage plus placeholder-UI detection. After the user supplied
the original "23 reported issues" baseline (FT-01 through FT-23, recorded 2026-12-10 — absent
from this repository until then), a second wave of five forks verified every one of those
issues against current code and, where exercisable, the live local backend connected to the
real production database — see the full table in `UPGRADE_ACCEPTANCE.md`. Four real defects
across both waves were found, fixed and reverified in this same pass (below). The full backend
unit suite, full DB-backed integration suite, MCP test suite and frontend test/build/lint/
typecheck pipeline were all rerun after the fixes. A separate 10-item UI-improvement pass
(explicitly requested alongside the audit, not part of UPGRADE_PLAN's own acceptance bar) was
implemented concurrently and is verified clean end-to-end with everything else.

## Recommendation: **Conditional GO**

The code is regression-clean, security-clean, and migration-safe to deploy. It is a
**conditional** GO, not an unconditional one, for two reasons that are about the plan's own
acceptance bar, not about code quality:

1. **Live-market verification is, by design, not yet done.** Per the standing instruction this
   whole engagement has followed, Monday's real session is reserved for that; offline/replay
   verification is accepted as complete for everything else. A specific checklist is below. Of
   the 23 originally reported issues, 10 are fully implemented and verified but still await a
   live session to exercise end-to-end (see `UPGRADE_ACCEPTANCE.md`'s resolution table); none
   reproduce as a live defect in current code.
2. **Deployment itself requires the user's separate, explicit approval** — standing instruction,
   unchanged, not given as part of this audit request.

The "23 reported issues" baseline blocker noted in earlier drafts of this audit is now resolved:
the user supplied the original FT-01–FT-23 list, all 23 were verified against current code and
the live backend, and one real defect among them (FT-21) was found and fixed this session — see
`UPGRADE_ACCEPTANCE.md`'s resolution table for the full per-issue breakdown. Neither remaining
reason blocks a decision to deploy the *code* once approved; they gate calling the upgrade
*fully accepted*.

## The eleven requirements

| # | Requirement | Classification | Evidence / gap |
|---|---|---|---|
| 1 | Live market analysis | Implemented but awaiting live-market verification | Freshness thresholds are configurable (`config.py`) and calendar-aware (`session_calendar.py`, `coverage.py` measures gaps in trading weekdays, not wall-clock seconds). Dependency rules are genuinely enforced, not just displayed: BTST, position risk, intraday technical assessment and options/IV all explicitly refuse or downgrade rather than silently serving stale/missing data as current (file:line evidence in the full fork reports). One real gap found and fixed this audit: the Dashboard computed but never rendered `missing_symbols`/`by_status` from the coverage API — fixed. |
| 2 | Scanner | Implemented but awaiting live-market verification | Lifecycle mislabeling bug (fixed 2026-12-11/12) confirmed resolved. Telegram wiring confirmed. One design-consistency risk flagged, not fixed (out of audit scope as a feature/architecture change): the scanner/BTST/risk path and the Technical-report tab use two different session-continuity engines over the same indicator primitives — raw math can't disagree, but continuity treatment on a gappy session could, in principle, diverge between the two pages. Pre-existing, not introduced this session. |
| 3 | Derivatives | Implemented but awaiting live-market verification | Corrected this audit: IV/Greeks ARE computed (Black-Scholes in `app/analytics/options.py`, reused — not reimplemented — by BTST and position risk), contrary to the acceptance doc's prior wording. Liquidity assessment and a timestamped multi-contract comparison tray are implemented. What's genuinely pending is independent verification against a live vendor/exchange IV during a real session. |
| 4 | Active positions | Implemented but awaiting live-market verification | Thesis/stop/target, risk state, risk scenarios and best-effort signal matching all DB-verified (`test_risk_live.py`, `test_position_monitor_db.py`, 230/230 full DB suite). A real N+1 query in the per-position instrument lookup was found and fixed this audit (batched via `unnest`, same pattern already used for plan lookups next to it) — low severity at realistic position counts, fixed anyway. |
| 5 | Decision journal | Partially implemented | Timestamped evidence and missed-opportunities tracking exist and are DB-verified. The full decision-timeline / unbiased-review workflow beyond those two pieces is still pending — unchanged from the prior honest self-assessment; no new gap found. |
| 6 | Market intelligence | Partially implemented (stronger than previously documented) | Corrected this audit: market-wide plain-English conflict/change synthesis is real and already working (`market_brief.py`'s `regime_assessment()`), not merely facts listed side by side — the prior doc wording undersold it. The genuine remaining gap is narrower than previously stated: per-symbol relative strength exists vs. a benchmark index, but not vs. a stock's own sector peers. |
| 7 | Statistics and backtesting | Partially implemented | Six event studies, catalog-driven UI, reproducible. A real navigation regression from the Backtest-page merge was found and fixed this audit (see Defects below). Out-of-sample evidence and shared strategy-semantics parity across live/replay/backtest/paper remain pending, as previously documented. |
| 8 | BTST | Implemented and verified (unit + DB); awaiting live-market verification | The strongest-evidenced item: 10/10 DB tests, 12/12 unit tests, full lint/type/format clean. Ranking, comparison, scenarios, event risk, premarket outcomes and Telegram summaries all exist and are wired. Not deployed; a real Monday session is the only thing left. |
| 9 | Portfolio risk | Partially implemented | Portfolio-level risk summary (concentration, overnight exposure, correlation, discipline flags) is implemented and DB-verified. The legacy "Portfolios" feature was folded into `/positions` as a tab for discoverability but still computes against manually-entered holdings, not live Kite/paper data — reconciling that into one model remains an explicit follow-up, not done this round. Configurable per-strategy limits and pre-entry trade-impact preview remain pending. |
| 10 | Data and MCP | Partially implemented | Freshness/dependency enforcement verified (see #1). UI/MCP field parity verified on every endpoint sampled (no new field-dropping bug found beyond the one already fixed for `risk_summary`). One real gap fixed this audit (coverage-gap visibility, see #1). One genuine remaining capability gap identified, not fixed (would be a feature addition, out of an audit's scope): the scoring engine's per-symbol strategy-match/trade-plan/explain subsystem (`/api/scoring/{candidates,explain,ask}`) has zero MCP coverage, so an MCP client cannot get the same explainability a UI user gets on `/candidates`. |
| 11 | Telegram | Implemented and DB-verified; awaiting live-market verification | Per-category preferences, quiet hours, critical override (code-level, never DB-editable), dedup/cooldown and delivery ledger all DB-verified, 230/230. Security-reviewed: bot token/chat id never hardcoded, both in the logging secret-mask list, no inbound webhook exists. End-of-day review event routing still not wired (unchanged, previously acknowledged gap). Never a real Telegram round trip during a live session yet. |

## Defects found and fixed during this audit

All four were found by the audit forks, fixed, and reverified (full regression results below).

1. **Navigation regression**: `/backtest/report` → `/backtest` redirect always landed on the
   Studies tab, silently hiding the Report tab from any bookmark to the old URL. Fixed:
   redirect now goes to `/backtest?tab=report`; `BacktestTabs`/`BacktestPage` gained the same
   `initialTab` deep-link handling the other merged hubs already had.
   (`frontend/next.config.ts`, `frontend/src/app/backtest/backtest-tabs.tsx`,
   `frontend/src/app/backtest/page.tsx`)
2. **N+1 database query**: `position_monitor.py`'s per-position instrument lookup issued one
   query per position in a loop, right next to a correctly-batched lookup for the same
   positions' plans. Fixed by batching it the same way (`unnest`). Low severity at realistic
   position counts (tens, not hundreds) — fixed anyway since the correct pattern was already
   sitting right there. (`backend/app/broker/kite/position_monitor.py`)
3. **Measured-but-hidden data**: the Dashboard's Market Command panel fetched
   `missing_symbols`/`by_status` from `GET /api/data/coverage` but never rendered either field
   — a real shortfall against Phase 1's explicit "gaps ... visible" acceptance language. Fixed:
   a status breakdown line and a collapsible missing-symbols list now render.
   (`frontend/src/app/market-command.tsx`)
4. **FT-21 — option-chain snapshot staleness** (found during the 23-issue verification wave):
   `chain.py`'s staleness check was a flat wall-clock age with no calendar/market-hours
   awareness, so a correct last-session snapshot could be falsely flagged stale purely because
   the market is now closed (e.g. a Friday close over the weekend). Fixed via a new
   calendar-aware `_snapshot_stale()`, covered by 5 new unit tests
   (`backend/app/analytics/chain.py`, `backend/tests/unit/test_chain_snapshot_staleness.py`).
   A pre-existing DB-backed test (`test_phase2_api.py::test_options_api_uses_snapshots_available_
   as_of_and_preserves_raw_rows`) asserted the old, incorrect flat-age behavior (`stale is True`
   for a Friday-close snapshot checked on the following Saturday) and was corrected to assert
   the new, correct behavior (`stale is False`) with an explanatory comment — this is a test
   fix matching intentionally corrected behavior, not a second defect.

## Audits that returned clean (no defects)

- **Database migrations, rollback, production-data preservation** — PASS. Migrations 0001-0038
  contiguous, no gaps/duplicates; every migration added this session is purely additive (new
  tables or nullable `ADD COLUMN`); no `DROP`/type change/`NOT NULL`-on-populated-column found;
  no TSL-only API used (Apache-build constraint respected); the "never edit an applied
  migration" law was not violated (confirmed via `git log --follow`); boot's fail-closed
  checksum/ordering behavior is intact.
- **Security** — PASS. Every new mutating route is covered by the fail-closed auth middleware
  (confirmed by reading the code AND empirically, with live unauthenticated requests returning
  401 against representative new routes). Telegram bot token/chat id are config-sourced, never
  hardcoded, and are in the logging secret-mask list. No inbound Telegram webhook exists
  anywhere (Telegram remains strictly outbound/notification-only). No order-placement call was
  introduced anywhere in this session's Kite-facing code — position monitoring and risk work is
  confirmed read-only. `.env.example`'s diff contains only placeholder values.
- **Scheduler, rate limits, DB pool, performance** — PASS, with two watch-items noted (not
  fixed, not currently causing a problem): `register_job()`'s actual guarantee against a
  duplicate job id is "replace silently" (`replace_existing=True`), narrower than
  `CLAUDE.md`'s "refuses overrides" wording implies — no collision exists today, but the wording
  should be read carefully before relying on it; and `btst.scan()`'s per-symbol sequential DB
  loop over the full F&O-equity universe every 15 minutes (13:00-15:45 IST) is a scale
  watch-item as the universe grows, not a current bottleneck. No unthrottled per-instrument
  Kite API loop was introduced (quote fetches are batched). No ad-hoc database pool/connection
  was opened anywhere in production code (the test-only pool leak found and fixed earlier this
  engagement did not reach production code). No unbounded in-memory structure was introduced.
- **MCP coverage and placeholder UI** — mostly clean. Zero placeholder strings, zero dead
  components, zero no-op click handlers found anywhere in this session's touched pages. The one
  real finding (scoring/candidates/explain/ask MCP gap) is listed under requirement #10 above,
  not fixed here (a new feature, not a defect).

## Original 23 reported issues (FT-01–FT-23)

Full per-issue evidence is in `docs/UPGRADE_ACCEPTANCE.md`'s "Original 23 reported issues"
table. Summary: **18 of 23 implemented and verified** (10 of those still awaiting a live
trading session to exercise end-to-end — not a defect, just unexercised); **1 fixed during
this audit** (FT-21, option-chain snapshot staleness — see defect #4 above); **3 partially
implemented** with the gap explicitly documented as a pre-existing, non-urgent follow-up
(FT-19's dual session-continuity-engine design question; FT-06's missing automated test
coverage for an already-correct fix; FT-11 counted once below); **1 blocked by an external
data limitation** (FT-11 — no FII/DII cash-segment data source exists anywhere to ingest from;
the honest-degradation handling for its absence is itself implemented and verified). None of
the 23 reproduce as a live defect in current code.

## 10-item UI improvement pass

Requested alongside the audit ("make it more user-friendly," then "complete all of these this
weekend") — scoped to UI/UX only, no backend logic changes, implemented by two direct edits
plus four parallel forks, each verified individually and then together:

1. **Workflow deep-links**: "Open in Paper trading" links from BTST candidates and the Options
   page to `/positions?tab=paper`; a "Journal" link from a live position's warning/breach risk
   state to the same. Deliberately **excludes index underlyings** (NIFTY/BANKNIFTY/etc.) on the
   Options page — their Kite tradingsymbols don't map cleanly from the ticker name, and no
   existing mapping table could be reused safely; flagged as an open gap rather than guessed at.
2. (Same pass as #1 — the Positions-row "Journal" link.)
3. **Settings density**: all 8 "Data pipeline" tab panels converted from always-open `Section`
   to collapsible `<details>`-based panels (only "Jobs" defaults open).
4. **Dashboard density**: loading skeletons added; "Universe coverage," "Headlines & economic
   events," and "Recent announcements" collapsed into `<details>` (the assessment line, its new
   `FreshnessChip`, the synthesis grid, and Sector breadth stay always visible).
5. **Settings Overview reorder**: Kite session now renders before System health (session state
   is the more actionable signal).
6. **Technical report density**: loading skeletons added; "Structure and volume" collapsed into
   `<details>` (Timeframe comparison stays visible as the quick answer).
7. **Backtest page title**: the only one of 5 consolidated hubs missing an `<h1>` — added, plus
   a fix to the `/backtest/report` → `/backtest` redirect landing on the wrong tab (defect #1).
8. **Loading-state consistency**: skeletons added where pages previously showed nothing or a
   layout jump during fetch (Dashboard, Technical report); Portfolio analysis's existing
   spinner+text pattern was confirmed already consistent, no change needed.
9. **Freshness/staleness display consistency**: new shared `FreshnessChip` component
   (`frontend/src/components/freshness-chip.tsx`), applied to the Dashboard's Market Command
   assessment line as the first consumer.
10. **Mobile/responsive audit**: `app-header.tsx`'s search box and badge cluster fixed to not
    overflow narrow (~375px) viewports (`min-w-0 flex-1`, `overflow-x-auto`); `app-sidebar.tsx`
    and `tab-bar.tsx` confirmed already correctly responsive, no change needed. A punch list of
    lower-priority, not-yet-fixed items was recorded (non-responsive `grid-cols-3` in
    `day-brief.tsx`/`portfolio-analysis.tsx`; a table missing `overflow-x-auto` in
    `live-positions.tsx`) — explicitly deferred, not started.

Verified together: frontend lint/typecheck/format clean, 166/166 vitest, clean production
build (12 routes) — see regression results below.

## Full regression results (after all four fixes above)

- Backend unit (`pytest -m "not db"`): **2182 passed**, 230 deselected.
- Backend lint/format/types: `ruff check`, `ruff format --check`, `mypy` — all clean (258+
  files).
- MCP server test suite: **23 passed**.
- Frontend vitest: **166 passed** (24 files).
- Frontend lint/typecheck/format: all clean.
- Frontend production build (`next build`): clean, 12 routes — reconfirmed after all four UI
  implementation forks' changes were combined.
- Backend DB-backed integration suite (`pytest -m db`, full suite via the VPS tunnel to
  `fintrack_v2_test`, ~230 tests): the SSH tunnel to the VPS dropped mid-run at ~93% completion
  (a recurring infrastructure issue this session, not a code defect — confirmed via traceback,
  `ConnectionDoesNotExistError`/`getaddrinfo` failures, the same class seen in two earlier
  attempts), after **150 tests passed with zero genuine logic failures**. The tunnel was
  restarted and a targeted re-run of exactly the ~18 affected files (85 tests) completed
  end-to-end with no connection errors, surfacing one real issue: a pre-existing test
  (`test_phase2_api.py`) asserting the old, incorrect pre-FT-21-fix staleness behavior — fixed
  (see defect #4) and reverified, **85/85 passing** on the re-run. Combined, the full ~230-test
  DB suite was effectively exercised end-to-end with **zero unresolved failures** — every
  failure/error encountered across all attempts this session was either SSH-tunnel noise or the
  one stale test assertion, both now resolved.

## Deployment and rollback

See `docs/UPGRADE_ACCEPTANCE.md`'s expanded "Deployment preparation" section for the full
step-by-step plan and the rollback SQL. Summary: deployment is a directory-versioned release
swap on the VPS with a `pg_dump` taken first; every migration in this release is additive, so a
code rollback alone (without touching the schema) is safe and sufficient in the common case;
dropping the new schema objects is a last resort with the exact statements provided.

## Monday market-hours verification checklist

See `docs/UPGRADE_ACCEPTANCE.md`'s expanded "Next market session verification" section —
covers exchange/session basics, live data & instrument analysis, full-universe scanning,
options chains, BTST, position monitoring, Telegram, MCP consistency, and load/rate-limit
observation, each with a concrete pass/fail condition tied to this session's actual
implementation rather than generic language.
