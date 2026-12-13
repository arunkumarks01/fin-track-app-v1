# FinTrack — three-phase upgrade

The objective is to improve every trading decision with reliable evidence, clear risk and
feedback on outcomes. Upgrade the existing application and reuse verified components and
historical data. Deliver backend, UI, MCP, Telegram, monitoring and automated checks together
where applicable. Do focused audits alongside implementation; no discovery-only phase.

## Cross-cutting requirements

- One calculation engine serves UI, MCP, scanners, backtests, position monitoring and alerts;
  maintain compatible existing interfaces and prevent regressions.
- Every result identifies source, observation time, coverage, calculation version and
  live/provisional/delayed/stale/unavailable state as applicable. Per-feed freshness thresholds
  are configurable and calendar-aware. Detect gaps, duplicates, invalid OHLC and timestamps;
  reconcile against permitted sources, and attribute fallback providers. Never invent data.
- Dependency rules are capability-specific: no live trade assessment without a fresh price;
  no intraday technical assessment without current candles; no contract suggestion without a
  usable chain; no volatility-dependent option assessment without its inputs. Missing FII/DII
  reduces context; missing announcements flag unverified event risk; insufficient history
  prevents unsupported statistical conclusions.
- Preserve all scanner signals and transitions for research once implemented. Preserve the
  information available at each decision; journal relevant decisions separately. Avoid
  hindsight and selection bias. Scores are not probabilities without validation.
- Telegram is notification-only, with authorised chats, configurable subscriptions and quiet
  hours, critical overrides, deduplication, cooldowns, delivery history, recovery updates and
  a test notification. Decisions and real Kite orders remain under user control.
- Acceptance measures below are targets, not current claims. Set numeric freshness, coverage
  and capacity budgets from market-hours provider and server measurements; document measured
  values and exceptions. Preserve existing data and interfaces during rollout.

## Phase 1 — Reliable Data and Live Market Intelligence

Deliver live quotes, session-aware 1/3/5/15-minute candles and shared indicators across the
F&O universe and relevant indices, prioritising watchlists and open positions under load.
Reconcile historical sessions and current data, recover safely from feed/login failures, and
provide Data Operations with per-instrument coverage, source health, affected analyses, jobs,
storage, recovery and Telegram system alerts. Provide a unified instrument workspace and a
Market Command Centre with plain-English assessment, breadth, volatility, sectors, index
contributions, institutional and global context, announcements and events where available.
Explain changes, conflicting evidence, relative stock/market strength and trading implications;
retain timestamped assessments and give historical context only when supported. Expose the
same task-oriented information through MCP.

Acceptance: representative market-hours checks include Bank Nifty, Aurobindo, Eternal and a
rotating F&O sample. Measured coverage meets the agreed target (initial target 95% current
candles), with gaps and source limits visible. Current completed candles and indicators agree
with independent source evidence within documented tolerances. Disconnect, reauthentication,
recovery and reconciliation are exercised. Dependency rules are respected. UI and MCP agree
on values, source and timestamps; stale and missing feeds are visible and produce appropriate
health alerts. Record the baseline and unresolved historical inconsistencies, including all
23 reported issues, without making their audit a separate release.

## Phase 2 — Complete Trading Decision Workflow

Deliver developing/confirmed intraday and swing scanners, lifecycle and evidence history;
option/futures chains, OI comparison, liquidity, IV/Greeks and contract comparisons; and
dedicated bullish/bearish BTST with cash/options side-by-side, tracking from 13:00, historical
gap and Friday analysis, next-day reassessment, no-trade outcomes and configurable scheduled
alerts. Do not conflate stock-gap statistics with option returns. Monitor Kite and paper
positions separately, showing entry thesis, changes, scenarios, stops, expiry and alerts.
Provide portfolio-wide and strategy-specific configurable risk, daily allowance, capital,
concentration, correlated and overnight exposure, option scenarios, discipline flags, proposed
trade impact and normal/warning/breach states. No automatic real order execution or closure.

Telegram defaults: immediate material open-position changes; developing and confirmed watchlist
signals; explicit-rule high-quality confirmed signals across F&O; consolidated developing
signals outside the watchlist; scheduled universe-wide BTST; immediate risk and critical
system alerts, recovery updates and end-of-day review. Allow configuration by strategy,
portfolio, signal and category; never suppress a new or worsening critical condition.

Acceptance: signal lifecycle and historical evidence are reproducible, stale critical data
withholds only affected outputs, chain comparisons include snapshot times and unavailable
inputs, BTST supports both directions and no-trade, and position/risk scenarios reflect both
strategy and portfolio rules. UI, MCP and alerts agree. Exercise notification delivery,
deduplication, quiet-hour overrides and recovery; show delivery history. All prior gates rerun.

## Phase 3 — Statistical Intelligence, Backtesting and Trading Journal

Provide plain-English research questions translated into reviewable rules; event studies for
RSI, EMA extension, retests, closing momentum and Friday/Monday effects; and strategy
backtesting, replay and paper evaluation using shared versioned rules. Include realistic
execution, fees, slippage, option decay, liquidity and IV where supported by historical data,
sample sizes, distributions, independent evaluation and uncertainty. Record trade plans,
fills, modifications, alerts, outcomes, reasoning, relevant missed opportunities and playbook
lessons. Assess decisions using information available at the time. Measure notification
effectiveness against the retained full signal population, stating selection criteria.

Acceptance: study definitions are inspectable before execution, results are reproducible and
show sample, costs, assumptions and examples; unsupported options studies remain unavailable.
Equivalent inputs produce equivalent strategy outcomes across live, replay, backtest and paper
paths. Journal timelines preserve contemporaneous evidence and distinguish decision quality
from P&L. No score is labelled a probability without validation. UI, MCP, monitoring, Telegram
and previous regression checks remain consistent.

## Delivery discipline

Build and verify complete vertical slices inside each phase; reuse existing components and
avoid unrelated rewrites. At each phase end report implemented functionality, actual checks,
remaining gaps and readiness; proceed automatically unless a genuine external blocker or
significant unresolved architectural decision prevents dependent work.
