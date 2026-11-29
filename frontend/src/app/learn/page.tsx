"use client";

import {
  BookOpen,
  CheckCircle2,
  ChevronDown,
  GraduationCap,
  Lock,
  Search,
  TrendingUp,
} from "lucide-react";
import { useState } from "react";

// ─── glossary data ─────────────────────────────────────────────────────────────

type Term = {
  term: string;
  category: string;
  short: string;
  explain: string;
  watch: string;
};

const CAT_COLORS: Record<string, { bg: string; text: string; border: string; dot: string }> = {
  Basics: {
    bg: "bg-primary/8",
    text: "text-primary",
    border: "border-primary/20",
    dot: "bg-primary",
  },
  Analysis: {
    bg: "bg-sky-500/8",
    text: "text-sky-400",
    border: "border-sky-500/20",
    dot: "bg-sky-400",
  },
  Risk: {
    bg: "bg-loss/8",
    text: "text-loss",
    border: "border-loss/20",
    dot: "bg-loss",
  },
  Backtest: {
    bg: "bg-warn/8",
    text: "text-warn",
    border: "border-warn/20",
    dot: "bg-warn",
  },
  Options: {
    bg: "bg-violet-500/8",
    text: "text-violet-400",
    border: "border-violet-500/20",
    dot: "bg-violet-400",
  },
  Market: {
    bg: "bg-gain/8",
    text: "text-gain",
    border: "border-gain/20",
    dot: "bg-gain",
  },
};

