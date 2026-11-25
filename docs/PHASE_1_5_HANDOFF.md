# Phase 1–5 implementation handoff

This is a work queue, not evidence that any phase has passed its exit gate. The governing
requirements and gates remain in BUILD_PLAN.md, DECISIONS.md and TEST_PLAN.md. Reconcile
this list against the current checkout and database before working; do not replace existing
local changes or change applied migrations. Keep `PAPER_MODE=true`. Destructive tests must
use only the dedicated `_test` database; broker and Telegram calls must be mocked.

## Implementation work, in dependency order

1. **Scheduling and service registration.** Capture, chain and scanner services are wired
   in `app/main.py`. Confirm scheduled and manual control, cancellation, restart and failure
   reporting, particularly after a login that occurs after the capture schedule. Named
   weekday defaults fix APScheduler's numeric weekday interpretation; check any local cron
   overrides separately. Scheduled scans default off. Keep cleanup suspended.
2. **Export integrity and live inputs.** `app/data/tick_export.py` still compares only a
   subset of tick fields and can drop a chunk after a concurrent write. Implement a
   full-record, duplicate-sensitive verification, durable file promotion and a database
   concurrency protocol that makes verification and dropping atomic with respect to
   writers. Test corruption of each field, nulls and duplicates, concurrent late writes,
   failures, crash recovery and restart against TimescaleDB. Until then, do not enable
   export-driven deletion. Implement complete, session-anchored live intraday bars from
   verified inputs and exclude partial/stale bars; check timestamps and volume semantics.
3. **Analytics and scanner validation.** Verify calculations with independent golden,
   convergence and real-data fixtures; test quality, freshness, warm-up and causal inputs.
   Validate both scanner paths and deterministic explanations, missing inputs and contract
   selection. Do not claim the Phase 2 or 3 gate is passed without the specified evidence.
4. **Account-aware risk.** `app/risk/report.py` currently passes no portfolio to risk checks.
   Define explicit account selection and load the correct cash, positions, exposure and
   loss state consistently. Apply guardrails to plans and paper submissions, including
   concurrency, lot sizes and unknown/stale inputs. Add database integration tests.
5. **Paper execution.** Existing equity orders have verified stop/target exits, conservative
   trailing stops without look-ahead, dated marks and P&L. Complete and test partial fills,
   derivatives, square-off, approval and restart/idempotency flows. Replace any remaining
   placeholders with executable tests against `_test`; mock all external messaging. Verify
   guardrails, kill switch and a hand-computed P&L example.
6. **Verification and documentation.** Run backend lint, formatting, mypy and full
   unit/integration suite on the test database, plus frontend lint, format, typecheck,
   tests and build. The restored CI workflow still requires an actual GitHub run. Update
   BUILD_PLAN/TEST_PLAN and CHANGELOG with evidence and open issues, not just code presence.

## Live-market acceptance, separate from implementation

After safe offline work passes, authenticate Kite and perform the market-session tick and
option-chain probe, confirm intraday freshness and scanner inputs, validate live option
snapshots and F&O/reference coverage, check storage/retention behavior on a test dataset,
and record measured evidence against each phase gate. Live news and other external feeds
need separate acceptance if enabled. No real broker orders are authorized by this handoff.

## Phase 6 follow-on status

The five daily-long strategies now have a runnable verified-history service and CLI, causal
next-open entries, protective/time exits, conservative trailing-stop support, shared paper
cost functions and persistent audited results. `/api/backtest` and `/backtest` expose actual
run status/results. Existing v1 study specs keep trailing disabled. Entry-day protection and
unclipped adverse market slippage are explicit study assumptions; full paper/scanner parity
is not claimed. Missing sessions, insufficient warm-up and non-dividend corporate actions
fail the run. Open positions remain marked, not forced closed. Dividend income is excluded.

On 2026-11-24 the user requested deletion of the original fixed-percentage results and a
replacement study with richer trade context. Production runs 1–20 and their dependent fills,
equity and metrics were removed; the old comparison JSON and candidate suggestions are
withdrawn. The current API returns no runs. Engine/software tests, verified source data and
applied migration checksums remain unchanged; prior Git commits retain source history.
See `docs/data/phase6_reset_20261124.json` for the exact removal scope.

Confirmed: fixed 10-share entries, no risk-budget sizing, same 2025-01-01–2026-11-20 period
and four symbols initially, historical beta AND price position, market setup, and historical
P/E. The user explicitly wants exact rules agreed before rerunning. BUILD_PLAN.md now contains
a reviewable execution proposal and the required per-session/signal/trade context contract.
The proposed rules are not implemented, approved defaults or evidence of a new result.

Next: agree the exit rules and missing-context policy, verify historical P/E sourcing (not
currently in the schema), then implement versioned plans and immutable context snapshots,
causal/point-in-time tests and UI inspection, and run replacement studies. Keep past-only
availability, fixed quantity, costs and next-session eligibility. Full Phase 6 and live-market
acceptance remain unproven. No new paper or real orders/messages are authorized by this reset.
