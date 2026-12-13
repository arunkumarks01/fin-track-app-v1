"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronRight, ListFilter, Search, Send, Sparkles } from "lucide-react";
import Link from "next/link";
import { type FormEvent, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { fetchSymbols } from "@/lib/charts";
import {
  formatDecimal,
  formatInt,
  formatIstDate,
  formatIstDateTime,
  formatPct,
  formatRupees,
} from "@/lib/format";
import { useMode } from "@/lib/mode";
import {
  type Candidate,
  type CandidateInstrument,
  type CandidateMode,
  type CandidateReport,
  type CandidateScore,
  askQuestion,
  fetchCandidates,
  fetchExplanation,
} from "@/lib/scoring";

import { SetupChart } from "./setup-chart";
import { TradePlanPanel } from "./trade-plan";
import { UniverseScan } from "./universe-scan";

const STATUS = {
  matched: ["Qualified", "text-gain"],
  developing: ["Developing", "text-warn"],
  no_match: ["No match", "text-muted-foreground"],
  unavailable: ["Data unavailable", "text-warn"],
  disabled: ["Disabled", "text-muted-foreground"],
} as const;

const INSTRUMENTS: Record<CandidateInstrument, string> = {
  underlying: "Stock or index",
  future: "Futures",
  option: "Options",
};

const KIND_LABEL: Record<"equity" | "index", string> = {
  equity: "Stock",
  index: "Index",
};

const VALUE_LABELS: Record<string, string> = {
  close_paisa: "The close",
  prior_252_high_paisa: "the prior 52-week high",
  prior_252_low_paisa: "the prior 52-week low",
  opening_range_high_paisa: "the opening-range high",
  opening_range_low_paisa: "the opening-range low",
  ema_50_paisa: "EMA 50",
  ema_200_paisa: "EMA 200",
  ema_9_paisa: "EMA 9",
  ema_21_paisa: "EMA 21",
  rsi_pct: "RSI",
  vwap_paisa: "session VWAP",
  spread_bps: "The bid–ask spread",
  iv_pct: "Implied volatility",
  oi: "Open interest",
  futures_oi: "Futures open interest",
  futures_volume: "Futures volume",
  days_to_expiry: "Time to expiry",
};

const COMPARISONS: Record<string, string> = {
  ">": "above",
  "<": "below",
  ">=": "at or above",
  "<=": "at or below",
};

const INITIAL = {
  symbol: "NSE:RELIANCE",
  mode: "swing" as CandidateMode,
  instrument: "underlying" as CandidateInstrument,
};

function display(value: number | null, field: string): string {
  if (value === null) return "Unavailable";
  if (field.endsWith("_paisa") && Number.isInteger(value)) return formatRupees(value);
  if (field.endsWith("_pct")) return formatPct(value, 2);
  if (field.endsWith("_bps")) return `${formatDecimal(value)} bps`;
  return formatDecimal(value);
}

function time(value: number, mode: CandidateMode): string {
  return mode === "swing"
    ? formatIstDate(value)
    : formatIstDateTime(new Date(value * 1000).toISOString());
}

function direction(item: Candidate): string {
  return item.direction === "long" ? "Bullish" : "Bearish";
}

function explanation(item: Candidate): string {
  if (item.status === "disabled") return "Short strategies are disabled.";
  if (item.reason) return `${item.reason.replace(/\.$/, "")}.`;
  const rules = item.evidence;
  const current = rules.filter((rule) => !rule.previous);
  const focus = (kind: Candidate["evidence"][number]["result"]) =>
    current.find((rule) => rule.result === kind) ?? rules.find((rule) => rule.result === kind);
  if (item.status === "unavailable") {
    const missing = focus("unavailable");
    return missing
      ? `There’s insufficient data to evaluate this rule: ${missing.label}.`
      : "Required data is unavailable.";
  }
  const key = item.status === "matched" ? focus("pass") : focus("fail");
  if (!key || key.observed === null || key.threshold === null) return item.name;
  const label = VALUE_LABELS[key.field];
  const value = display(key.observed, key.field);
  const boundary = display(key.threshold, key.thresholdField ?? key.field);
  const thresholdLabel = key.thresholdField && VALUE_LABELS[key.thresholdField];
  const relation =
    key.observed > key.threshold ? "above" : key.observed < key.threshold ? "below" : "equal to";
  const tested = thresholdLabel ? `${thresholdLabel} of ${boundary}` : boundary;
  if (label && !key.previous) {
    return `${label} was ${value}, ${relation} ${tested}. ${item.status === "matched" ? "The setup qualified." : `This rule needs it ${COMPARISONS[key.comparator] ?? key.comparator} ${boundary}.`}`;
  }
  return `${key.label} · ${value} against a threshold of ${boundary}. ${item.status === "matched" ? "The setup qualified." : "This rule did not pass."}`;
}

export function CandidateWorkspace() {
  const { isBeginner } = useMode();
  const [symbol, setSymbol] = useState(INITIAL.symbol);
  const [selected, select] = useState(INITIAL);
  const [picked, setPicked] = useState<string | null>(null);
  const [diagnostics, setDiagnostics] = useState(false);
  const panel = useRef<HTMLDivElement>(null);
  const symbols = useQuery({ queryKey: ["symbols"], queryFn: fetchSymbols, staleTime: 300_000 });
  const query = useQuery({
    queryKey: ["candidates", selected],
    queryFn: ({ signal }) =>
      fetchCandidates(selected.symbol, selected.mode, selected.instrument, signal),
    retry: false,
  });

  function change(next: typeof INITIAL) {
    setPicked(null);
    setDiagnostics(false);
    select(next);
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const input = symbol.trim().toUpperCase();
    if (!input) return;
    const normalized = input.includes(":") ? input : `NSE:${input}`;
    if (normalized === selected.symbol) void query.refetch();
    else change({ ...selected, symbol: normalized });
  }

  function inspect(item: Candidate) {
    setPicked(item.id);
    requestAnimationFrame(() => {
      panel.current?.focus({ preventScroll: true });
      panel.current?.scrollIntoView({ block: "nearest" });
    });
  }

  const result = query.data;
  const matches = result?.evaluations.filter((item) => item.lifecycle === "matched") ?? [];
  const developing = result?.evaluations.filter((item) => item.lifecycle === "developing") ?? [];
  const checks =
    result?.evaluations.filter(
      (item) => item.lifecycle !== "matched" && item.lifecycle !== "developing",
    ) ?? [];
  const active =
    result?.evaluations.find((item) => item.id === picked) ?? matches[0] ?? developing[0];
  const field = "h-9 w-full rounded-md border border-border bg-background px-3 text-sm";
  const row = (item: Candidate) => (
    <li key={item.id}>
      <button
        type="button"
        onClick={() => inspect(item)}
        aria-pressed={active?.id === item.id}
        className="flex w-full items-center gap-2 border-l-2 border-transparent px-3 py-2.5 text-left hover:bg-muted/60 aria-pressed:border-primary aria-pressed:bg-primary/8"
      >
        <span className="min-w-0 flex-1">
          <span className="block font-medium">{item.name}</span>
          <span className="mt-0.5 block text-xs text-muted-foreground">
            {direction(item)} ·{" "}
            {item.contract?.type ??
              (selected.instrument === "underlying" && result?.kind
                ? KIND_LABEL[result.kind]
                : INSTRUMENTS[selected.instrument])}
          </span>
        </span>
        {item.lifecycle !== "matched" && (
          <span className={`text-xs ${STATUS[item.lifecycle][1]}`}>
            {STATUS[item.lifecycle][0]}
          </span>
        )}
        <ChevronRight aria-hidden className="size-4 shrink-0 text-muted-foreground" />
      </button>
    </li>
  );

  return (
    <div className="grid items-start gap-5 lg:grid-cols-[15rem_1fr]">
      {/* Left: sticky scan sidebar */}
      <div className="lg:sticky lg:top-[4.5rem]">
        <UniverseScan
          selectedSymbol={selected.symbol}
          onSelect={(sym, mode) => {
            setSymbol(sym);
            change({ symbol: sym, mode, instrument: "underlying" });
          }}
        />
      </div>

      {/* Right: evaluate panel */}
      <div className="min-w-0 space-y-4">
        <div className="flex flex-wrap items-end gap-4 border-b pb-4">
          {result && (
            <div className="flex items-baseline gap-1.5 py-1">
              <span className="text-base font-semibold leading-none">
                {result.symbol.replace(/^.*:/, "")}
              </span>
              <span className="text-xs text-muted-foreground">
                · {result.interval === "D" ? "Daily" : "5-min"} ·{" "}
                {result.latestBar === null ? "No candle" : time(result.latestBar, result.mode)}
              </span>
            </div>
          )}
          <form onSubmit={submit} className="ml-auto flex flex-wrap items-end gap-2">
            <label className="min-w-36 flex-1 text-xs font-medium">
              <span className="mb-1 block">Symbol</span>
              <input
                className={field}
                value={symbol}
                list="candidate-symbols"
                onChange={(e) => setSymbol(e.target.value)}
                required
                maxLength={80}
              />
              <datalist id="candidate-symbols">
                {symbols.data?.map((item) => (
                  <option key={item.symbol} value={item.symbol} />
                ))}
              </datalist>
            </label>
            <label className="text-xs font-medium">
              <span className="mb-1 block">Timeframe</span>
              <select
                className={field}
                value={selected.mode}
                onChange={(e) => change({ ...selected, mode: e.target.value as CandidateMode })}
              >
                <option value="swing">Swing</option>
                <option value="intraday">Intraday</option>
              </select>
            </label>
            <label className="text-xs font-medium">
              <span className="mb-1 block">Instrument</span>
              <select
                className={field}
                value={selected.instrument}
                onChange={(e) =>
                  change({ ...selected, instrument: e.target.value as CandidateInstrument })
                }
              >
                {Object.entries(INSTRUMENTS).map(([key, label]) => (
                  <option key={key} value={key}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <Button type="submit">
              <Search aria-hidden className="size-4" /> Evaluate
            </Button>
          </form>
        </div>
        {query.isFetching && (
          <p role="status" className="text-sm text-muted-foreground">
            Evaluating stored data…
          </p>
        )}
        {query.error && (
          <p role="alert" className="text-sm text-loss">
            {query.error.message}
          </p>
        )}
        {!isBeginner && result && result.score && (matches.length > 0 || result.score.blocked) && (
          <ScoreBreakdown score={result.score} />
        )}
        {result && (
          <section
            aria-label="Candidate evaluation"
            className="overflow-hidden rounded-xl border bg-card"
          >
            {/* Strategy pill row */}
            <div className="flex flex-wrap items-center gap-1.5 border-b px-3 py-2.5">
              {matches.length === 0 && developing.length === 0 && (
                <span className="text-xs text-muted-foreground">No setups qualified</span>
              )}
              {matches.map((item) => {
                const isActive = active?.id === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => inspect(item)}
                    aria-pressed={isActive}
                    className="inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium ring-1 ring-border transition-colors hover:bg-muted aria-pressed:bg-gain/10 aria-pressed:text-gain aria-pressed:ring-gain/30"
                  >
                    <span
                      aria-hidden
                      className={`size-1.5 rounded-full ${isActive ? "bg-gain" : "bg-muted-foreground/50"}`}
                    />
                    {item.name}
                  </button>
                );
              })}
              {developing.map((item) => {
                const isActive = active?.id === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => inspect(item)}
                    aria-pressed={isActive}
                    title="Developing: most but not all conditions are met. Not a confirmed signal."
                    className="inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium ring-1 ring-warn/30 transition-colors hover:bg-warn/10 aria-pressed:bg-warn/15 aria-pressed:text-warn aria-pressed:ring-warn/40"
                  >
                    <span
                      aria-hidden
                      className={`size-1.5 rounded-full ${isActive ? "bg-warn" : "bg-warn/50"}`}
                    />
                    {item.name}
                    <span className="text-[10px] font-normal uppercase text-warn/80">
                      Developing
                    </span>
                  </button>
                );
              })}
              {!isBeginner && checks.length > 0 && (
                <button
                  type="button"
                  aria-expanded={diagnostics}
                  aria-controls="candidate-checks"
                  onClick={() => setDiagnostics(!diagnostics)}
                  className="ml-auto inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs text-muted-foreground ring-1 ring-border hover:bg-muted aria-expanded:bg-muted"
                >
                  <ListFilter aria-hidden className="size-3.5" />
                  Strategy checks · {checks.length}
                </button>
              )}
            </div>

            {/* Checks list (expandable, pro only) */}
            {!isBeginner && diagnostics && (
              <ul
                id="candidate-checks"
                aria-label="Strategy checks"
                className="divide-y border-b bg-muted/20"
              >
                {checks.map(row)}
              </ul>
            )}

            {/* Full-width detail */}
            <div ref={panel} tabIndex={-1} className="scroll-mt-20 outline-none">
              {active ? (
                <CandidateDetail
                  key={active.id}
                  item={active}
                  report={result}
                  instrument={selected.instrument}
                  isBeginner={isBeginner}
                />
              ) : (
                <div className="px-5 py-6 sm:px-6">
                  <h2 className="text-lg font-semibold">No setups qualified</h2>
                  <p className="mt-2 text-sm text-muted-foreground">
                    Open Strategy checks and select a setup to see the rule values and the evaluated
                    candle.
                  </p>
                  <DataNotes report={result} />
                </div>
              )}
            </div>
          </section>
        )}
      </div>
    </div>
  );
}

