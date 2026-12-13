"use client";

import { useQuery } from "@tanstack/react-query";
import { FreshnessChip } from "@/components/freshness-chip";
import { Skeleton } from "@/components/ui/skeleton";
import { formatIstDateTime, formatPct } from "@/lib/format";

type Quote = { paisa: number; broker_timestamp: string | null; received_at: string };

type SectorRow = {
  industry: string;
  members: number;
  advancers: number;
  decliners: number;
  unchanged: number;
};

type SectorBreadth = {
  index_symbol: string;
  constituents: number;
  sample_size: number;
  as_of: string;
  basis: string;
  sectors: SectorRow[];
};

type UniverseCoverage = {
  session_date: string;
  universe_size: number;
  with_current_candles: number;
  coverage_pct: number;
  by_status: Record<string, number>;
  missing_symbols: { symbol: string; kind: string }[];
  note: string;
};

type Announcement = { symbol: string; announced_on: string; category: string | null; body: string };

type Brief = {
  assessment: string;
  as_of: string | null;
  current: boolean;
  changes: string[];
  previous_as_of: string | null;
  conflicts: string[];
  missing: string[];
  limitations: string[];
  history: { as_of: string; regime: { label: string; detail: string } }[];
  context: {
    nifty_quote: Quote | null;
    news: {
      items: { title: string; source: string; published_at: string | null; fetched_at: string }[];
    };
    events: {
      title: string;
      date: string;
      time: string | null;
      timezone: string;
      country: string;
    }[];
    announcements: Announcement[];
    sector_breadth: SectorBreadth | null;
    global: { gift_nifty: Quote | null; india_vix: Quote | null } | null;
    universe_coverage: UniverseCoverage;
  };
};

function sectorGlyph(row: SectorRow): { glyph: string; className: string } {
  if (row.advancers > row.decliners) return { glyph: "▲", className: "text-gain" };
  if (row.decliners > row.advancers) return { glyph: "▼", className: "text-loss" };
  return { glyph: "–", className: "text-muted-foreground" };
}