const GLOSSARY: Term[] = [
  {
    term: "Long",
    category: "Basics",
    short: "Buy expecting the price to rise.",
    explain:
      "You buy shares or a contract now and profit if the price rises before you sell. Your max loss is capped at what you paid.",
    watch: "Every long trade needs a stop-loss. Without one, a falling stock has no floor.",
  },
  {
    term: "Short",
    category: "Basics",
    short: "Sell first, buy back cheaper later.",
    explain:
      "You sell an asset you don't own, hoping to buy it back at a lower price. If the price rises instead, your loss is theoretically unlimited.",
    watch: "Short-selling equities in India requires F&O permissions. A short with no stop is a time bomb.",
  },
  {
    term: "Stop-loss",
    category: "Basics",
    short: "Your exit price if the trade goes wrong.",
    explain:
      "You decide before entering: 'If price reaches ₹X, I exit.' The stop answers 'how much am I willing to lose?' — set it before you enter, not after.",
    watch: "A stop too close gets hit by normal daily noise. Use ATR to size it correctly.",
  },
  {
    term: "Reward to Risk (R:R)",
    category: "Basics",
    short: "Potential gain ÷ potential loss.",
    explain:
      "A 2:1 R:R means you could gain ₹200 for every ₹100 at risk. With 2:1 R:R you only need to be right 34% of the time to break even.",
    watch: "R:R without win rate is meaningless. A 10:1 trade you win 2% of the time loses money.",
  },
  {
    term: "Slippage",
    category: "Basics",
    short: "The gap between expected and actual fill price.",
    explain:
      "You place a buy limit at ₹100 but fill at ₹100.40 — ₹0.40 is slippage. Illiquid stocks and market orders have the most slippage.",
    watch:
      "Backtests ignoring slippage overstate real returns. FinTrack models 0.1% minimum slippage per side.",
  },
  {
    term: "Support",
    category: "Analysis",
    short: "A price floor the market has bounced from before.",
    explain:
      "Support is a level where buying has previously outweighed selling, stopping a decline. It forms at prior lows, moving averages, and high-volume nodes.",
    watch:
      "Support flips to resistance once broken convincingly. The more times it's tested, the stronger the break when it finally gives.",
  },
  {
    term: "Resistance",
    category: "Analysis",
    short: "A price ceiling the market has struggled to break through.",
    explain:
      "Resistance is where sellers have previously overwhelmed buyers. Breaking through resistance on strong volume is a buy signal in a breakout strategy.",
    watch: "A weak breakout on thin volume often reverses. Volume confirms the break.",
  },
  {
    term: "EMA 50 / EMA 200",
    category: "Analysis",
    short: "Smoothed averages that define the trend.",
    explain:
      "EMA 50 tracks the medium-term trend (~10 weeks), EMA 200 the long-term (~9 months). Price above both = uptrend. Price below both = downtrend.",
    watch: "Moving averages lag. They confirm a trend already in progress; they don't predict turns.",
  },
  {
    term: "RSI",
    category: "Analysis",
    short: "Momentum oscillator, 0–100.",
    explain:
      "RSI above 60 = recent buying pressure is strong. Below 40 = selling pressure. It measures the speed of recent moves, not their size.",
    watch: "RSI can stay above 70 for weeks in a strong trend. Never use RSI as a standalone signal.",
  },
  {
    term: "ATR",
    category: "Analysis",
    short: "Average daily price range (high – low).",
    explain:
      "ATR tells you how much a stock typically moves per day. If ATR = ₹30, a stop set ₹5 away will likely be hit on a normal day.",
    watch:
      "FinTrack sizes stops at 1.5× ATR by default so normal daily moves don't trigger your exit.",
  },
  {
    term: "VWAP",
    category: "Analysis",
    short: "Average price weighted by volume throughout the day.",
    explain:
      "Institutions benchmark orders to VWAP. Price above VWAP = buyers in control today. Price reclaiming VWAP from below = shift in momentum.",
    watch: "VWAP resets every session. It is an intraday tool and means nothing on daily charts.",
  },
  {
    term: "Drawdown",
    category: "Risk",
    short: "Peak-to-trough fall in account value.",
    explain:
      "If your account grew to ₹1,20,000 then fell to ₹1,00,000, that's a 16.7% drawdown — even if it later recovered past the peak.",
    watch:
      "Max drawdown in a backtest is usually lower than what you'll face in live trading. Add a buffer before comparing strategies.",
  },
  {
    term: "Win Rate",
    category: "Risk",
    short: "Percentage of trades that were profitable.",
    explain:
      "60% win rate sounds good. But six ₹500 wins and four ₹2,000 losses = net –₹2,000. Win rate without average gain/loss is meaningless.",
    watch: "Always pair win rate with average R:R to get expected value.",
  },
  {
    term: "Expectancy",
    category: "Risk",
    short: "Average profit per trade across the full system.",
    explain:
      "Expectancy = (Win rate × avg win) – (Loss rate × avg loss). A positive expectancy system makes money over many trades even when individual trades lose.",
    watch: "You need 30–50+ trades for a stable expectancy estimate. Fewer trades = mostly luck.",
  },
  {
    term: "Position Sizing",
    category: "Risk",
    short: "How many shares to buy based on your risk budget.",
    explain:
      "Risk 1% of ₹1,00,000 = ₹1,000 per trade. If stop is ₹5 away, buy 200 shares (₹1,000 ÷ ₹5). FinTrack computes this automatically for every paper trade.",
    watch: "Sizing too large means one bad trade can derail your account. Caps exist for a reason.",
  },
  {
    term: "Overfitting",
    category: "Backtest",
    short: "Rules that work on past data but not on new data.",
    explain:
      "If you test 200 variations and pick the best-performing one, you've likely found noise, not signal. It looks great on history and fails in the future.",
    watch:
      "FinTrack separates in-sample development data from out-of-sample test data to catch this.",
  },
  {
    term: "Profit Factor",
    category: "Backtest",
    short: "Total gross profit ÷ total gross loss.",
    explain:
      "PF 1.5 means: for every ₹1.00 lost, the system made ₹1.50. Above 1.0 = net profitable. The forward-test gate requires PF ≥ 1.3.",
    watch: "A high PF on few trades is unreliable. Meaningful above 50+ trades.",
  },
  {
    term: "Walk-forward test",
    category: "Backtest",
    short: "Optimise on one period, test on the next. Repeat.",
    explain:
      "Mimics real life — you only know the past when you trade the future. Each period's optimised rules are tested on data the optimiser never saw.",
    watch:
      "Still not proof of future performance. Market regimes change. Treats it as one strong check, not a guarantee.",
  },
  {
    term: "Call Option",
    category: "Options",
    short: "Right to buy at a fixed price before expiry.",
    explain:
      "You pay premium upfront. If the stock rises above the strike, your call gains intrinsic value. If not, you lose only the premium paid.",
    watch:
      "Options lose time value every day (theta decay). The stock must move enough to overcome this daily erosion.",
  },
  {
    term: "Put Option",
    category: "Options",
    short: "Right to sell at a fixed price before expiry.",
    explain:
      "A put profits when the underlying falls below the strike. Used for directional bearish bets or as portfolio insurance.",
    watch: "Same theta problem as calls. Buying puts for insurance has a real ongoing cost.",
  },
  {
    term: "Implied Volatility (IV)",
    category: "Options",
    short: "Market's expectation of future price swings, priced into options.",
    explain:
      "High IV = options are expensive because big moves are expected. Low IV = cheaper options. IV often spikes before events and collapses after.",
    watch:
      "Buying options when IV is high means overpaying for time value. The move has to exceed what IV already priced in.",
  },
  {
    term: "Open Interest (OI)",
    category: "Options",
    short: "Total outstanding contracts not yet settled.",
    explain:
      "Rising OI + rising price = new money confirming the trend. Falling OI = positions closing. High OI at a strike often acts as a magnet (max pain effect).",
    watch: "OI tells you participation, not direction.",
  },
  {
    term: "NSE / F&O expiry",
    category: "Market",
    short: "Options and futures expire last Thursday of each month.",
    explain:
      "NSE is India's main derivatives exchange. Monthly contracts expire on the last Thursday. Weekly index options (Nifty, BankNifty) expire every Thursday.",
    watch:
      "Expiry week sees elevated volatility and unpredictable moves. FinTrack flags near-expiry positions.",
  },
  {
    term: "Circuit Breaker",
    category: "Market",
    short: "Price band beyond which a stock can't trade in a session.",
    explain:
      "If a stock hits its upper circuit (e.g. +10%), there are no sellers — you can't buy. Lower circuit = no buyers, can't sell. Exit is impossible.",
    watch:
      "Illiquid stocks and smallcaps hit circuits regularly. A backtest ignoring circuits overstates exit liquidity.",
  },
  {
    term: "Lot Size",
    category: "Market",
    short: "Minimum units per F&O contract, set by SEBI.",
    explain:
      "Nifty lot = 75 units. One Nifty contract at ₹24,000 = ₹18,00,000 notional. Margin is a fraction of that — amplifying both gains and losses.",
    watch:
      "Lot sizes change periodically. FinTrack pulls the current lot size from the instruments master on every paper trade.",
  },
];

