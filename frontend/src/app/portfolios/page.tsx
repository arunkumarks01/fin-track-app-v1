"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BriefcaseBusiness,
  ChevronDown,
  ChevronUp,
  ChevronsUpDown,
  Loader2,
  Plus,
  RefreshCw,
  Trash2,
  X,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { formatRupees } from "@/lib/format";
import {
  analysePortfolio,
  createPortfolio,
  deletePortfolio,
  listPortfolios,
  removeHolding,
  upsertHolding,
  type HoldingAnalysis,
  type PortfolioAnalysis,
  type PortfolioSummary,
  type Recommendation,
} from "@/lib/portfolio";

// ─── sort ──────────────────────────────────────────────────────────────────────

type SortDir = "asc" | "desc";
type SortState = { key: string; dir: SortDir };

function useSort(
  defaultKey: string,
  defaultDir: SortDir = "asc",
): [SortState, (k: string) => void] {
  const [sort, setSort] = useState<SortState>({ key: defaultKey, dir: defaultDir });
  const toggle = (k: string) =>
    setSort((prev) => ({ key: k, dir: prev.key === k && prev.dir === "asc" ? "desc" : "asc" }));
  return [sort, toggle];
}

function sorted<T>(
  rows: T[],
  sort: SortState,
  getValue: (row: T, key: string) => number | string | null | undefined,
): T[] {
  return [...rows].sort((a, b) => {
    const av = getValue(a, sort.key) ?? "";
    const bv = getValue(b, sort.key) ?? "";
    const cmp =
      typeof av === "number" && typeof bv === "number"
        ? av - bv
        : String(av).localeCompare(String(bv));
    return sort.dir === "asc" ? cmp : -cmp;
  });
}

function SortHead({
  label,
  sortKey,
  sort,
  onSort,
  className = "",
}: {
  label: string;
  sortKey: string;
  sort: SortState;
  onSort: (k: string) => void;
  className?: string;
}) {
  const active = sort.key === sortKey;
  const Icon = active ? (sort.dir === "asc" ? ChevronUp : ChevronDown) : ChevronsUpDown;
  return (
    <TableHead
      className={`cursor-pointer select-none whitespace-nowrap ${className}`}
      onClick={() => onSort(sortKey)}
    >
      <span className="inline-flex items-center gap-1">
        {label}
        <Icon className="h-3 w-3 opacity-60" />
      </span>
    </TableHead>
  );
}

// ─── recommendation badge ───────────────────────────────────────────────────────

const REC_LABEL: Record<Recommendation, string> = {
  buy_more: "Buy more",
  hold: "Hold",
  consider_sell: "Consider sell",
  review: "Review",
};

