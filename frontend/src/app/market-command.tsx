"use client";

import { useQuery } from "@tanstack/react-query";
import { CollapsibleSection } from "@/components/collapsible-section";
import { FreshnessChip } from "@/components/freshness-chip";
import { Card, CardAction, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Separator } from "@/components/ui/separator";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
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

function QuoteTile({
  label,
  quote,
  format,
  detail,
}: {
  label: string;
  quote: Quote | null;
  format: (q: Quote) => string;
  detail?: (q: Quote) => string;
}) {
  return (
    <Card size="sm">
      <CardContent className="space-y-1">
        <p className="text-xs text-muted-foreground">{label}</p>
        {quote ? (
          <>
            <p className="text-lg font-semibold tabular-nums">{format(quote)}</p>
            {detail && <p className="text-xs text-muted-foreground">{detail(quote)}</p>}
          </>
        ) : (
          <FreshnessChip state="unavailable" />
        )}
      </CardContent>
    </Card>
  );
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
    <Card aria-label="Market Command Centre">
      <CardHeader>
        <CardTitle className="text-lg">Market Command Centre</CardTitle>
        {b?.as_of && (
          <CardAction className="text-xs text-muted-foreground">
            Saved scan: {formatIstDateTime(b.as_of)}
          </CardAction>
        )}
      </CardHeader>
      <CardContent className="space-y-4">
        {brief.isPending && (
          <div className="space-y-4">
            <Skeleton className="h-5 w-2/3" />
            <div className="grid gap-2 md:grid-cols-3">
              <Skeleton className="h-16 w-full" />
              <Skeleton className="h-16 w-full" />
              <Skeleton className="h-16 w-full" />
            </div>
            <Skeleton className="h-24 w-full" />
          </div>
        )}
        {brief.error && (
          <p role="alert" className="text-sm text-loss">
            {brief.error.message}
          </p>
        )}
        {b && (
          <>
            <div className="flex flex-wrap items-center gap-2">
              <p className={b.current ? "font-medium" : "font-medium text-warn"}>{b.assessment}</p>
              <FreshnessChip
                state={b.current ? "current" : "stale"}
                detail={b.as_of ? `as of ${formatIstDateTime(b.as_of)}` : undefined}
              />
            </div>
            <p className="text-sm text-muted-foreground">{b.limitations.join(" ")}</p>

            <Separator />

            <div className="grid gap-3 md:grid-cols-3">
              <QuoteTile
                label="NIFTY 50"
                quote={b.context.nifty_quote}
                format={(q) => `₹${(q.paisa / 100).toFixed(2)}`}
                detail={(q) =>
                  `Kite quote time: ${q.broker_timestamp ? formatIstDateTime(q.broker_timestamp) : "not provided"}`
                }
              />
              <QuoteTile
                label="GIFT Nifty"
                quote={b.context.global?.gift_nifty ?? null}
                format={(q) => `₹${(q.paisa / 100).toFixed(2)}`}
              />
              <QuoteTile
                label="India VIX"
                quote={b.context.global?.india_vix ?? null}
                format={(q) => (q.paisa / 100).toFixed(2)}
              />
            </div>

            <Separator />

            <div className="grid gap-4 text-sm md:grid-cols-3">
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

            <Separator />

            <div>
              <h3 className="mb-2 font-medium">Sector breadth (NIFTY 50)</h3>
              {b.context.sector_breadth ? (
                <>
                  <p className="mb-2 text-xs text-muted-foreground">
                    {b.context.sector_breadth.basis} · as of{" "}
                    {formatIstDateTime(b.context.sector_breadth.as_of)} · sample{" "}
                    {b.context.sector_breadth.sample_size}/{b.context.sector_breadth.constituents}
                  </p>
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Sector</TableHead>
                        <TableHead className="text-right">Up</TableHead>
                        <TableHead className="text-right">Down</TableHead>
                        <TableHead className="text-right">Flat</TableHead>
                        <TableHead className="text-right">Sample</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {b.context.sector_breadth.sectors.map((row) => {
                        const { glyph, className } = sectorGlyph(row);
                        return (
                          <TableRow key={row.industry}>
                            <TableCell className="font-medium">
                              <span className={className}>{glyph}</span> {row.industry}
                            </TableCell>
                            <TableCell className="text-right tabular-nums text-gain">
                              {row.advancers}
                            </TableCell>
                            <TableCell className="text-right tabular-nums text-loss">
                              {row.decliners}
                            </TableCell>
                            <TableCell className="text-right tabular-nums text-muted-foreground">
                              {row.unchanged}
                            </TableCell>
                            <TableCell className="text-right tabular-nums text-muted-foreground">
                              {row.members}
                            </TableCell>
                          </TableRow>
                        );
                      })}
                    </TableBody>
                  </Table>
                </>
              ) : (
                <p className="text-sm text-muted-foreground">
                  Sector rotation unavailable; index constituents have no stored daily closes yet.
                </p>
              )}
            </div>

            <CollapsibleSection title="Universe coverage">
              <p className="text-muted-foreground">
                {b.context.universe_coverage.with_current_candles}/
                {b.context.universe_coverage.universe_size} (
                {formatPct(b.context.universe_coverage.coverage_pct)}) of the active universe has
                current candles for session {b.context.universe_coverage.session_date}.{" "}
                {b.context.universe_coverage.note}
              </p>
              {Object.keys(b.context.universe_coverage.by_status).length > 0 && (
                <p className="mt-1 text-muted-foreground">
                  By status:{" "}
                  {Object.entries(b.context.universe_coverage.by_status)
                    .map(([status, count]) => `${status} ${count}`)
                    .join(" · ")}
                </p>
              )}
              {b.context.universe_coverage.missing_symbols.length > 0 && (
                <details className="mt-2">
                  <summary className="cursor-pointer font-medium">
                    {b.context.universe_coverage.missing_symbols.length} symbol
                    {b.context.universe_coverage.missing_symbols.length === 1 ? "" : "s"} missing
                    current candles
                  </summary>
                  <p className="mt-1 text-muted-foreground">
                    {b.context.universe_coverage.missing_symbols
                      .map((m) => `${m.symbol} (${m.kind})`)
                      .join(", ")}
                  </p>
                </details>
              )}
            </CollapsibleSection>

            <CollapsibleSection title="Recent headlines & upcoming economic events">
              <div className="grid gap-4 md:grid-cols-2">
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
                        {event.date} {event.time ?? "time unknown"} {event.timezone} ·{" "}
                        {event.country} · {event.title}
                      </p>
                    ))
                  ) : (
                    <p className="text-muted-foreground">
                      No events stored for the next seven days; calendar completeness is unverified.
                    </p>
                  )}
                </div>
              </div>
            </CollapsibleSection>

            <CollapsibleSection title="Recent company announcements">
              {b.context.announcements.length ? (
                <ul className="space-y-1 text-muted-foreground">
                  {b.context.announcements.map((a, i) => (
                    <li key={`${a.symbol}-${a.announced_on}-${i}`}>
                      {a.announced_on} · {a.symbol}
                      {a.category ? ` (${a.category})` : ""}: {a.body.slice(0, 160)}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-muted-foreground">
                  No announcements stored for the last few days.
                </p>
              )}
            </CollapsibleSection>

            {b.history.length > 0 && (
              <CollapsibleSection title="Previous saved assessments">
                <ul className="space-y-1 text-muted-foreground">
                  {b.history.slice(0, 10).map((entry, i) => (
                    <li key={`${entry.as_of}-${i}`}>
                      {formatIstDateTime(entry.as_of)}: {entry.regime.label} — {entry.regime.detail}
                    </li>
                  ))}
                </ul>
              </CollapsibleSection>
            )}
          </>
        )}
      </CardContent>
    </Card>
  );
}