const ALL_CATEGORIES = ["All", ...Object.keys(CAT_COLORS)];

// ─── strategy data ─────────────────────────────────────────────────────────────

type StrategyData = {
  id: string;
  name: string;
  timeframe: string;
  direction: "Bullish" | "Bearish" | "Neutral";
  tagline: string;
  when: string;
  edge: string;
  entry: string;
  stop: string;
  target: string;
  invalidation: string;
  visual: "breakout" | "pullback" | "orb";
};

const STRATEGIES: StrategyData[] = [
  {
    id: "breakout",
    name: "Swing Breakout",
    timeframe: "2–5 day hold",
    direction: "Bullish",
    tagline: "Price breaks above resistance on volume.",
    when: "After a consolidation base near a known resistance level, with the broader market in an uptrend.",
    edge: "Institutions accumulate in the base. The breakout forces short-sellers to cover, adding momentum that carries prices higher.",
    entry:
      "On the close of the breakout candle, or on the first pullback to the broken level next session.",
    stop: "Below the base of the consolidation (prior support), plus 1× ATR buffer to avoid daily noise.",
    target:
      "The next significant resistance level, or 2–3× the ATR stop distance from entry.",
    invalidation:
      "Price closes back below the breakout level, or volume dries up immediately after the break.",
    visual: "breakout",
  },
  {
    id: "pullback",
    name: "Swing Pullback",
    timeframe: "2–5 day hold",
    direction: "Bullish",
    tagline: "Buy the dip inside an established uptrend.",
    when: "Stock is making higher highs and higher lows. The pullback is shallow and comes to a known support level.",
    edge: "Lower-risk entry than chasing a breakout. You buy where late sellers exit at support — not where the crowd enters at the top.",
    entry:
      "When price shows a stabilisation candle (smaller range, lower volume) at the support — the selling is exhausting.",
    stop: "Below the support level being used, plus 1× ATR buffer.",
    target: "Prior swing high. The move has already been proved by the existing trend.",
    invalidation:
      "Price breaks through the support level with conviction rather than pausing there.",
    visual: "pullback",
  },
  {
    id: "orb",
    name: "Opening Range Breakout",
    timeframe: "Same-session exit",
    direction: "Neutral",
    tagline: "Trade the first directional break of the day.",
    when: "A gap-open or news catalyst pre-open. Best on trending market days, not on flat, rangebound indices.",
    edge: "Institutions reveal their directional intent early. The opening range is price discovery — a clean break shows the winning side.",
    entry: "Break of the first 15-minute high (long) or low (short), confirmed by above-average volume.",
    stop: "The opposite end of the opening range.",
    target: "1× the opening range projected from the breakout point, or the prior day's range.",
    invalidation:
      "Price reverses back into the opening range within the first few candles after the break.",
    visual: "orb",
  },
];

// ─── inline SVG trade diagrams ─────────────────────────────────────────────────

