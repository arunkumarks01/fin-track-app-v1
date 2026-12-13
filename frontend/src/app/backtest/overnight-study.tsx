"use client";

import { useEffect, useState, type FormEvent } from "react";

import {
  fetchEventStudyCatalog,
  runEventStudy,
  type EventStudyCatalogEntry,
  type EventStudyResult,
} from "@/lib/backtest";

const pct = (value: number | null) => (value === null ? "—" : `${value.toFixed(2)}%`);

/** Every study is a plain-English research question with inspectable parameters — the catalog
 * is read before a single symbol/date range is chosen, per the Phase 3 acceptance criterion
 * that study definitions are reviewable before execution. */
export function EventStudyExplorer() {
  const [catalog, setCatalog] = useState<EventStudyCatalogEntry[] | null>(null);
  const [catalogError, setCatalogError] = useState("");
  const [studyId, setStudyId] = useState("overnight-gap");
  const [symbol, setSymbol] = useState("NSE:AUROPHARMA");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [paramText, setParamText] = useState<Record<string, string>>({});
  const [result, setResult] = useState<EventStudyResult | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    fetchEventStudyCatalog()
      .then(setCatalog)
      .catch((failure: unknown) =>
        setCatalogError(failure instanceof Error ? failure.message : "Catalog unavailable."),
      );
  }, []);

  const study = catalog?.find((s) => s.id === studyId) ?? null;

  async function run(event: FormEvent) {
    event.preventDefault();
    setError("");
    setResult(null);
    setLoading(true);
    try {
      const params: Record<string, string | number | boolean> = {};
      for (const key of Object.keys(study?.parameters ?? {})) {
        const raw = paramText[key];
        if (raw === undefined || raw === "") continue;
        if (raw === "true" || raw === "false") params[key] = raw === "true";
        else if (!Number.isNaN(Number(raw))) params[key] = Number(raw);
        else params[key] = raw;
      }
      setResult(await runEventStudy(studyId, symbol, start, end, params));
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Study could not run.");
    } finally {
      setLoading(false);
    }
  }

  const observationColumns = result?.observations[0] ? Object.keys(result.observations[0]) : [];

  return (
    <section className="rounded-lg border p-4 space-y-3" aria-label="Event studies">
      <h2 className="text-lg font-semibold">Event studies</h2>
      <p className="text-sm text-muted-foreground">
        Descriptive statistics on verified prices only — never trading or option returns, and never
        a validated probability. Pick a research question, inspect its parameters, then run it
        against a symbol and date range.
      </p>
      {catalogError && (
        <p role="alert" className="text-sm text-loss">
          {catalogError}
        </p>
      )}
      {catalog && (
        <>
          <label className="block text-sm">
            Research question
            <select
              className="block w-full rounded border bg-background p-2"
              value={studyId}
              onChange={(e) => {
                setStudyId(e.target.value);
                setParamText({});
                setResult(null);
              }}
            >
              {catalog.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.question}
                </option>
              ))}
            </select>
          </label>
          {study && Object.keys(study.parameters).length > 0 && (
            <details className="text-xs text-muted-foreground">
              <summary>Parameters (inspect before running)</summary>
              <ul className="list-disc pl-5">
                {Object.entries(study.parameters).map(([key, hint]) => (
                  <li key={key}>
                    <span className="font-mono">{key}</span>: {hint}
                  </li>
                ))}
              </ul>
            </details>
          )}
          <form onSubmit={run} className="flex flex-wrap items-end gap-3 text-sm">
            <label>
              Symbol
              <input
                className="block rounded border bg-background p-2"
                required
                value={symbol}
                onChange={(e) => setSymbol(e.target.value)}
              />
            </label>
            <label>
              From
              <input
                className="block rounded border bg-background p-2"
                required
                type="date"
                value={start}
                onChange={(e) => setStart(e.target.value)}
              />
            </label>
            <label>
              To
              <input
                className="block rounded border bg-background p-2"
                required
                type="date"
                value={end}
                onChange={(e) => setEnd(e.target.value)}
              />
            </label>
            {study &&
              Object.keys(study.parameters).map((key) => (
                <label key={key}>
                  <span className="font-mono">{key}</span>
                  <input
                    className="block w-32 rounded border bg-background p-2"
                    value={paramText[key] ?? ""}
                    onChange={(e) => setParamText((p) => ({ ...p, [key]: e.target.value }))}
                  />
                </label>
              ))}
            <button className="rounded border px-3 py-2" disabled={loading}>
              {loading ? "Running…" : "Run study"}
            </button>
          </form>
        </>
      )}
      {error && (
        <p role="alert" className="text-sm text-loss">
          {error}
        </p>
      )}
      {result && (
        <div className="space-y-2 text-sm" aria-live="polite">
          <p>
            Samples: {result.sampleSize} · Mean: {pct(result.mean)} · Median: {pct(result.median)} ·
            Stdev: {pct(result.stdev)}
            {result.upCount !== null && (
              <>
                {" "}
                · Up: {result.upCount} · Down: {result.downCount} · Unchanged:{" "}
                {result.unchangedCount}
              </>
            )}
          </p>
          <p>Missing session pairs excluded: {result.skippedMissingSessionPairs}</p>
          <ul className="list-disc pl-5">
            {result.limitations.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
          <details>
            <summary>Individual observations ({result.observations.length})</summary>
            <div className="max-h-60 overflow-auto">
              <table>
                <thead>
                  <tr>
                    {observationColumns.map((col) => (
                      <th key={col} className="pr-3 text-left">
                        {col}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {result.observations.map((obs, i) => (
                    <tr key={i}>
                      {observationColumns.map((col) => (
                        <td key={col} className="pr-3">
                          {String(obs[col])}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        </div>
      )}
    </section>
  );
}