function RecBadge({ rec }: { rec: Recommendation }) {
  const cls: Record<Recommendation, string> = {
    buy_more: "bg-gain/15 text-gain border-gain/30",
    hold: "bg-primary/10 text-primary border-primary/30",
    consider_sell: "bg-loss/15 text-loss border-loss/30",
    review: "bg-warn/15 text-warn border-warn/30",
  };
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2 py-0.5 text-xs font-medium ${cls[rec]}`}
    >
      {REC_LABEL[rec]}
    </span>
  );
}

// ─── holdings analysis table ────────────────────────────────────────────────────

function HoldingsTable({ holdings }: { holdings: HoldingAnalysis[] }) {
  const [sort, toggleSort] = useSort("symbol");

  const recOrder: Record<Recommendation, number> = {
    buy_more: 0,
    hold: 1,
    consider_sell: 2,
    review: 3,
  };

  const display = sorted(holdings, sort, (h, k) => {
    if (k === "symbol") return h.symbol;
    if (k === "quantity") return h.quantity;
    if (k === "cost") return h.cost_paisa;
    if (k === "mark") return h.mark_paisa ?? -Infinity;
    if (k === "pnl") return h.unrealized_paisa ?? -Infinity;
    if (k === "pnl_pct") return h.unrealized_pct ?? -Infinity;
    if (k === "score") return h.score?.total ?? -1;
    if (k === "rec") return recOrder[h.recommendation];
    return "";
  });

  return (
    <div className="overflow-x-auto rounded-md border">
      <Table>
        <TableHeader>
          <TableRow>
            <SortHead label="Symbol" sortKey="symbol" sort={sort} onSort={toggleSort} />
            <SortHead
              label="Qty"
              sortKey="quantity"
              sort={sort}
              onSort={toggleSort}
              className="text-right"
            />
            <SortHead
              label="Avg cost"
              sortKey="cost"
              sort={sort}
              onSort={toggleSort}
              className="text-right"
            />
            <SortHead
              label="Mark"
              sortKey="mark"
              sort={sort}
              onSort={toggleSort}
              className="text-right"
            />
            <SortHead
              label="Unrealized"
              sortKey="pnl"
              sort={sort}
              onSort={toggleSort}
              className="text-right"
            />
            <SortHead
              label="%"
              sortKey="pnl_pct"
              sort={sort}
              onSort={toggleSort}
              className="text-right"
            />
            <SortHead
              label="Score"
              sortKey="score"
              sort={sort}
              onSort={toggleSort}
              className="text-right"
            />
            <SortHead label="Recommendation" sortKey="rec" sort={sort} onSort={toggleSort} />
          </TableRow>
        </TableHeader>
        <TableBody>
          {display.map((h) => {
            const pnlPos = h.unrealized_paisa != null && h.unrealized_paisa >= 0;
            const pnlCls =
              h.unrealized_paisa == null
                ? "text-muted-foreground"
                : pnlPos
                  ? "text-gain"
                  : "text-loss";
            const avgCost = h.quantity > 0 ? Math.round(h.cost_paisa / h.quantity) : null;
            return (
              <TableRow key={h.symbol}>
                <TableCell className="font-medium tabular-nums">
                  {h.symbol.replace("NSE:", "")}
                </TableCell>
                <TableCell className="text-right tabular-nums">{h.quantity}</TableCell>
                <TableCell className="text-right tabular-nums">
                  {avgCost != null ? formatRupees(avgCost) : "—"}
                </TableCell>
                <TableCell className="text-right tabular-nums">
                  {h.mark_paisa != null ? (
                    formatRupees(h.mark_paisa)
                  ) : (
                    <span className="text-muted-foreground">—</span>
                  )}
                </TableCell>
                <TableCell className={`text-right tabular-nums ${pnlCls}`}>
                  {h.unrealized_paisa != null ? (
                    <span>
                      {h.unrealized_paisa >= 0 ? "▲" : "▼"}{" "}
                      {formatRupees(Math.abs(h.unrealized_paisa))}
                    </span>
                  ) : (
                    "—"
                  )}
                </TableCell>
                <TableCell className={`text-right tabular-nums ${pnlCls}`}>
                  {h.unrealized_pct != null
                    ? `${h.unrealized_pct >= 0 ? "+" : ""}${h.unrealized_pct.toFixed(2)}%`
                    : "—"}
                </TableCell>
                <TableCell className="text-right tabular-nums">
                  {h.score != null ? (
                    <span className={h.score.blocked ? "text-muted-foreground" : ""}>
                      {h.score.total}
                    </span>
                  ) : (
                    <span className="text-muted-foreground">—</span>
                  )}
                </TableCell>
                <TableCell>
                  <RecBadge rec={h.recommendation} />
                </TableCell>
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
    </div>
  );
}

// ─── add holding form ───────────────────────────────────────────────────────────

function AddHoldingForm({
  portfolioId,
  token,
  onDone,
}: {
  portfolioId: number;
  token: string;
  onDone: () => void;
}) {
  const client = useQueryClient();
  const [symbol, setSymbol] = useState("");
  const [qty, setQty] = useState("");
  const [cost, setCost] = useState("");
  const [err, setErr] = useState<string | null>(null);

  const mut = useMutation({
    mutationFn: () => {
      const q = parseInt(qty, 10);
      const c = Math.round(parseFloat(cost) * 100);
      if (!symbol.trim() || isNaN(q) || q <= 0 || isNaN(c) || c <= 0)
        throw new Error("Enter symbol, quantity and cost per share in ₹.");
      const sym = symbol.toUpperCase().includes(":")
        ? symbol.toUpperCase()
        : `NSE:${symbol.toUpperCase()}`;
      return upsertHolding(portfolioId, sym, q, q * c, token);
    },
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["portfolio", portfolioId] });
      onDone();
    },
    onError: (e: Error) => setErr(e.message),
  });

  return (
    <div className="rounded-md border bg-card p-4 space-y-3">
      <p className="text-sm font-medium">Add / update holding</p>
      <div className="grid grid-cols-3 gap-3">
        <div className="space-y-1">
          <label className="text-xs text-muted-foreground">Symbol (e.g. RELIANCE)</label>
          <Input
            value={symbol}
            onChange={(e) => setSymbol(e.target.value)}
            placeholder="RELIANCE"
            className="h-8 text-sm"
          />
        </div>
        <div className="space-y-1">
          <label className="text-xs text-muted-foreground">Quantity</label>
          <Input
            value={qty}
            onChange={(e) => setQty(e.target.value)}
            placeholder="10"
            type="number"
            min="1"
            className="h-8 text-sm"
          />
        </div>
        <div className="space-y-1">
          <label className="text-xs text-muted-foreground">Avg buy price (₹)</label>
          <Input
            value={cost}
            onChange={(e) => setCost(e.target.value)}
            placeholder="2500.00"
            type="number"
            min="0.01"
            step="0.01"
            className="h-8 text-sm"
          />
        </div>
      </div>
      {err && <p className="text-xs text-loss">{err}</p>}
      <div className="flex gap-2">
        <Button size="sm" onClick={() => mut.mutate()} disabled={mut.isPending || !token}>
          {mut.isPending ? <Loader2 className="h-3 w-3 animate-spin" /> : "Save"}
        </Button>
        <Button size="sm" variant="ghost" onClick={onDone}>
          Cancel
        </Button>
      </div>
    </div>
  );
}

// ─── portfolio detail ───────────────────────────────────────────────────────────

function PortfolioDetail({ id, token }: { id: number; token: string }) {
  const client = useQueryClient();
  const [showAddHolding, setShowAddHolding] = useState(false);
  const [analysis, setAnalysis] = useState<PortfolioAnalysis | null>(null);
  const [analysing, setAnalysing] = useState(false);
  const [analysisErr, setAnalysisErr] = useState<string | null>(null);

  const pq = useQuery({
    queryKey: ["portfolio", id],
    queryFn: () => analysePortfolio(id).catch(() => null),
  });

  const removeMut = useMutation({
    mutationFn: (symbol: string) => removeHolding(id, symbol, token),
    onSuccess: () => client.invalidateQueries({ queryKey: ["portfolio", id] }),
  });

  const runAnalysis = async () => {
    setAnalysing(true);
    setAnalysisErr(null);
    try {
      const r = await analysePortfolio(id);
      setAnalysis(r);
    } catch (e) {
      setAnalysisErr(e instanceof Error ? e.message : "Analysis failed");
    } finally {
      setAnalysing(false);
    }
  };

  if (pq.isLoading)
    return (
      <div className="flex items-center gap-2 text-sm text-muted-foreground p-6">
        <Loader2 className="h-4 w-4 animate-spin" /> Loading…
      </div>
    );

  const data = analysis ?? pq.data ?? null;

  return (
    <div className="p-6 space-y-5 max-w-5xl">
      {/* Stats bar */}
      {data && (
        <div className="flex gap-6 flex-wrap">
          <Stat label="Total cost" value={formatRupees(data.total_cost_paisa)} />
          <Stat
            label="Unrealized P&L"
            value={
              data.total_unrealized_paisa >= 0
                ? `▲ ${formatRupees(data.total_unrealized_paisa)}`
                : `▼ ${formatRupees(Math.abs(data.total_unrealized_paisa))}`
            }
            tone={data.total_unrealized_paisa >= 0 ? "gain" : "loss"}
          />
          <Stat label="Holdings" value={String(data.holdings.length)} />
        </div>
      )}

      {/* Actions */}
      <div className="flex gap-2 flex-wrap">
        <Button size="sm" variant="outline" onClick={runAnalysis} disabled={analysing}>
          {analysing ? (
            <Loader2 className="mr-1 h-3 w-3 animate-spin" />
          ) : (
            <RefreshCw className="mr-1 h-3 w-3" />
          )}
          {analysis ? "Re-analyse" : "Run analysis"}
        </Button>
        <Button
          size="sm"
          variant="outline"
          onClick={() => setShowAddHolding(true)}
          disabled={!token}
        >
          <Plus className="mr-1 h-3 w-3" /> Add holding
        </Button>
      </div>

      {analysisErr && <p className="text-sm text-loss">{analysisErr}</p>}

      {showAddHolding && (
        <AddHoldingForm
          portfolioId={id}
          token={token}
          onDone={() => {
            setShowAddHolding(false);
            setAnalysis(null);
          }}
        />
      )}

      {/* Holdings table */}
      {data && data.holdings.length > 0 ? (
        <div className="space-y-2">
          <div className="flex items-center justify-between">
            <p className="text-xs text-muted-foreground">
              {analysis
                ? "Scores and recommendations are from the latest pipeline analysis."
                : "Run analysis to see scores and recommendations."}
            </p>
            {analysis && <p className="text-xs text-muted-foreground">Sort by any column ↑↓</p>}
          </div>
          <HoldingsTable holdings={data.holdings} />
        </div>
      ) : data && data.holdings.length === 0 ? (
        <p className="text-sm text-muted-foreground">No holdings yet. Add some to get started.</p>
      ) : null}

      {removeMut.error && (
        <p role="alert" className="text-sm text-loss">
          {removeMut.error.message}
        </p>
      )}

      {/* Remove individual holdings */}
      {data && data.holdings.length > 0 && (
        <div className="space-y-1">
          <p className="text-xs text-muted-foreground font-medium">Remove holding</p>
          <div className="flex flex-wrap gap-2">
            {data.holdings.map((h) => (
              <button
                key={h.symbol}
                disabled={!token || removeMut.isPending}
                onClick={() => removeMut.mutate(h.symbol)}
                className="inline-flex items-center gap-1 text-xs rounded-full border px-2 py-0.5 text-muted-foreground hover:text-loss hover:border-loss/30 transition-colors"
              >
                {h.symbol.replace("NSE:", "")} <X className="h-3 w-3" />
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

function Stat({ label, value, tone }: { label: string; value: string; tone?: "gain" | "loss" }) {
  const cls = tone === "gain" ? "text-gain" : tone === "loss" ? "text-loss" : "text-foreground";
  return (
    <div className="space-y-0.5">
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className={`text-lg font-semibold tabular-nums ${cls}`}>{value}</p>
    </div>
  );
}

// ─── new portfolio form ─────────────────────────────────────────────────────────

function NewPortfolioForm({ token, onDone }: { token: string; onDone: (id: number) => void }) {
  const client = useQueryClient();
  const [name, setName] = useState("");
  const [desc, setDesc] = useState("");
  const [err, setErr] = useState<string | null>(null);

  const mut = useMutation({
    mutationFn: () => {
      if (!name.trim()) throw new Error("Portfolio name is required.");
      return createPortfolio(name.trim(), desc.trim() || null, token);
    },
    onSuccess: (id) => {
      client.invalidateQueries({ queryKey: ["portfolios"] });
      onDone(id);
    },
    onError: (e: Error) => setErr(e.message),
  });

  return (
    <div className="rounded-md border bg-card p-4 space-y-3">
      <p className="text-sm font-medium">New portfolio</p>
      <div className="space-y-2">
        <div className="space-y-1">
          <label className="text-xs text-muted-foreground">Name</label>
          <Input
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="My portfolio"
            className="h-8 text-sm"
          />
        </div>
        <div className="space-y-1">
          <label className="text-xs text-muted-foreground">Description (optional)</label>
          <Input
            value={desc}
            onChange={(e) => setDesc(e.target.value)}
            placeholder="e.g. Friend's long-term holdings"
            className="h-8 text-sm"
          />
        </div>
      </div>
      {err && <p className="text-xs text-loss">{err}</p>}
      <div className="flex gap-2">
        <Button size="sm" onClick={() => mut.mutate()} disabled={mut.isPending || !token}>
          {mut.isPending ? <Loader2 className="h-3 w-3 animate-spin" /> : "Create"}
        </Button>
        <Button size="sm" variant="ghost" onClick={() => onDone(-1)}>
          Cancel
        </Button>
      </div>
    </div>
  );
}

// ─── main page ──────────────────────────────────────────────────────────────────

export default function PortfoliosPage() {
  const client = useQueryClient();
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [showNew, setShowNew] = useState(false);

  const [tokenInput, setTokenInput] = useState("");
  const token = tokenInput.trim();

  const listing = useQuery<PortfolioSummary[]>({
    queryKey: ["portfolios"],
    queryFn: listPortfolios,
    retry: false,
  });

  const deleteMut = useMutation({
    mutationFn: (id: number) => deletePortfolio(id, token),
    onSuccess: (_, id) => {
      if (selectedId === id) setSelectedId(null);
      client.invalidateQueries({ queryKey: ["portfolios"] });
    },
  });

  const portfolios = listing.data ?? [];

  return (
    <div className="flex h-full flex-col">
      <div className="flex flex-wrap items-end gap-3 border-b p-4">
        <label className="space-y-1 text-sm">
          <span>Admin API token</span>
          <Input
            type="password"
            autoComplete="off"
            placeholder="Required to change portfolios"
            value={tokenInput}
            onChange={(e) => setTokenInput(e.target.value)}
          />
        </label>
        {tokenInput && (
          <Button variant="ghost" size="sm" onClick={() => setTokenInput("")}>
            Clear
          </Button>
        )}
        <p className="text-xs text-muted-foreground">
          Use your configured API_AUTH_TOKEN to create portfolios and edit holdings. Kept only on
          this page.
        </p>
      </div>
      {deleteMut.error && (
        <p role="alert" className="p-4 text-sm text-loss">
          {deleteMut.error.message}
        </p>
      )}
      <div className="flex min-h-0 flex-1">
        {/* Sidebar */}
        <aside className="w-64 shrink-0 border-r flex flex-col">
          <div className="p-4 border-b flex items-center justify-between">
            <div className="flex items-center gap-2">
              <BriefcaseBusiness className="h-4 w-4 text-muted-foreground" />
              <span className="text-sm font-medium">Portfolios</span>
            </div>
            <Button
              size="icon"
              variant="ghost"
              className="h-7 w-7"
              onClick={() => setShowNew(true)}
              aria-label="New portfolio"
            >
              <Plus className="h-4 w-4" />
            </Button>
          </div>
          <div className="flex-1 overflow-y-auto">
            {listing.isLoading && (
              <div className="p-4 text-xs text-muted-foreground flex gap-1">
                <Loader2 className="h-3 w-3 animate-spin" /> Loading…
              </div>
            )}
            {listing.error && <p className="p-4 text-xs text-loss">Could not load portfolios.</p>}
            {portfolios.map((p) => (
              <button
                key={p.id}
                onClick={() => setSelectedId(p.id)}
                className={`w-full text-left px-4 py-3 border-b text-sm hover:bg-muted/40 transition-colors group ${selectedId === p.id ? "bg-muted/60 font-medium" : ""}`}
              >
                <div className="flex items-center justify-between">
                  <span className="truncate">{p.name}</span>
                  <button
                    disabled={!token || deleteMut.isPending}
                    aria-label={`Delete ${p.name}`}
                    onClick={(e) => {
                      e.stopPropagation();
                      deleteMut.mutate(p.id);
                    }}
                    className="opacity-0 group-hover:opacity-100 text-muted-foreground hover:text-loss transition-opacity"
                  >
                    <Trash2 className="h-3 w-3" />
                  </button>
                </div>
                <div className="flex items-center gap-2 mt-0.5">
                  <Badge variant="outline" className="text-[10px] px-1 py-0">
                    {p.holding_count} stock{p.holding_count !== 1 ? "s" : ""}
                  </Badge>
                  {p.description && (
                    <span className="text-[11px] text-muted-foreground truncate">
                      {p.description}
                    </span>
                  )}
                </div>
              </button>
            ))}
            {!listing.isLoading && portfolios.length === 0 && (
              <p className="p-4 text-xs text-muted-foreground">
                No portfolios yet. Click + to create one.
              </p>
            )}
          </div>
        </aside>

        {/* Main area */}
        <div className="flex-1 overflow-y-auto">
          {showNew && (
            <div className="p-6 max-w-md">
              <NewPortfolioForm
                token={token}
                onDone={(id) => {
                  setShowNew(false);
                  if (id > 0) setSelectedId(id);
                }}
              />
            </div>
          )}
          {!showNew && selectedId == null && (
            <div className="flex flex-col items-center justify-center h-full gap-3 text-muted-foreground">
              <BriefcaseBusiness className="h-10 w-10 opacity-30" />
              <p className="text-sm">Select a portfolio or create a new one.</p>
            </div>
          )}
          {!showNew && selectedId != null && (
            <PortfolioDetail key={selectedId} id={selectedId} token={token} />
          )}
        </div>
      </div>
    </div>
  );
}