function BreakoutDiagram() {
  return (
    <svg
      viewBox="0 0 280 160"
      className="w-full"
      aria-label="Breakout trade setup diagram"
    >
      {[40, 80, 120].map((y) => (
        <line
          key={y}
          x1="20"
          y1={y}
          x2="260"
          y2={y}
          stroke="currentColor"
          strokeWidth="0.5"
          strokeDasharray="4 4"
          className="text-border/40"
        />
      ))}
      <rect x="20" y="36" width="240" height="8" className="fill-loss/15" />
      <text x="22" y="32" fontSize="9" className="fill-loss/70" fontFamily="sans-serif">
        Resistance
      </text>
      <polyline
        points="20,120 50,115 70,118 90,112 110,116 130,110 150,113 165,108"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        className="text-muted-foreground/60"
      />
      <line
        x1="175"
        y1="108"
        x2="175"
        y2="30"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeDasharray="3 2"
        className="text-muted-foreground/40"
      />
      <rect x="170" y="30" width="10" height="20" className="fill-gain" rx="1" />
      <line x1="175" y1="30" x2="175" y2="22" stroke="currentColor" strokeWidth="1.5" className="text-gain" />
      <line x1="175" y1="50" x2="175" y2="58" stroke="currentColor" strokeWidth="1.5" className="text-gain" />
      <polyline
        points="180,32 200,26 220,20 240,15 260,10"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        className="text-gain"
      />
      <text x="180" y="78" fontSize="9" className="fill-primary" fontFamily="sans-serif">
        Entry
      </text>
      <line
        x1="140"
        y1="118"
        x2="260"
        y2="118"
        stroke="currentColor"
        strokeWidth="1"
        strokeDasharray="4 2"
        className="text-loss/60"
      />
      <text x="22" y="122" fontSize="9" className="fill-loss/70" fontFamily="sans-serif">
        Stop
      </text>
      <line
        x1="140"
        y1="12"
        x2="260"
        y2="12"
        stroke="currentColor"
        strokeWidth="1"
        strokeDasharray="4 2"
        className="text-gain/60"
      />
      <text x="22" y="12" fontSize="9" className="fill-gain/70" fontFamily="sans-serif">
        Target
      </text>
    </svg>
  );
}

function PullbackDiagram() {
  return (
    <svg
      viewBox="0 0 280 160"
      className="w-full"
      aria-label="Pullback trade setup diagram"
    >
      {[40, 80, 120].map((y) => (
        <line
          key={y}
          x1="20"
          y1={y}
          x2="260"
          y2={y}
          stroke="currentColor"
          strokeWidth="0.5"
          strokeDasharray="4 4"
          className="text-border/40"
        />
      ))}
      <polyline
        points="20,130 60,120 100,110 140,100 180,88 220,76 260,65"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeDasharray="6 3"
        className="text-sky-400/60"
      />
      <text x="22" y="140" fontSize="9" className="fill-sky-400/70" fontFamily="sans-serif">
        EMA 50
      </text>
      <polyline
        points="20,140 50,120 80,100 110,80 140,55"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        className="text-gain"
      />
      <polyline
        points="140,55 160,70 175,88 185,100"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        className="text-loss/80"
      />
      <rect x="130" y="96" width="80" height="10" className="fill-gain/10" />
      <line
        x1="20"
        y1="101"
        x2="260"
        y2="101"
        stroke="currentColor"
        strokeWidth="1"
        strokeDasharray="4 2"
        className="text-gain/40"
      />
      <text x="22" y="97" fontSize="9" className="fill-gain/70" fontFamily="sans-serif">
        Support
      </text>
      <circle cx="185" cy="100" r="4" className="fill-primary stroke-background" strokeWidth="1.5" />
      <text x="190" y="104" fontSize="9" className="fill-primary" fontFamily="sans-serif">
        Entry
      </text>
      <polyline
        points="185,100 205,82 230,65 260,48"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        className="text-gain"
      />
      <line
        x1="140"
        y1="118"
        x2="260"
        y2="118"
        stroke="currentColor"
        strokeWidth="1"
        strokeDasharray="4 2"
        className="text-loss/60"
      />
      <text x="22" y="122" fontSize="9" className="fill-loss/70" fontFamily="sans-serif">
        Stop
      </text>
      <line
        x1="140"
        y1="55"
        x2="260"
        y2="55"
        stroke="currentColor"
        strokeWidth="1"
        strokeDasharray="4 2"
        className="text-gain/60"
      />
      <text x="22" y="54" fontSize="9" className="fill-gain/70" fontFamily="sans-serif">
        Target
      </text>
    </svg>
  );
}

