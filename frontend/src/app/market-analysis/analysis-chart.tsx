"use client";

import { useEffect, useRef, useState } from "react";
import { currentTheme, THEME_EVENT, type Theme } from "@/lib/theme";
import type { Analysis } from "@/lib/market-analysis";

/** Render the exact candles and overlays saved with the report, without fetching a new feed. */
export function AnalysisChart({ report }: { report: Analysis }) {
  const host = useRef<HTMLDivElement>(null);
  const [error, setError] = useState<string | null>(null);
  const [overlays, setOverlays] = useState(true);
  useEffect(() => {
    let cancelled = false;
    let dispose: (() => void) | undefined;
    void (async () => {
      try {
        const { createChart, lightTheme, darkTheme } = await import("openalgo-charts");
        if (cancelled || !host.current) return;
        const chart = createChart(host.current, {
          theme: currentTheme() === "dark" ? darkTheme : lightTheme,
          timezone: "Asia/Kolkata",
        });
        const series = chart.addSeries("candlestick", { style: { precision: 2 } });
        series.setData(
          report.chart.map((p) => ({
            time: p.t,
            open: p.open / 100,
            high: p.high / 100,
            low: p.low / 100,
            close: p.close / 100,
          })),
          {
            confirmation: ["forming", "closed_provisional"].includes(
              report.chart.at(-1)?.state ?? "",
            )
              ? "forming"
              : "confirmed",
          },
        );
        if (overlays) {
          for (const [name, color] of [
            ["ema20", "#4169e1"],
            ["ema50", "#15987a"],
          ] as const) {
            const line = chart.addSeries("line", {
              style: { color, lineWidth: 1.5, priceLineVisible: false, lastValueVisible: false },
            });
            line.setData(
              report.chart.map((p) =>
                p[name] === null ? { time: p.t } : { time: p.t, value: p[name]! / 100 },
              ),
            );
          }
          for (const level of report.levels)
            chart.addPriceLine({
              id: level.kind,
              price: level.price / 100,
              color: level.kind === "support" ? "#15987a" : "#d38827",
              dashed: true,
              label: level.kind,
            });
          if (report.vwap !== null)
            chart.addPriceLine({
              id: "vwap",
              price: report.vwap / 100,
              color: "#a15ab2",
              dashed: true,
              label: "VWAP",
            });
        }
        chart.fitContent();
        const onTheme = (event: Event) =>
          chart.setTheme((event as CustomEvent<Theme>).detail === "dark" ? darkTheme : lightTheme);
        window.addEventListener(THEME_EVENT, onTheme);
        dispose = () => {
          window.removeEventListener(THEME_EVENT, onTheme);
          chart.destroy();
        };
        setError(null);
      } catch (e) {
        if (!cancelled) setError(e instanceof Error ? e.message : "Could not load chart.");
      }
    })();
    return () => {
      cancelled = true;
      dispose?.();
    };
  }, [report, overlays]);
  if (!report.chart.length)
    return (
      <p className="text-sm text-muted-foreground">No chart data is available for this analysis.</p>
    );
  return (
    <section aria-label="Price chart and analytical overlays" className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-medium">{report.interval} chart</h2>
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={overlays}
            onChange={(e) => setOverlays(e.target.checked)}
          />{" "}
          Show analysis overlays
        </label>
      </div>
      {error && (
        <p role="alert" className="text-sm text-loss">
          Chart unavailable: {error}
        </p>
      )}
      <div
        ref={host}
        className="h-[340px] w-full min-w-0 overflow-hidden rounded-lg border sm:h-[400px]"
      />
      <p className="text-xs text-muted-foreground">
        Snapshot candles in IST. Blue / green: EMA 20 / 50. Dashed lines: confirmed levels and
        approximate VWAP where available.{" "}
        {report.chart.at(-1)?.state === "forming" ? "The latest candle is still forming." : ""}
      </p>
    </section>
  );
}