function DataNotes({ report }: { report: CandidateReport }) {
  const client = useQueryClient();
  const [token, setToken] = useState("");
  const [pending, setPending] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  async function reviewNews() {
    setPending(true);
    setMessage(null);
    try {
      const query = new URLSearchParams({ symbol: report.symbol });
      const response = await fetch(`/api/scoring/news?${query}`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token.trim()}` },
      });
      if (!response.ok) throw new Error(`News review failed (${response.status}).`);
      const result: unknown = await response.json();
      if (!result || typeof result !== "object" || !("status" in result))
        throw new Error("Invalid news review response.");
      setMessage(result.status === "classified" ? "Review complete." : "News remains unknown.");
      setToken("");
      await client.invalidateQueries({ queryKey: ["candidates"] });
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "News review failed.");
    } finally {
      setPending(false);
    }
  }
  return (
    <details className="mt-4 border-t pt-3 text-xs text-muted-foreground">
      <summary className="cursor-pointer font-medium text-foreground">Evaluation data</summary>
      <div className="mt-2 space-y-1">
        <p>
          {report.source} · Evaluated {formatIstDateTime(report.asOf)}
        </p>
        <div className="flex flex-wrap items-end gap-2 pt-1">
          <label className="grid gap-1">
            Admin API token
            <input
              type="password"
              autoComplete="off"
              value={token}
              onChange={(e) => setToken(e.target.value)}
              className="h-8 rounded-md border bg-background px-2"
            />
          </label>
          <Button
            size="sm"
            variant="outline"
            disabled={!token.trim() || pending}
            onClick={() => void reviewNews()}
          >
            {pending ? "Reviewing…" : "Review current news"}
          </Button>
        </div>
        {message && <p role="status">{message}</p>}
        {report.dataStatus !== "ok" && (
          <p>
            Data status · {report.dataStatus.replaceAll("_", " ")}
            {report.benchmarkSession ? ` · Benchmark session ${report.benchmarkSession}` : ""}
          </p>
        )}
        <p>
          News · {report.news.status === "unknown" ? "Unknown · " : ""}
          {report.news.message}
          {report.news.material && " · Material event flagged"}
        </p>
        {report.news.sources.length > 0 && (
          <ul className="list-inside list-disc">
            {report.news.sources.map((source) => (
              <li key={source.link}>
                <a
                  href={source.link}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="underline"
                >
                  {source.title}
                </a>
              </li>
            ))}
          </ul>
        )}
        {report.fundamentals && (
          <p>
            NSE market cap · {display(report.fundamentals.marketCap, "market_cap_paisa")} ·{" "}
            {report.fundamentals.tradeDate}
          </p>
        )}
      </div>
    </details>
  );
}

function ConvictionChip({
  conviction,
  status,
}: {
  conviction: Candidate["conviction"];
  status: Candidate["status"];
}) {
  const isCalibrated = conviction.probability !== null;
  const obs = conviction.observations ?? 0;

  const chip = isCalibrated ? (
    <span className="inline-flex items-center gap-1.5 rounded-md px-2 py-0.5 text-xs font-medium ring-1 bg-gain/10 text-gain ring-gain/30">
      {formatPct(conviction.probability!)} win rate
      <span className="text-gain/70">· {formatInt(obs)} trades</span>
    </span>
  ) : (
    <span className="inline-flex items-center gap-1.5 rounded-md px-2 py-0.5 text-xs font-medium ring-1 bg-muted text-muted-foreground ring-border">
      Uncalibrated
      {status === "matched" && (
        <span className="opacity-60">
          · {formatInt(obs)}/{formatInt(conviction.minimum ?? 0)}
        </span>
      )}
    </span>
  );

  const hasTooltip =
    status === "matched" &&
    (conviction.evaluatedThrough != null || (isCalibrated && conviction.wins != null));

  if (!hasTooltip) return chip;

  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <button type="button" className="cursor-default">
          {chip}
        </button>
      </TooltipTrigger>
      <TooltipContent side="left" className="max-w-56 space-y-1 text-xs">
        {isCalibrated && conviction.wins != null && (
          <p>
            <strong>{conviction.wins}</strong> wins · <strong>{obs - conviction.wins}</strong>{" "}
            losses
          </p>
        )}
        {conviction.evaluatedThrough && (
          <p className="text-muted-foreground">
            Through {formatIstDateTime(conviction.evaluatedThrough)}
          </p>
        )}
        {!isCalibrated && (
          <p className="text-muted-foreground">Run backtests to build calibration data</p>
        )}
      </TooltipContent>
    </Tooltip>
  );
}

const SUGGESTED_QUESTIONS = [
  "What does the stop-loss mean here?",
  "How much could I lose in ₹?",
  "When would this setup fail?",
  "Why does this qualify today?",
];

function ExplainPanel({
  symbol,
  strategyId,
  mode,
  instrument,
  riskRupees,
  autoLoad = false,
}: {
  symbol: string;
  strategyId: string;
  mode: CandidateMode;
  instrument: CandidateInstrument;
  riskRupees: number | null;
  autoLoad?: boolean;
}) {
  const [requested, setRequested] = useState(autoLoad);
  const [question, setQuestion] = useState("");
  const [answers, setAnswers] = useState<{ q: string; a: string }[]>([]);
  const inputRef = useRef<HTMLInputElement>(null);

  const { data: explanation, isFetching } = useQuery({
    queryKey: ["explain", symbol, strategyId, mode, instrument],
    queryFn: ({ signal }) => fetchExplanation(symbol, strategyId, mode, instrument, signal),
    enabled: requested,
    staleTime: 4 * 60 * 60 * 1000,
    retry: false,
  });

  const askMutation = useMutation({
    mutationFn: ({ q }: { q: string }) => askQuestion(symbol, strategyId, mode, instrument, q),
    onSuccess: (answer, { q }) => {
      if (answer) setAnswers((prev) => [...prev, { q, a: answer }]);
      setQuestion("");
    },
  });

  function submitQuestion(q: string) {
    const trimmed = q.trim();
    if (!trimmed || askMutation.isPending) return;
    askMutation.mutate({ q: trimmed });
  }

  if (!requested) {
    return (
      <button
        type="button"
        onClick={() => setRequested(true)}
        className="flex w-full items-center gap-2 rounded-xl border border-primary/20 bg-primary/5 px-4 py-3 text-sm font-medium text-primary transition-colors hover:bg-primary/10"
      >
        <Sparkles aria-hidden className="size-4 shrink-0" />
        <span>Why this trade? — Ask the mentor</span>
      </button>
    );
  }

  if (isFetching) {
    return (
      <div className="flex items-center gap-2 rounded-xl border border-primary/20 bg-primary/5 px-4 py-3 text-sm text-muted-foreground">
        <Sparkles aria-hidden className="size-4 shrink-0 animate-pulse text-primary" />
        Generating explanation…
      </div>
    );
  }

  if (!explanation) return null;

  return (
    <section
      aria-label="Trade mentor"
      className="overflow-hidden rounded-xl border border-primary/20 bg-primary/5"
    >
      {/* Header */}
      <div className="flex items-center gap-2 border-b border-primary/15 px-4 py-2.5">
        <Sparkles aria-hidden className="size-4 text-primary" />
        <span className="text-xs font-semibold text-primary">Trade mentor</span>
        {riskRupees !== null && (
          <span className="ml-auto rounded bg-loss/15 px-2 py-0.5 text-xs font-medium text-loss">
            Max stop risk ₹
            {(riskRupees / 100).toLocaleString("en-IN", { maximumFractionDigits: 0 })}
          </span>
        )}
      </div>

      {/* Explanation */}
      <div className="px-4 py-3">
        <p className="text-sm leading-relaxed">{explanation}</p>
      </div>

      {/* Q&A thread */}
      {answers.length > 0 && (
        <div className="space-y-3 border-t border-primary/15 px-4 py-3">
          {answers.map(({ q, a }, i) => (
            <div key={i} className="space-y-1.5">
              <p className="text-xs font-medium text-muted-foreground">Q: {q}</p>
              <p className="text-sm leading-relaxed">{a}</p>
            </div>
          ))}
        </div>
      )}

      {/* Suggested chips + input */}
      <div className="border-t border-primary/15 px-4 py-3 space-y-2">
        <div className="flex flex-wrap gap-1.5">
          {SUGGESTED_QUESTIONS.map((sq) => (
            <button
              key={sq}
              type="button"
              disabled={askMutation.isPending}
              onClick={() => submitQuestion(sq)}
              className="rounded-full border border-primary/25 px-2.5 py-1 text-xs text-muted-foreground transition-colors hover:border-primary/50 hover:text-foreground disabled:opacity-40"
            >
              {sq}
            </button>
          ))}
        </div>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            submitQuestion(question);
          }}
          className="flex gap-2"
        >
          <input
            ref={inputRef}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            maxLength={300}
            placeholder="Ask anything about this setup…"
            disabled={askMutation.isPending}
            className="h-8 min-w-0 flex-1 rounded-md border border-input bg-background px-3 text-sm placeholder:text-muted-foreground focus-visible:outline-ring disabled:opacity-50"
          />
          <Button
            type="submit"
            size="sm"
            variant="outline"
            disabled={!question.trim() || askMutation.isPending}
          >
            {askMutation.isPending ? (
              <span className="animate-pulse">…</span>
            ) : (
              <Send aria-hidden className="size-3.5" />
            )}
            <span className="sr-only">Ask</span>
          </Button>
        </form>
      </div>
    </section>
  );
}

const REGIME_COLORS: Record<string, string> = {
  bull: "bg-gain/15 text-gain ring-gain/30",
  neutral: "bg-muted text-muted-foreground ring-border",
  caution: "bg-warn/15 text-warn ring-warn/30",
  bear: "bg-loss/15 text-loss ring-loss/30",
};

const SETUP_COLORS: Record<string, string> = {
  BREAKOUT: "bg-primary/10 text-primary ring-primary/30",
  PULLBACK: "bg-primary/10 text-primary ring-primary/30",
  NONE: "bg-muted text-muted-foreground ring-border",
};

function ScoreBreakdown({ score }: { score: CandidateScore | null }) {
  if (!score) return null;
  const pct = score.blocked ? 0 : Math.round((score.total / score.maxTotal) * 100);
  const totalColor = score.blocked
    ? "text-loss"
    : pct >= 60
      ? "text-gain"
      : pct >= 35
        ? "text-warn"
        : "text-foreground";

  return (
    <section aria-label="Candidate score" className="rounded-xl border bg-card">
      {/* Header: total + regime + setup type */}
      <div className="flex flex-wrap items-center gap-3 border-b px-4 py-3">
        <span className="text-sm font-semibold">Pipeline Score</span>
        <div className="flex items-baseline gap-1.5">
          <span className={`text-2xl font-bold tabular-nums ${totalColor}`}>{score.total}</span>
          <span className="text-xs text-muted-foreground">/ {score.maxTotal}</span>
        </div>
        <div className="ml-auto flex flex-wrap gap-1.5">
          {score.regimeLabel && (
            <span
              className={`rounded px-2 py-0.5 text-xs font-medium ring-1 ${REGIME_COLORS[score.regimeLabel] ?? REGIME_COLORS.neutral}`}
            >
              {score.regimeLabel}
            </span>
          )}
          {score.setupType && score.setupType !== "NONE" && (
            <span
              className={`rounded px-2 py-0.5 text-xs font-medium ring-1 ${SETUP_COLORS[score.setupType] ?? SETUP_COLORS.NONE}`}
            >
              {score.setupType}
            </span>
          )}
        </div>
      </div>

      {/* Block reasons */}
      {score.blocked && score.blockReasons.length > 0 && (
        <div className="border-b bg-loss/5 px-4 py-2.5">
          <p className="text-xs font-medium text-loss">Gates failed — score zeroed</p>
          <ul className="mt-1 space-y-0.5">
            {score.blockReasons.map((reason) => (
              <li key={reason} className="text-xs text-loss/80">
                ▸ {reason}
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* Stage rows */}
      <div className="divide-y">
        {score.stages.map((stage) => {
          const fill = stage.blocked
            ? 0
            : Math.max(0, Math.round((Math.max(0, stage.points) / stage.maxPoints) * 100));
          const pointColor = stage.blocked
            ? "text-loss"
            : stage.points > 0
              ? "text-gain"
              : stage.points < 0
                ? "text-loss"
                : "text-muted-foreground";
          return (
            <div
              key={stage.name}
              className={`flex items-start gap-3 px-4 py-2.5 ${stage.blocked ? "bg-loss/5" : ""}`}
            >
              <div className="min-w-0 flex-1">
                <p className="text-xs font-medium">
                  {stage.label}
                  {stage.blocked && (
                    <span className="ml-2 rounded bg-loss/15 px-1.5 py-0.5 text-xs text-loss">
                      blocked
                    </span>
                  )}
                </p>
                {!stage.blocked && (
                  <div className="mt-1 h-1 w-full overflow-hidden rounded-full bg-muted">
                    <div
                      className={`h-full rounded-full transition-all ${
                        fill >= 60 ? "bg-gain" : fill >= 35 ? "bg-warn" : "bg-primary/50"
                      }`}
                      style={{ width: `${fill}%` }}
                    />
                  </div>
                )}
                <p className="mt-1 text-xs text-muted-foreground">{stage.detail}</p>
              </div>
              <span className={`shrink-0 text-sm font-semibold tabular-nums ${pointColor}`}>
                {stage.blocked ? "—" : stage.points > 0 ? `+${stage.points}` : stage.points}
                {!stage.blocked && (
                  <span className="ml-1 text-xs font-normal text-muted-foreground">
                    / {stage.maxPoints}
                  </span>
                )}
              </span>
            </div>
          );
        })}
      </div>
    </section>
  );
}

function CandidateDetail({
  item,
  report,
  instrument,
  isBeginner,
}: {
  item: Candidate;
  report: CandidateReport;
  instrument: CandidateInstrument;
  isBeginner: boolean;
}) {
  const [status, statusColor] = STATUS[item.lifecycle];
  const { conviction, contract } = item;
  return (
    <div className="space-y-5 p-4 sm:p-5">
      <header>
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <p className={`text-xs font-semibold ${statusColor}`}>{status}</p>
            <h2 className="mt-1 text-xl font-semibold tracking-tight">{item.name}</h2>
            <p className="mt-1 text-xs text-muted-foreground">
              {report.symbol} · {direction(item)}
            </p>
          </div>
          {!isBeginner && <ConvictionChip conviction={conviction} status={item.status} />}
        </div>
        <p className="mt-3 text-sm leading-relaxed">{explanation(item)}</p>
        {item.invalidation && (
          <p className="mt-2 text-sm text-muted-foreground">
            <strong className="text-foreground">Invalidation</strong> · {item.invalidation}
          </p>
        )}
      </header>
      {item.status === "matched" && (
        <ExplainPanel
          symbol={report.symbol}
          strategyId={item.id}
          mode={report.mode}
          instrument={instrument}
          riskRupees={item.tradePlan?.risk ?? null}
          autoLoad={isBeginner}
        />
      )}
      {item.status === "matched" && <TradePlanPanel plan={item.tradePlan} />}
      {item.status === "matched" && item.tradePlan?.status === "draft" && !item.contract && (
        <Button asChild size="sm" variant="outline">
          <Link href={`/paper?symbol=${encodeURIComponent(report.symbol)}`}>
            Open paper workspace
          </Link>
        </Button>
      )}
      <SetupChart item={item} report={report} />
      {!isBeginner && contract && (
        <section aria-label="Contract details" className="border-t pt-3">
          <h3 className="text-sm font-semibold">Contract details</h3>
          <p className="mt-1 text-sm">
            {contract.type} · Expiry {contract.expiry}
            {contract.strike !== null && ` · Strike ${formatRupees(contract.strike)}`}
            {contract.bid !== null &&
              contract.ask !== null &&
              ` · Bid ${formatRupees(contract.bid)} / ask ${formatRupees(contract.ask)}`}
            {contract.close !== null && ` · Close ${formatRupees(contract.close)}`}
            {contract.oi !== null && ` · OI ${formatInt(contract.oi)}`}
            {contract.iv !== null && ` · IV ${formatPct(contract.iv, 2)}`}
          </p>
          {(contract.snapshotAt || contract.tradeDate) && (
            <p className="mt-1 text-xs text-muted-foreground">
              {contract.snapshotAt
                ? `Captured ${formatIstDateTime(contract.snapshotAt)}`
                : `NSE session ${contract.tradeDate}`}
            </p>
          )}
        </section>
      )}
      {!isBeginner && (
        <details className="border-t pt-3">
          <summary className="cursor-pointer text-sm font-semibold">
            Rule evidence{" "}
            <span className="font-normal text-muted-foreground">· {item.evidence.length}</span>
          </summary>
          <div className="mt-2 overflow-x-auto">
            <table className="w-full min-w-[25rem] text-left text-xs">
              <thead className="text-muted-foreground">
                <tr>
                  <th className="p-2">Rule</th>
                  <th className="p-2">Observed</th>
                  <th className="p-2">Required</th>
                  <th className="p-2">Result</th>
                </tr>
              </thead>
              <tbody>
                {item.evidence.map((e, index) => (
                  <tr key={`${e.field}-${index}`} className="border-t">
                    <td className="p-2">
                      {e.label}
                      {e.previous && report.previousBar !== null && (
                        <span className="block text-muted-foreground">
                          {time(report.previousBar, report.mode)}
                        </span>
                      )}
                    </td>
                    <td className="p-2 tabular-nums">{display(e.observed, e.field)}</td>
                    <td className="p-2 tabular-nums">
                      {e.comparator} {display(e.threshold, e.thresholdField ?? e.field)}
                    </td>
                    <td
                      className={`p-2 ${e.result === "pass" ? "text-gain" : e.result === "unavailable" ? "text-warn" : "text-muted-foreground"}`}
                    >
                      {e.result === "pass" ? "Pass" : e.result === "fail" ? "Fail" : "Unavailable"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
      {!isBeginner && <DataNotes report={report} />}
    </div>
  );
}