function OrbDiagram() {
  return (
    <svg
      viewBox="0 0 280 160"
      className="w-full"
      aria-label="Opening range breakout setup diagram"
    >
      {[40, 80, 120].map((y) => (
        <line
          key={y}
          x1="20"
          y1={y}
          x2="260"
          y2={y}
          stroke="currentColor"
          strokeWidth="0.5"
          strokeDasharray="4 4"
          className="text-border/40"
        />
      ))}
      <rect
        x="20"
        y="70"
        width="80"
        height="40"
        className="fill-warn/10 stroke-warn/40"
        strokeWidth="1"
        strokeDasharray="3 2"
      />
      <text x="22" y="66" fontSize="9" className="fill-warn/80" fontFamily="sans-serif">
        Opening range (09:15–09:30)
      </text>
      <text x="104" y="74" fontSize="8" className="fill-warn/70" fontFamily="sans-serif">
        High
      </text>
      <text x="104" y="114" fontSize="8" className="fill-warn/70" fontFamily="sans-serif">
        Low
      </text>
      <polyline
        points="30,100 45,88 60,100 75,80 90,88"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.5"
        className="text-muted-foreground/60"
      />
      <polyline
        points="100,70 120,58 145,46 170,38 200,26 230,18 260,12"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        className="text-gain"
      />
      <circle cx="100" cy="70" r="4" className="fill-primary stroke-background" strokeWidth="1.5" />
      <text x="105" y="66" fontSize="9" className="fill-primary" fontFamily="sans-serif">
        Entry
      </text>
      <line
        x1="80"
        y1="110"
        x2="260"
        y2="110"
        stroke="currentColor"
        strokeWidth="1"
        strokeDasharray="4 2"
        className="text-loss/60"
      />
      <text x="22" y="140" fontSize="9" className="fill-loss/70" fontFamily="sans-serif">
        Stop = ORB low
      </text>
      <line
        x1="80"
        y1="30"
        x2="260"
        y2="30"
        stroke="currentColor"
        strokeWidth="1"
        strokeDasharray="4 2"
        className="text-gain/60"
      />
      <text x="22" y="30" fontSize="9" className="fill-gain/70" fontFamily="sans-serif">
        Target = 1× ORB projected
      </text>
    </svg>
  );
}

type DiagramKey = "breakout" | "pullback" | "orb";
const DIAGRAMS: Record<DiagramKey, () => React.JSX.Element> = {
  breakout: BreakoutDiagram,
  pullback: PullbackDiagram,
  orb: OrbDiagram,
};

// ─── build path ────────────────────────────────────────────────────────────────

type Phase = {
  n: number;
  title: string;
  desc: string;
  unlocks: string[];
  gate: string;
  done: boolean;
  active: boolean;
};

const PHASES: Phase[] = [
  {
    n: 1,
    title: "Data foundation",
    desc: "Historical candles, NSE archive, tick capture",
    unlocks: ["Charts", "Stock page", "Options chain", "Coverage report"],
    gate: "≥90% daily coverage across universe",
    done: true,
    active: false,
  },
  {
    n: 2,
    title: "Analytics",
    desc: "Indicators, options IV & Greeks from stored data",
    unlocks: ["Analytics endpoint", "Options IV", "RSI · ATR · EMA"],
    gate: "Indicators match reference implementation",
    done: true,
    active: false,
  },
  {
    n: 3,
    title: "Candidate scoring",
    desc: "7-stage pipeline — technicals, fundamentals, news, regime",
    unlocks: ["Candidates page", "Universe scan", "Conviction scoring"],
    gate: "Score reproducible; no phantom signals on bad data",
    done: true,
    active: false,
  },
  {
    n: 4,
    title: "Risk & sizing",
    desc: "ATR stops, resistance targets, lot-aware sizing",
    unlocks: ["Trade plan on each candidate", "Daily-loss circuit breaker"],
    gate: "Sizing reproducible; caps enforced in tests",
    done: true,
    active: false,
  },
  {
    n: 5,
    title: "Paper sandbox",
    desc: "Paper trading with auto-exits, trailing stops, live marks",
    unlocks: ["Paper workspace", "Portfolio P&L", "Forward scanner"],
    gate: "Auto-exits and trailing stops verified end-to-end",
    done: true,
    active: false,
  },
  {
    n: 6,
    title: "Backtest engine",
    desc: "Single-symbol replay with parity to paper fees",
    unlocks: ["Backtest runner", "Equity curve"],
    gate: "Backtest P&L == paper P&L on the same trade and costs",
    done: true,
    active: false,
  },
  {
    n: 7,
    title: "Options multi-leg",
    desc: "Payoff diagrams, 12-strategy catalog",
    unlocks: ["Strategy builder", "Payoff chart", "Multi-leg paper orders"],
    gate: "Unlimited-risk guard verified in realistic mode",
    done: true,
    active: false,
  },
  {
    n: 8,
    title: "Learning layer",
    desc: "Explainer agent, glossary, curriculum, journal",
    unlocks: ["Trade mentor Q&A", "Learn page", "Journal (coming)", "Beginner mode (coming)"],
    gate: "A beginner understands any candidate's why + ₹ risk",
    done: false,
    active: true,
  },
  {
    n: 9,
    title: "Observability & ops",
    desc: "Metrics, dead-man's switch, backups",
    unlocks: ["Health dashboard", "Dead-man's switch", "Backup/restore"],
    gate: "Restore from backup tested; scheduler failure fires alert",
    done: false,
    active: false,
  },
  {
    n: 10,
    title: "Forward-test gate",
    desc: "4–6 weeks of real paper trading in live market",
    unlocks: ["Live pilot eligibility"],
    gate: "≥100 trades · expectancy ≥ +0.25R · drawdown ≤ 12% · 9 criteria pass",
    done: false,
    active: false,
  },
  {
    n: 11,
    title: "Live trading",
    desc: "Real orders via Kite, Telegram confirm on first trade",
    unlocks: ["Real order placement", "Live P&L"],
    gate: "Phase 10 all-pass + live pilot slippage verified",
    done: false,
    active: false,
  },
];