export function MarketCommand() {
  const brief = useQuery<Brief>({
    queryKey: ["market-brief"],
    queryFn: async () => {
      const response = await fetch("/api/scoring/market-brief", { cache: "no-store" });
      if (!response.ok) throw new Error(`Market assessment unavailable (HTTP ${response.status})`);
      return response.json();
    },
    refetchInterval: 120_000,
  });
  const b = brief.data;
  return (
    <section aria-label="Market Command Centre" className="rounded-xl border bg-card p-4 shadow-xs">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-lg font-semibold">Market Command Centre</h2>
        {b?.as_of && (
          <span className="text-xs text-muted-foreground">
            Saved scan: {formatIstDateTime(b.as_of)}
          </span>
        )}
      </div>
      {brief.isPending && (
        <div className="mt-3 space-y-4">
          <Skeleton className="h-5 w-2/3" />
          <div className="grid gap-2 md:grid-cols-3">
            <Skeleton className="h-4 w-full" />
            <Skeleton className="h-4 w-full" />
            <Skeleton className="h-4 w-full" />
          </div>
          <Skeleton className="h-24 w-full" />
        </div>
      )}
      {brief.error && (
        <p role="alert" className="mt-3 text-sm text-loss">
          {brief.error.message}
        </p>
      )}
      {b && (
        <div className="mt-3 space-y-4 text-sm">
          <div className="flex flex-wrap items-center gap-2">
            <p className={b.current ? "font-medium" : "font-medium text-warn"}>{b.assessment}</p>
            <FreshnessChip
              state={b.current ? "current" : "stale"}
              detail={b.as_of ? `as of ${formatIstDateTime(b.as_of)}` : undefined}
            />
          </div>
          <p className="text-muted-foreground">{b.limitations.join(" ")}</p>
          <div className="grid gap-2 md:grid-cols-3">
            <p>
              NIFTY 50:{" "}
              {b.context.nifty_quote ? (
                <>
                  ₹{(b.context.nifty_quote.paisa / 100).toFixed(2)} · Kite quote time:{" "}
                  {b.context.nifty_quote.broker_timestamp
                    ? formatIstDateTime(b.context.nifty_quote.broker_timestamp)
                    : "not provided"}
                </>
              ) : (
                "quote unavailable"
              )}
            </p>
            <p>
              GIFT Nifty:{" "}
              {b.context.global?.gift_nifty ? (
                <>₹{(b.context.global.gift_nifty.paisa / 100).toFixed(2)}</>
              ) : (
                "unavailable"
              )}
            </p>
            <p>
              India VIX:{" "}
              {b.context.global?.india_vix ? (
                <>{(b.context.global.india_vix.paisa / 100).toFixed(2)}</>
              ) : (
                "unavailable"
              )}
            </p>
          </div>
          <div className="grid gap-4 md:grid-cols-3">
            <div>
              <h3 className="font-medium">What changed?</h3>
              {b.previous_as_of && (
                <p className="text-xs text-muted-foreground">
                  Compared with {formatIstDateTime(b.previous_as_of)}
                </p>
              )}
              {b.changes.length ? (
                b.changes.map((c) => <p key={c}>{c}</p>)
              ) : (
                <p className="text-muted-foreground">No earlier saved assessment available.</p>
              )}
            </div>
            <div>
              <h3 className="font-medium">Conflicting evidence</h3>
              {b.conflicts.length ? (
                b.conflicts.map((c) => <p key={c}>{c}</p>)
              ) : (
                <p className="text-muted-foreground">
                  No conflict identified in available components; missing inputs may change the
                  picture.
                </p>
              )}
            </div>
            <div>
              <h3 className="font-medium">Missing context</h3>
              <p className="text-muted-foreground">{b.missing.join(", ") || "None reported"}</p>
            </div>
          </div>
          <div>
            <h3 className="font-medium">Sector breadth (NIFTY 50)</h3>
            {b.context.sector_breadth ? (
              <>
                <p className="text-xs text-muted-foreground">
                  {b.context.sector_breadth.basis} · as of{" "}
                  {formatIstDateTime(b.context.sector_breadth.as_of)} · sample{" "}
                  {b.context.sector_breadth.sample_size}/{b.context.sector_breadth.constituents}
                </p>
                <ul className="mt-1 grid gap-1 md:grid-cols-2">
                  {b.context.sector_breadth.sectors.map((row) => {
                    const { glyph, className } = sectorGlyph(row);
                    return (
                      <li key={row.industry}>
                        <span className={className}>{glyph}</span> {row.industry}: {row.advancers}{" "}
                        up / {row.decliners} down / {row.unchanged} flat ({row.members})
                      </li>
                    );
                  })}
                </ul>
              </>
            ) : (
              <p className="text-muted-foreground">
                Sector rotation unavailable; index constituents have no stored daily closes yet.
              </p>
            )}
          </div>
          <details>
            <summary className="cursor-pointer font-medium">Universe coverage</summary>
            <p className="mt-1 text-muted-foreground">
              {b.context.universe_coverage.with_current_candles}/
              {b.context.universe_coverage.universe_size} (
              {formatPct(b.context.universe_coverage.coverage_pct)}) of the active universe has
              current candles for session {b.context.universe_coverage.session_date}.{" "}
              {b.context.universe_coverage.note}
            </p>
            {Object.keys(b.context.universe_coverage.by_status).length > 0 && (
              <p className="text-muted-foreground">
                By status:{" "}
                {Object.entries(b.context.universe_coverage.by_status)
                  .map(([status, count]) => `${status} ${count}`)
                  .join(" · ")}
              </p>
            )}
            {b.context.universe_coverage.missing_symbols.length > 0 && (
              <details>
                <summary className="cursor-pointer font-medium">
                  {b.context.universe_coverage.missing_symbols.length} symbol
                  {b.context.universe_coverage.missing_symbols.length === 1 ? "" : "s"} missing
                  current candles
                </summary>
                <p className="text-muted-foreground">
                  {b.context.universe_coverage.missing_symbols
                    .map((m) => `${m.symbol} (${m.kind})`)
                    .join(", ")}
                </p>
              </details>
            )}
          </details>
          <details>
            <summary className="cursor-pointer font-medium">
              Recent headlines &amp; upcoming economic events
            </summary>
            <div className="mt-2 grid gap-4 md:grid-cols-2">
              <div>
                <h3 className="font-medium">Recent headlines</h3>
                {b.context.news.items.length ? (
                  b.context.news.items.map((item, i) => (
                    <p className="text-muted-foreground" key={`${item.title}-${i}`}>
                      {item.title} · {item.source} ·{" "}
                      {formatIstDateTime(item.published_at ?? item.fetched_at)}
                      {!item.published_at && " (fetched)"}
                    </p>
                  ))
                ) : (
                  <p className="text-muted-foreground">
                    No stored headlines available; event risk is unverified.
                  </p>
                )}
              </div>
              <div>
                <h3 className="font-medium">Upcoming economic events</h3>
                {b.context.events.length ? (
                  b.context.events.map((event, i) => (
                    <p className="text-muted-foreground" key={`${event.title}-${i}`}>
                      {event.date} {event.time ?? "time unknown"} {event.timezone} · {event.country}{" "}
                      · {event.title}
                    </p>
                  ))
                ) : (
                  <p className="text-muted-foreground">
                    No events stored for the next seven days; calendar completeness is unverified.
                  </p>
                )}
              </div>
            </div>
          </details>
          <details>
            <summary className="cursor-pointer font-medium">Recent company announcements</summary>
            {b.context.announcements.length ? (
              <ul className="mt-2 space-y-1 text-muted-foreground">
                {b.context.announcements.map((a, i) => (
                  <li key={`${a.symbol}-${a.announced_on}-${i}`}>
                    {a.announced_on} · {a.symbol}
                    {a.category ? ` (${a.category})` : ""}: {a.body.slice(0, 160)}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="mt-1 text-muted-foreground">
                No announcements stored for the last few days.
              </p>
            )}
          </details>
          {b.history.length > 0 && (
            <details>
              <summary className="cursor-pointer font-medium">Previous saved assessments</summary>
              <ul className="mt-2 space-y-1 text-muted-foreground">
                {b.history.slice(0, 10).map((entry, i) => (
                  <li key={`${entry.as_of}-${i}`}>
                    {formatIstDateTime(entry.as_of)}: {entry.regime.label} — {entry.regime.detail}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
      )}
    </section>
  );
}