// ─── glossary tab ──────────────────────────────────────────────────────────────

function GlossaryTab() {
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("All");
  const [open, setOpen] = useState<string | null>(null);

  const filtered = GLOSSARY.filter((item) => {
    const matchCat = category === "All" || item.category === category;
    const q = search.toLowerCase();
    return (
      matchCat &&
      (!q ||
        item.term.toLowerCase().includes(q) ||
        item.short.toLowerCase().includes(q))
    );
  });

  const grouped = Object.keys(CAT_COLORS).reduce<Record<string, Term[]>>(
    (acc, cat) => {
      const items = filtered.filter((t) => t.category === cat);
      if (items.length) acc[cat] = items;
      return acc;
    },
    {},
  );

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap gap-2">
        <div className="relative min-w-52 flex-1">
          <Search
            aria-hidden
            className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground"
          />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search 25 terms…"
            className="h-9 w-full rounded-md border border-input bg-background pl-9 pr-3 text-sm placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
          />
        </div>
        <div className="flex flex-wrap gap-1.5">
          {ALL_CATEGORIES.map((cat) => {
            const c = cat === "All" ? null : CAT_COLORS[cat];
            return (
              <button
                key={cat}
                onClick={() => setCategory(cat)}
                className={`rounded-full border px-3 py-1 text-xs font-medium transition-colors ${
                  category === cat
                    ? c
                      ? `${c.bg} ${c.text} ${c.border}`
                      : "bg-primary/10 text-primary border-primary/20"
                    : "border-border text-muted-foreground hover:text-foreground"
                }`}
              >
                {cat}
              </button>
            );
          })}
        </div>
      </div>

      {filtered.length === 0 ? (
        <p className="py-12 text-center text-sm text-muted-foreground">No terms match.</p>
      ) : (
        <div className="space-y-6">
          {Object.entries(grouped).map(([cat, terms]) => {
            const c = CAT_COLORS[cat] ?? CAT_COLORS["Basics"]!;
            return (
              <section key={cat}>
                <div className="mb-2 flex items-center gap-2">
                  <span className={`size-2 rounded-full ${c.dot}`} />
                  <h2
                    className={`text-xs font-semibold uppercase tracking-widest ${c.text}`}
                  >
                    {cat}
                  </h2>
                </div>
                <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                  {terms.map((item) => (
                    <div
                      key={item.term}
                      className={`cursor-pointer overflow-hidden rounded-xl border transition-colors hover:border-opacity-60 ${c.border} bg-card`}
                      onClick={() =>
                        setOpen(open === item.term ? null : item.term)
                      }
                    >
                      <div className="flex items-start justify-between gap-2 p-3">
                        <div className="min-w-0">
                          <p className="font-semibold leading-snug">{item.term}</p>
                          <p className="mt-0.5 text-xs text-muted-foreground leading-relaxed">
                            {item.short}
                          </p>
                        </div>
                        <ChevronDown
                          aria-hidden
                          className={`mt-0.5 size-4 shrink-0 text-muted-foreground transition-transform ${
                            open === item.term ? "rotate-180" : ""
                          }`}
                        />
                      </div>
                      {open === item.term && (
                        <div
                          className={`space-y-2 border-t px-3 py-3 text-sm leading-relaxed ${c.bg}`}
                        >
                          <p>{item.explain}</p>
                          <p className="text-xs text-muted-foreground">
                            <span className="font-semibold text-foreground">
                              Watch:{" "}
                            </span>
                            {item.watch}
                          </p>
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              </section>
            );
          })}
        </div>
      )}
    </div>
  );
}

// ─── strategies tab ────────────────────────────────────────────────────────────

function StrategiesTab() {
  const [active, setActive] = useState(STRATEGIES[0]?.id ?? "breakout");
  const strategy = STRATEGIES.find((s) => s.id === active) ?? STRATEGIES[0]!;
  const Diagram = DIAGRAMS[strategy.visual];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-2">
        {STRATEGIES.map((s) => (
          <button
            key={s.id}
            onClick={() => setActive(s.id)}
            className={`rounded-xl border px-4 py-2 text-sm font-medium transition-colors ${
              active === s.id
                ? "border-primary/30 bg-primary/10 text-primary"
                : "border-border text-muted-foreground hover:text-foreground"
            }`}
          >
            {s.name}
          </button>
        ))}
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        {/* Diagram panel */}
        <div className="rounded-2xl border bg-card p-4">
          <div className="mb-3 flex flex-wrap items-center gap-2">
            <span className="text-xs text-muted-foreground">{strategy.timeframe}</span>
            <span
              className={`text-xs font-semibold ${
                strategy.direction === "Bullish"
                  ? "text-gain"
                  : strategy.direction === "Bearish"
                    ? "text-loss"
                    : "text-muted-foreground"
              }`}
            >
              {strategy.direction === "Bullish"
                ? "▲"
                : strategy.direction === "Bearish"
                  ? "▼"
                  : "↔"}{" "}
              {strategy.direction}
            </span>
          </div>
          <Diagram />
          <div className="mt-3 grid grid-cols-3 gap-2 text-center text-xs">
            <div className="rounded-lg bg-loss/10 py-2">
              <p className="font-semibold text-loss">Stop</p>
              <p className="mt-0.5 text-muted-foreground leading-tight">
                Below base + 1× ATR
              </p>
            </div>
            <div className="rounded-lg bg-primary/10 py-2">
              <p className="font-semibold text-primary">Entry</p>
              <p className="mt-0.5 text-muted-foreground leading-tight">
                On confirmation
              </p>
            </div>
            <div className="rounded-lg bg-gain/10 py-2">
              <p className="font-semibold text-gain">Target</p>
              <p className="mt-0.5 text-muted-foreground leading-tight">
                Next resistance
              </p>
            </div>
          </div>
        </div>

        {/* Detail panel */}
        <div className="space-y-3">
          <div className="rounded-2xl border bg-card p-4">
            <p className="text-xs font-semibold uppercase tracking-widest text-muted-foreground">
              Why it works
            </p>
            <p className="mt-1.5 text-sm leading-relaxed">{strategy.edge}</p>
          </div>
          <div className="rounded-2xl border bg-card p-4">
            <p className="text-xs font-semibold uppercase tracking-widest text-muted-foreground">
              When to look
            </p>
            <p className="mt-1.5 text-sm leading-relaxed">{strategy.when}</p>
          </div>
          <div className="space-y-2.5 rounded-2xl border bg-card p-4 text-sm">
            {[
              { label: "Entry", value: strategy.entry, color: "text-primary" },
              { label: "Stop-loss", value: strategy.stop, color: "text-loss" },
              { label: "Target", value: strategy.target, color: "text-gain" },
            ].map(({ label, value, color }) => (
              <div key={label}>
                <p
                  className={`text-xs font-semibold uppercase tracking-wide ${color}`}
                >
                  {label}
                </p>
                <p className="mt-0.5 text-sm leading-relaxed text-muted-foreground">
                  {value}
                </p>
              </div>
            ))}
          </div>
          <div className="rounded-2xl border border-loss/20 bg-loss/5 p-4">
            <p className="text-xs font-semibold uppercase tracking-widest text-loss">
              Invalidation
            </p>
            <p className="mt-1.5 text-sm leading-relaxed">{strategy.invalidation}</p>
          </div>
        </div>
      </div>
    </div>
  );
}

// ─── build path tab ────────────────────────────────────────────────────────────

function BuildPathTab() {
  const done = PHASES.filter((p) => p.done).length;

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-4 rounded-2xl border bg-card px-5 py-4">
        <div className="min-w-0 flex-1">
          <p className="font-semibold">From data to live trading</p>
          <p className="mt-0.5 text-sm text-muted-foreground">
            Phase 10 forward-test gate is the last lock before real orders.
          </p>
        </div>
        <div className="shrink-0 text-right">
          <p className="text-3xl font-bold tabular-nums text-gain">
            {done}
            <span className="text-base font-normal text-muted-foreground">
              /{PHASES.length}
            </span>
          </p>
          <p className="text-xs text-muted-foreground">phases complete</p>
        </div>
      </div>

      <div className="relative">
        <div
          className="absolute bottom-4 left-5 top-4 w-px bg-border"
          aria-hidden
        />
        <div className="space-y-2">
          {PHASES.map((phase) => (
            <div key={phase.n} className="relative flex gap-4">
              <div
                className={`relative z-10 flex size-10 shrink-0 items-center justify-center rounded-full border-2 text-xs font-bold ${
                  phase.done
                    ? "border-gain bg-gain/15 text-gain"
                    : phase.active
                      ? "border-primary bg-primary/15 text-primary"
                      : "border-border bg-background text-muted-foreground"
                }`}
              >
                {phase.done ? (
                  <CheckCircle2 aria-hidden className="size-5" />
                ) : (
                  phase.n
                )}
              </div>

              <div
                className={`mb-2 flex-1 overflow-hidden rounded-xl border ${
                  phase.done
                    ? "bg-card border-border"
                    : phase.active
                      ? "bg-primary/5 border-primary/30"
                      : "bg-muted/10 border-border opacity-60"
                }`}
              >
                <div className="flex flex-wrap items-start justify-between gap-2 p-3">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold">{phase.title}</span>
                      {phase.done && (
                        <span className="rounded bg-gain/10 px-1.5 py-0.5 text-xs font-medium text-gain">
                          ✓ Done
                        </span>
                      )}
                      {phase.active && (
                        <span className="rounded bg-primary/10 px-1.5 py-0.5 text-xs font-medium text-primary">
                          In progress
                        </span>
                      )}
                      {!phase.done && !phase.active && (
                        <Lock aria-hidden className="size-3 text-muted-foreground" />
                      )}
                    </div>
                    <p className="mt-0.5 text-xs text-muted-foreground">
                      {phase.desc}
                    </p>
                  </div>
                </div>
                <div className="flex flex-wrap gap-1.5 border-t px-3 py-2">
                  {phase.unlocks.map((u) => (
                    <span
                      key={u}
                      className={`rounded-full border px-2.5 py-0.5 text-xs ${
                        phase.done
                          ? "border-gain/20 bg-gain/5 text-gain/80"
                          : phase.active
                            ? "border-primary/20 bg-primary/5 text-primary/80"
                            : "border-border text-muted-foreground"
                      }`}
                    >
                      {u}
                    </span>
                  ))}
                </div>
                <div className="border-t px-3 py-2">
                  <p className="text-xs text-muted-foreground">
                    <span className="font-medium text-foreground">Gate: </span>
                    {phase.gate}
                  </p>
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>

      <div className="rounded-xl border border-warn/20 bg-warn/5 p-4">
        <p className="font-semibold text-warn">Phase 10 is the live-trading gate</p>
        <p className="mt-1 text-sm text-muted-foreground">
          9 criteria must all pass: ≥100 paper trades, expectancy ≥ +0.25R, max drawdown ≤ 12%,
          win rate within ±10pp of backtest, and more. No shortcuts.
        </p>
      </div>
    </div>
  );
}

// ─── page ──────────────────────────────────────────────────────────────────────

type Tab = "glossary" | "strategies" | "path";

const TABS: { id: Tab; label: string; icon: typeof BookOpen; desc: string }[] = [
  {
    id: "glossary",
    label: "Glossary",
    icon: Search,
    desc: "25 terms explained in plain English",
  },
  {
    id: "strategies",
    label: "Strategies",
    icon: TrendingUp,
    desc: "Visual setup breakdowns with diagrams",
  },
  {
    id: "path",
    label: "Build path",
    icon: GraduationCap,
    desc: "Phase roadmap to live trading",
  },
];

export default function LearnPage() {
  const [tab, setTab] = useState<Tab>("glossary");

  return (
    <div className="flex w-full flex-col gap-5 p-4 sm:p-6">
      <header>
        <h1 className="text-2xl font-semibold tracking-tight">Learn</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          Glossary, strategy breakdowns, and the roadmap from paper trading to live.
        </p>
      </header>

      <nav className="grid grid-cols-3 gap-3" aria-label="Learn sections">
        {TABS.map(({ id, label, icon: Icon, desc }) => (
          <button
            key={id}
            onClick={() => setTab(id)}
            className={`rounded-2xl border p-3 text-left transition-colors ${
              tab === id
                ? "border-primary/30 bg-primary/10"
                : "border-border bg-card hover:bg-muted/40"
            }`}
          >
            <div
              className={`flex items-center gap-1.5 text-sm font-semibold ${
                tab === id ? "text-primary" : ""
              }`}
            >
              <Icon aria-hidden className="size-4" />
              {label}
            </div>
            <p className="mt-0.5 text-xs text-muted-foreground">{desc}</p>
          </button>
        ))}
      </nav>

      {tab === "glossary" && <GlossaryTab />}
      {tab === "strategies" && <StrategiesTab />}
      {tab === "path" && <BuildPathTab />}
    </div>
  );
}
