"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useRef, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Sheet,
  SheetClose,
  SheetContent,
  SheetHeader,
  SheetTitle,
  SheetTrigger,
} from "@/components/ui/sheet";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { fetchSymbols } from "@/lib/charts";
import { formatInt, formatPct, formatRupees } from "@/lib/format";
import {
  addJournalEvidence,
  cancelPaper,
  createPaper,
  fetchJournal,
  fetchJournalEvidence,
  fetchMissedOpportunities,
  paperAccounts,
  paperControls,
  paperOverview,
  paperPrice,
  queuePaper,
  upsertJournalEntry,
  type DecisionQuality,
  type JournalEntry,
  type PaperKind,
  type PaperMode,
  type PaperOverview,
  type PaperSide,
} from "@/lib/paper";
import { cn } from "@/lib/utils";

const field = "h-9 w-full rounded-md border bg-background px-2.5 text-sm";
const label = "grid gap-1 text-xs font-medium";
const PANEL = "rounded-xl border bg-card p-4";
const KINDS: Record<PaperKind, string> = {
  market: "Market",
  limit: "Limit",
  stop_market: "Stop market",
  gtt: "GTT",
};

// ---------------------------------------------------------------------------
// Sort helpers
// ---------------------------------------------------------------------------

type SortDir = "asc" | "desc";
type SortState = { key: string; dir: SortDir };

function useSort(
  defaultKey: string,
  defaultDir: SortDir = "desc",
): [SortState, (k: string) => void] {
  const [sort, setSort] = useState<SortState>({ key: defaultKey, dir: defaultDir });
  function toggle(key: string) {
    setSort((prev) =>
      prev.key === key ? { key, dir: prev.dir === "asc" ? "desc" : "asc" } : { key, dir: "desc" },
    );
  }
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
    const cmp = av < bv ? -1 : av > bv ? 1 : 0;
    return sort.dir === "asc" ? cmp : -cmp;
  });
}

function SortHead({
  label: lbl,
  sortKey,
  sort,
  onSort,
  className,
}: {
  label: string;
  sortKey: string;
  sort: SortState;
  onSort: (k: string) => void;
  className?: string;
}) {
  const active = sort.key === sortKey;
  return (
    <TableHead
      className={cn("cursor-pointer select-none", className)}
      onClick={() => onSort(sortKey)}
    >
      <span className="inline-flex items-center gap-1">
        {lbl}
        <span
          className={cn("text-[10px]", active ? "text-foreground" : "text-muted-foreground/40")}
        >
          {active ? (sort.dir === "asc" ? "▲" : "▼") : "↕"}
        </span>
      </span>
    </TableHead>
  );
}

// ---------------------------------------------------------------------------
// Stat tile
// ---------------------------------------------------------------------------

function Stat({
  label: lbl,
  value,
  tone,
}: {
  label: string;
  value: string;
  tone?: "gain" | "loss";
}) {
  return (
    <div className="rounded-lg bg-muted/50 p-3">
      <dt className="text-xs text-muted-foreground">{lbl}</dt>
      <dd
        className={cn(
          "mt-1 text-sm font-semibold tabular-nums",
          tone === "gain" && "text-gain",
          tone === "loss" && "text-loss",
        )}
      >
        {value}
      </dd>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Tab bar
// ---------------------------------------------------------------------------

type TabId = "positions" | "orders" | "fills" | "journal";

function TabBar({
  active,
  onSelect,
  counts,
}: {
  active: TabId;
  onSelect: (t: TabId) => void;
  counts: Record<TabId, number>;
}) {
  return (
    <div className="flex gap-1 border-b pb-0">
      {(["positions", "orders", "fills", "journal"] as TabId[]).map((id) => (
        <button
          key={id}
          type="button"
          onClick={() => onSelect(id)}
          className={cn(
            "relative -mb-px flex items-center gap-1.5 border-b-2 px-4 py-2.5 text-sm font-medium transition-colors",
            active === id
              ? "border-primary text-foreground"
              : "border-transparent text-muted-foreground hover:text-foreground",
          )}
        >
          {id.charAt(0).toUpperCase() + id.slice(1)}
          {counts[id] > 0 && (
            <span
              className={cn(
                "rounded-full px-1.5 py-0.5 text-[10px] font-semibold tabular-nums",
                active === id ? "bg-primary/15 text-primary" : "bg-muted text-muted-foreground",
              )}
            >
              {counts[id]}
            </span>
          )}
        </button>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Status badge
// ---------------------------------------------------------------------------

const STATUS_VARIANT: Record<string, string> = {
  filled: "bg-gain/10 text-gain",
  pending: "bg-warn/10 text-warn",
  partially_filled: "bg-primary/10 text-primary",
  cancelled: "bg-muted text-muted-foreground",
  rejected: "bg-loss/10 text-loss",
};

function StatusBadge({ status }: { status: string }) {
  return (
    <span
      className={cn(
        "rounded px-1.5 py-0.5 text-[10px] font-medium capitalize",
        STATUS_VARIANT[status] ?? "bg-muted text-muted-foreground",
      )}
    >
      {status.replaceAll("_", " ")}
    </span>
  );
}

// ---------------------------------------------------------------------------
// PnL cell
// ---------------------------------------------------------------------------

function PnlCell({ paisa, pct }: { paisa: number; pct?: number }) {
  const tone = paisa > 0 ? "text-gain" : paisa < 0 ? "text-loss" : "text-muted-foreground";
  const arrow = paisa > 0 ? "▲" : paisa < 0 ? "▼" : "–";
  return (
    <div className={cn("tabular-nums text-right", tone)}>
      <span>
        {arrow} {formatRupees(Math.abs(paisa))}
      </span>
      {pct !== undefined && (
        <span className="ml-1.5 text-xs opacity-70">({(Math.abs(pct) * 100).toFixed(1)}%)</span>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Positions table
// ---------------------------------------------------------------------------

function PositionsTable({ account }: { account: PaperOverview }) {
  const [sort, toggleSort] = useSort("pnl");

  // Derive entry date and stop/target from fills + orders
  const entryDays = new Map<string, string>();
  for (const f of [...account.fills].reverse()) {
    if (f.side === "buy") entryDays.set(f.symbol, f.day);
  }
  const posLevels = new Map<string, { stop: number | null; target: number | null }>();
  for (const o of account.orders) {
    if (o.side === "buy" && !posLevels.has(o.symbol)) {
      posLevels.set(o.symbol, { stop: o.stop, target: o.target });
    }
  }

  type PositionRow = {
    symbol: string;
    ticker: string;
    entryDay: string;
    qty: number;
    avgEntry: number;
    stop: number | null;
    target: number | null;
    current: number;
    pnl: number;
    pnlPct: number;
  };

  const rows: PositionRow[] = account.positions.map((p) => {
    const avgEntry = p.quantity > 0 ? Math.round(p.cost / p.quantity) : 0;
    const currentValue = p.mark * p.quantity;
    const pnl = currentValue - p.cost;
    const pnlPct = p.cost > 0 ? pnl / p.cost : 0;
    const levels = posLevels.get(p.symbol);
    return {
      symbol: p.symbol,
      ticker: p.symbol.includes(":") ? p.symbol.split(":")[1]! : p.symbol,
      entryDay: entryDays.get(p.symbol) ?? p.day,
      qty: p.quantity,
      avgEntry,
      stop: levels?.stop ?? null,
      target: levels?.target ?? null,
      current: p.mark,
      pnl,
      pnlPct,
    };
  });

  const displayRows = sorted(rows, sort, (r, k) => {
    if (k === "ticker") return r.ticker;
    if (k === "entryDay") return r.entryDay;
    if (k === "qty") return r.qty;
    if (k === "avgEntry") return r.avgEntry;
    if (k === "stop") return r.stop ?? -Infinity;
    if (k === "target") return r.target ?? -Infinity;
    if (k === "current") return r.current;
    if (k === "pnl") return r.pnl;
    if (k === "pnlPct") return r.pnlPct;
    return "";
  });

  if (!rows.length) return <p className="py-6 text-sm text-muted-foreground">No open positions.</p>;

  return (
    <Table>
      <TableHeader>
        <TableRow>
          <SortHead label="Symbol" sortKey="ticker" sort={sort} onSort={toggleSort} />
          <SortHead label="Entry" sortKey="entryDay" sort={sort} onSort={toggleSort} />
          <SortHead
            label="Qty"
            sortKey="qty"
            sort={sort}
            onSort={toggleSort}
            className="text-right"
          />
          <SortHead
            label="Avg entry"
            sortKey="avgEntry"
            sort={sort}
            onSort={toggleSort}
            className="text-right"
          />
          <SortHead
            label="Stop"
            sortKey="stop"
            sort={sort}
            onSort={toggleSort}
            className="text-right"
          />
          <SortHead
            label="Target"
            sortKey="target"
            sort={sort}
            onSort={toggleSort}
            className="text-right"
          />
          <SortHead
            label="Current"
            sortKey="current"
            sort={sort}
            onSort={toggleSort}
            className="text-right"
          />
          <SortHead
            label="P&L"
            sortKey="pnl"
            sort={sort}
            onSort={toggleSort}
            className="text-right"
          />
        </TableRow>
      </TableHeader>
      <TableBody>
        {displayRows.map((r) => (
          <TableRow key={r.symbol}>
            <TableCell>
              <span className="font-medium">{r.ticker}</span>
              <span className="block text-xs text-muted-foreground">{r.symbol.split(":")[0]}</span>
            </TableCell>
            <TableCell className="text-xs text-muted-foreground">{r.entryDay}</TableCell>
            <TableCell className="text-right tabular-nums">{formatInt(r.qty)}</TableCell>
            <TableCell className="text-right tabular-nums">{formatRupees(r.avgEntry)}</TableCell>
            <TableCell className="text-right tabular-nums text-loss">
              {r.stop != null ? (
                formatRupees(r.stop)
              ) : (
                <span className="text-muted-foreground">—</span>
              )}
            </TableCell>
            <TableCell className="text-right tabular-nums text-gain">
              {r.target != null ? (
                formatRupees(r.target)
              ) : (
                <span className="text-muted-foreground">—</span>
              )}
            </TableCell>
            <TableCell className="text-right tabular-nums">{formatRupees(r.current)}</TableCell>
            <TableCell className="text-right">
              <PnlCell paisa={r.pnl} pct={r.pnlPct} />
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

// ---------------------------------------------------------------------------
// Orders table
// ---------------------------------------------------------------------------

function OrdersTable({
  account,
  locked,
  onCancel,
}: {
  account: PaperOverview;
  locked: boolean;
  onCancel: (id: number) => void;
}) {
  const [sort, toggleSort] = useSort("id");

  const displayRows = sorted(account.orders, sort, (o, k) => {
    if (k === "symbol") return o.symbol;
    if (k === "side") return o.side;
    if (k === "status") return o.status;
    if (k === "qty") return o.quantity;
    if (k === "id") return o.id;
    return "";
  });

  if (!account.orders.length)
    return <p className="py-6 text-sm text-muted-foreground">No orders.</p>;

  return (
    <Table>
      <TableHeader>
        <TableRow>
          <SortHead label="Symbol" sortKey="symbol" sort={sort} onSort={toggleSort} />
          <SortHead label="Side" sortKey="side" sort={sort} onSort={toggleSort} />
          <TableHead>Type</TableHead>
          <SortHead
            label="Qty"
            sortKey="qty"
            sort={sort}
            onSort={toggleSort}
            className="text-right"
          />
          <TableHead className="text-right">Filled</TableHead>
          <TableHead>Stop · Target</TableHead>
          <SortHead label="Status" sortKey="status" sort={sort} onSort={toggleSort} />
          <TableHead />
        </TableRow>
      </TableHeader>
      <TableBody>
        {displayRows.map((o) => (
          <TableRow key={o.id}>
            <TableCell>
              <span className="font-medium">
                {o.symbol.includes(":") ? o.symbol.split(":")[1] : o.symbol}
              </span>
            </TableCell>
            <TableCell className="capitalize">{o.side}</TableCell>
            <TableCell className="text-xs text-muted-foreground">
              {KINDS[o.kind as PaperKind] ?? o.kind}
            </TableCell>
            <TableCell className="text-right tabular-nums">{formatInt(o.quantity)}</TableCell>
            <TableCell className="text-right tabular-nums text-muted-foreground">
              {formatInt(o.filled)}
            </TableCell>
            <TableCell className="text-xs">
              {o.stop != null || o.target != null ? (
                <span className="tabular-nums">
                  <span className="text-loss">{o.stop != null ? formatRupees(o.stop) : "—"}</span>
                  <span className="text-muted-foreground"> · </span>
                  <span className="text-gain">
                    {o.target != null ? formatRupees(o.target) : "—"}
                  </span>
                </span>
              ) : (
                <span className="text-muted-foreground">—</span>
              )}
              {o.detail && (
                <span className="block max-w-48 truncate text-muted-foreground" title={o.detail}>
                  {o.detail}
                </span>
              )}
            </TableCell>
            <TableCell>
              <StatusBadge status={o.status} />
            </TableCell>
            <TableCell>
              {(o.status === "pending" || o.status === "partially_filled") && (
                <Button size="sm" variant="ghost" disabled={locked} onClick={() => onCancel(o.id)}>
                  Cancel
                </Button>
              )}
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

// ---------------------------------------------------------------------------
// Fills table
// ---------------------------------------------------------------------------

function FillsTable({ account }: { account: PaperOverview }) {
  const [sort, toggleSort] = useSort("id");

  const displayRows = sorted(account.fills, sort, (f, k) => {
    if (k === "day") return f.day;
    if (k === "symbol") return f.symbol;
    if (k === "side") return f.side;
    if (k === "qty") return f.quantity;
    if (k === "price") return f.price;
    if (k === "realized") return f.realized ?? -Infinity;
    if (k === "id") return f.id;
    return "";
  });

  if (!account.fills.length)
    return <p className="py-6 text-sm text-muted-foreground">No simulated fills yet.</p>;

  return (
    <Table>
      <TableHeader>
        <TableRow>
          <SortHead label="Session" sortKey="day" sort={sort} onSort={toggleSort} />
          <SortHead label="Symbol" sortKey="symbol" sort={sort} onSort={toggleSort} />
          <SortHead label="Side" sortKey="side" sort={sort} onSort={toggleSort} />
          <SortHead
            label="Qty"
            sortKey="qty"
            sort={sort}
            onSort={toggleSort}
            className="text-right"
          />
          <SortHead
            label="Price"
            sortKey="price"
            sort={sort}
            onSort={toggleSort}
            className="text-right"
          />
          <TableHead className="text-right">Fees</TableHead>
          <SortHead
            label="Realized P&L"
            sortKey="realized"
            sort={sort}
            onSort={toggleSort}
            className="text-right"
          />
        </TableRow>
      </TableHeader>
      <TableBody>
        {displayRows.map((f) => (
          <TableRow key={f.id}>
            <TableCell className="text-xs text-muted-foreground">{f.day}</TableCell>
            <TableCell>
              <span className="font-medium">
                {f.symbol.includes(":") ? f.symbol.split(":")[1] : f.symbol}
              </span>
            </TableCell>
            <TableCell>
              <span
                className={cn(
                  "text-xs font-medium capitalize",
                  f.side === "buy" ? "text-gain" : "text-loss",
                )}
              >
                {f.side}
              </span>
            </TableCell>
            <TableCell className="text-right tabular-nums">{formatInt(f.quantity)}</TableCell>
            <TableCell className="text-right tabular-nums">{formatRupees(f.price)}</TableCell>
            <TableCell className="text-right tabular-nums">
              <details>
                <summary className="cursor-pointer text-xs">{formatRupees(f.fees)}</summary>
                <ul className="mt-1 space-y-0.5 text-xs text-muted-foreground">
                  {f.charges.map(({ name, amount }) => (
                    <li key={name} className="whitespace-nowrap capitalize">
                      {name.replaceAll("_", " ")} · {formatRupees(amount)}
                    </li>
                  ))}
                </ul>
              </details>
            </TableCell>
            <TableCell className="text-right">
              {f.realized === null ? (
                <span className="text-muted-foreground">—</span>
              ) : (
                <PnlCell paisa={f.realized} />
              )}
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

// ---------------------------------------------------------------------------
// Journal tab
// ---------------------------------------------------------------------------

type JournalCardProps = {
  entry: JournalEntry | null;
  symbol: string;
  openDay: string;
  pnlPaisa: number | null;
  status: "open" | "closed";
  accountId: number;
  token: string;
  onSaved: () => void;
};

function JournalCard({
  entry,
  symbol,
  openDay,
  pnlPaisa,
  status,
  accountId,
  token,
  onSaved,
}: JournalCardProps) {
  const [mode, setMode] = useState<"view" | "edit-thesis" | "edit-review">("view");
  const [draft, setDraft] = useState("");
  const ticker = symbol.includes(":") ? symbol.split(":")[1]! : symbol;

  const save = useMutation({
    mutationFn: ({ thesis, review }: { thesis: string | null; review: string | null }) =>
      upsertJournalEntry(accountId, symbol, openDay, thesis, review, token),
    onSuccess: () => {
      setMode("view");
      onSaved();
    },
  });

  function startEdit(field: "thesis" | "review") {
    setDraft(field === "thesis" ? (entry?.thesis ?? "") : (entry?.review ?? ""));
    setMode(field === "thesis" ? "edit-thesis" : "edit-review");
  }

  function submit(field: "thesis" | "review") {
    const val = draft.trim();
    if (!val) return;
    save.mutate({
      thesis: field === "thesis" ? val : null,
      review: field === "review" ? val : null,
    });
  }

  const pnlColor =
    pnlPaisa === null
      ? ""
      : pnlPaisa > 0
        ? "text-gain"
        : pnlPaisa < 0
          ? "text-loss"
          : "text-muted-foreground";
  const pnlArrow = pnlPaisa === null ? "" : pnlPaisa > 0 ? "▲" : pnlPaisa < 0 ? "▼" : "–";

  return (
    <div className="rounded-xl border bg-card overflow-hidden">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 border-b">
        <div className="flex items-center gap-2 flex-wrap">
          <span className="font-semibold">{ticker}</span>
          <span className="text-xs text-muted-foreground">{openDay}</span>
          <span
            className={cn(
              "rounded px-1.5 py-0.5 text-[10px] font-medium",
              status === "open" ? "bg-primary/10 text-primary" : "bg-muted text-muted-foreground",
            )}
          >
            {status}
          </span>
        </div>
        {pnlPaisa !== null && (
          <span className={cn("text-sm font-semibold tabular-nums", pnlColor)}>
            {pnlArrow} {formatRupees(Math.abs(pnlPaisa))}
          </span>
        )}
      </div>

      <div className="divide-y">
        {/* Thesis section */}
        <div className="px-4 py-3">
          <div className="flex items-center justify-between gap-2 mb-1.5">
            <p className="text-xs font-semibold uppercase tracking-widest text-primary">Thesis</p>
            {mode !== "edit-thesis" && (
              <button
                type="button"
                onClick={() => startEdit("thesis")}
                className="text-xs text-muted-foreground hover:text-foreground"
                disabled={!token}
              >
                {entry?.thesis ? "Edit" : "+ Add thesis"}
              </button>
            )}
          </div>
          {mode === "edit-thesis" ? (
            <div className="space-y-2">
              <textarea
                className="w-full rounded-md border bg-background px-3 py-2 text-sm resize-none focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
                rows={3}
                maxLength={1000}
                placeholder="Why are you entering this trade? What's the setup?"
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                autoFocus
              />
              <div className="flex gap-2">
                <Button
                  size="sm"
                  disabled={!draft.trim() || save.isPending}
                  onClick={() => submit("thesis")}
                >
                  Save
                </Button>
                <Button size="sm" variant="ghost" onClick={() => setMode("view")}>
                  Cancel
                </Button>
              </div>
              {save.isError && <p className="text-xs text-loss">{save.error.message}</p>}
            </div>
          ) : entry?.thesis ? (
            <p className="text-sm leading-relaxed">{entry.thesis}</p>
          ) : (
            <p className="text-sm text-muted-foreground italic">No thesis logged yet.</p>
          )}
        </div>

        {/* Review section — only shown for closed trades */}
        {status === "closed" && (
          <div className="px-4 py-3">
            <div className="flex items-center justify-between gap-2 mb-1.5">
              <p className="text-xs font-semibold uppercase tracking-widest text-muted-foreground">
                Post-trade review
              </p>
              {mode !== "edit-review" && (
                <button
                  type="button"
                  onClick={() => startEdit("review")}
                  className="text-xs text-muted-foreground hover:text-foreground"
                  disabled={!token}
                >
                  {entry?.review ? "Edit" : "+ Add review"}
                </button>
              )}
            </div>
            {mode === "edit-review" ? (
              <div className="space-y-2">
                <textarea
                  className="w-full rounded-md border bg-background px-3 py-2 text-sm resize-none focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
                  rows={3}
                  maxLength={1000}
                  placeholder="What actually happened? Did it play out as expected? What would you do differently?"
                  value={draft}
                  onChange={(e) => setDraft(e.target.value)}
                  autoFocus
                />
                <div className="flex gap-2">
                  <Button
                    size="sm"
                    disabled={!draft.trim() || save.isPending}
                    onClick={() => submit("review")}
                  >
                    Save
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => setMode("view")}>
                    Cancel
                  </Button>
                </div>
                {save.isError && <p className="text-xs text-loss">{save.error.message}</p>}
              </div>
            ) : entry?.review ? (
              <p className="text-sm leading-relaxed">{entry.review}</p>
            ) : (
              <p className="text-sm text-muted-foreground italic">No post-trade review yet.</p>
            )}
          </div>
        )}

        {/* Decision quality — the user's own judgement of the DECISION, not the P&L. */}
        <DecisionQualitySection
          entry={entry}
          symbol={symbol}
          openDay={openDay}
          accountId={accountId}
          token={token}
          onSaved={onSaved}
        />

        {/* Timed evidence timeline — append-only, contemporaneous reasoning. */}
        {entry && (
          <JournalEvidenceSection journalId={entry.id} accountId={accountId} token={token} />
        )}
      </div>
    </div>
  );
}

function DecisionQualitySection({
  entry,
  symbol,
  openDay,
  accountId,
  token,
  onSaved,
}: {
  entry: JournalEntry | null;
  symbol: string;
  openDay: string;
  accountId: number;
  token: string;
  onSaved: () => void;
}) {
  const [editing, setEditing] = useState(false);
  const [quality, setQuality] = useState<DecisionQuality>(entry?.decision_quality ?? "neutral");
  const [note, setNote] = useState(entry?.decision_quality_note ?? "");

  const save = useMutation({
    mutationFn: () =>
      upsertJournalEntry(
        accountId,
        symbol,
        openDay,
        null,
        null,
        token,
        quality,
        note.trim() || null,
      ),
    onSuccess: () => {
      setEditing(false);
      onSaved();
    },
  });

  const qualityColor: Record<DecisionQuality, string> = {
    good: "text-gain",
    neutral: "text-muted-foreground",
    poor: "text-loss",
  };

  return (
    <div className="px-4 py-3">
      <div className="flex items-center justify-between gap-2 mb-1.5">
        <p className="text-xs font-semibold uppercase tracking-widest text-muted-foreground">
          Decision quality
        </p>
        {!editing && (
          <button
            type="button"
            onClick={() => setEditing(true)}
            className="text-xs text-muted-foreground hover:text-foreground"
            disabled={!token}
          >
            {entry?.decision_quality ? "Edit" : "+ Rate the decision"}
          </button>
        )}
      </div>
      {editing ? (
        <div className="space-y-2">
          <p className="text-xs text-muted-foreground">
            Judge whether you followed your own process at the time — a good decision can still lose
            money, and a lucky one can still win.
          </p>
          <div className="flex gap-2">
            {(["good", "neutral", "poor"] as DecisionQuality[]).map((q) => (
              <button
                key={q}
                type="button"
                onClick={() => setQuality(q)}
                className={cn(
                  "rounded-md border px-2.5 py-1 text-xs capitalize",
                  quality === q ? "border-primary bg-primary/10" : "border-transparent",
                )}
              >
                {q}
              </button>
            ))}
          </div>
          <textarea
            className="w-full rounded-md border bg-background px-3 py-2 text-sm resize-none focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
            rows={2}
            maxLength={1000}
            placeholder="Why this rating? (optional)"
            value={note}
            onChange={(e) => setNote(e.target.value)}
          />
          <div className="flex gap-2">
            <Button size="sm" disabled={save.isPending} onClick={() => save.mutate()}>
              Save
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>
              Cancel
            </Button>
          </div>
          {save.isError && <p className="text-xs text-loss">{save.error.message}</p>}
        </div>
      ) : entry?.decision_quality ? (
        <div className="space-y-1">
          <p className={cn("text-sm font-medium capitalize", qualityColor[entry.decision_quality])}>
            {entry.decision_quality}
          </p>
          {entry.decision_quality_note && (
            <p className="text-sm text-muted-foreground leading-relaxed">
              {entry.decision_quality_note}
            </p>
          )}
        </div>
      ) : (
        <p className="text-sm text-muted-foreground italic">Not rated yet.</p>
      )}
    </div>
  );
}

function JournalEvidenceSection({
  journalId,
  accountId,
  token,
}: {
  journalId: number;
  accountId: number;
  token: string;
}) {
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState("");
  const client = useQueryClient();
  const queryKey = ["paper-journal-evidence", accountId, journalId];

  const evidenceQuery = useQuery({
    queryKey,
    queryFn: () => fetchJournalEvidence(accountId, journalId),
    enabled: open,
    retry: false,
  });

  const add = useMutation({
    mutationFn: () => addJournalEvidence(accountId, journalId, "manual", note.trim(), token),
    onSuccess: () => {
      setNote("");
      void client.invalidateQueries({ queryKey });
    },
  });

  return (
    <div className="px-4 py-3">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="text-xs font-semibold uppercase tracking-widest text-muted-foreground hover:text-foreground"
      >
        {open ? "Hide" : "Show"} evidence timeline
      </button>
      {open && (
        <div className="mt-2 space-y-2">
          {evidenceQuery.isPending && <p className="text-xs text-muted-foreground">Loading…</p>}
          {evidenceQuery.data?.map((e) => (
            <div key={e.id} className="text-xs border-l-2 pl-2">
              <span className="text-muted-foreground">{e.captured_at}</span>{" "}
              <span className="font-medium">[{e.source}]</span> {e.note}
            </div>
          ))}
          {evidenceQuery.data?.length === 0 && (
            <p className="text-xs text-muted-foreground italic">No evidence captured yet.</p>
          )}
          {token && (
            <div className="flex gap-2">
              <input
                className={field}
                placeholder="Add a timed note (e.g. what you saw just now)"
                value={note}
                onChange={(e) => setNote(e.target.value)}
              />
              <Button
                size="sm"
                disabled={!note.trim() || add.isPending}
                onClick={() => add.mutate()}
              >
                Add
              </Button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function MissedOpportunitiesPanel({ accountId }: { accountId: number }) {
  const query = useQuery({
    queryKey: ["paper-missed-opportunities", accountId],
    queryFn: () => fetchMissedOpportunities(accountId),
    retry: false,
  });

  if (query.isPending || query.error) return null;
  const { entries, note } = query.data;
  if (!entries.length) return null;

  return (
    <div className="rounded-xl border bg-card p-4 space-y-2">
      <p className="text-xs font-semibold uppercase tracking-widest text-warn">
        Missed opportunities
      </p>
      <p className="text-xs text-muted-foreground">
        Confirmed scanner signals never journalled for this account — a deliberately-skipped signal
        looks the same as a missed one.
      </p>
      {note && <p className="text-xs text-muted-foreground italic">{note}</p>}
      <ul className="space-y-1">
        {entries.map((e) => (
          <li key={`${e.symbol}::${e.signal_day}`} className="text-sm">
            <span className="font-medium">{e.symbol}</span>{" "}
            <span className="text-muted-foreground">on {e.signal_day}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function JournalTab({
  account,
  accountId,
  token,
}: {
  account: PaperOverview;
  accountId: number;
  token: string;
}) {
  const client = useQueryClient();

  const journalQuery = useQuery({
    queryKey: ["paper-journal", accountId],
    queryFn: () => fetchJournal(accountId),
    retry: false,
  });

  function refetch() {
    void client.invalidateQueries({ queryKey: ["paper-journal", accountId] });
  }

  if (journalQuery.isPending)
    return (
      <p role="status" className="py-6 text-sm text-muted-foreground">
        Loading journal…
      </p>
    );
  if (journalQuery.error)
    return (
      <p role="alert" className="text-sm text-loss">
        {journalQuery.error.message}
      </p>
    );

  const entries = journalQuery.data;
  const entryMap = new Map(entries.map((e) => [`${e.symbol}::${e.open_day}`, e]));

  // Build trade list: open positions + fills-based closed trades
  type TradeRow = {
    symbol: string;
    openDay: string;
    pnl: number | null;
    status: "open" | "closed";
  };

  const openSymbols = new Set(account.positions.map((p) => p.symbol));

  // Derive open day from first buy fill per symbol
  const firstBuyDay = new Map<string, string>();
  for (const f of [...account.fills].sort((a, b) => a.day.localeCompare(b.day))) {
    if (f.side === "buy" && !firstBuyDay.has(f.symbol)) {
      firstBuyDay.set(f.symbol, f.day);
    }
  }

  // Closed trades: fills with realized P&L (sell side only), unique by symbol+openDay
  const closedMap = new Map<string, TradeRow>();
  for (const f of account.fills) {
    if (f.side === "sell" && f.realized !== null) {
      const openDay = firstBuyDay.get(f.symbol) ?? f.day;
      const key = `${f.symbol}::${openDay}`;
      const existing = closedMap.get(key);
      closedMap.set(key, {
        symbol: f.symbol,
        openDay,
        pnl: (existing?.pnl ?? 0) + f.realized,
        status: "closed",
      });
    }
  }

  // Open trades (from current positions)
  const openRows: TradeRow[] = account.positions.map((p) => ({
    symbol: p.symbol,
    openDay: firstBuyDay.get(p.symbol) ?? p.day,
    pnl: null,
    status: "open",
  }));

  // Closed trades — exclude symbols still open
  const closedRows: TradeRow[] = [...closedMap.values()].filter((r) => !openSymbols.has(r.symbol));

  const allTrades = [...openRows, ...closedRows].sort((a, b) => b.openDay.localeCompare(a.openDay));

  if (!allTrades.length) {
    return (
      <div className="space-y-3">
        <MissedOpportunitiesPanel accountId={accountId} />
        <div className="py-10 text-center space-y-1">
          <p className="text-sm font-medium">No trades to journal yet.</p>
          <p className="text-xs text-muted-foreground">
            Journal entries appear here once you have open positions or closed trades.
          </p>
        </div>
      </div>
    );
  }

  const needsThesis = allTrades.filter(
    (t) => !entryMap.get(`${t.symbol}::${t.openDay}`)?.thesis,
  ).length;

  return (
    <div className="space-y-3">
      <MissedOpportunitiesPanel accountId={accountId} />
      {!token && (
        <p className="text-xs text-muted-foreground">
          Enter your admin token above to log thesis and reviews.
        </p>
      )}
      {needsThesis > 0 && (
        <p className="text-xs text-warn">
          {needsThesis} trade{needsThesis > 1 ? "s" : ""} without a thesis — log your reasoning
          before you forget.
        </p>
      )}
      <div className="space-y-3">
        {allTrades.map((t) => (
          <JournalCard
            key={`${t.symbol}::${t.openDay}`}
            entry={entryMap.get(`${t.symbol}::${t.openDay}`) ?? null}
            symbol={t.symbol}
            openDay={t.openDay}
            pnlPaisa={t.pnl}
            status={t.status}
            accountId={accountId}
            token={token}
            onSaved={refetch}
          />
        ))}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Main workspace
// ---------------------------------------------------------------------------

export function PaperWorkspace({ symbol }: { symbol?: string }) {
  const client = useQueryClient();
  const listing = useQuery({ queryKey: ["paper-accounts"], queryFn: paperAccounts, retry: false });
  const [selected, select] = useState<number | null>(null);
  const [token, setToken] = useState("");
  const [pending, setPending] = useState(false);
  const [notice, setNotice] = useState<{ error: boolean; text: string } | null>(null);
  const [activeTab, setActiveTab] = useState<TabId>("positions");
  const accountId = selected ?? listing.data?.accounts[0]?.id ?? null;
  const accountQuery = useQuery({
    queryKey: ["paper-overview", accountId],
    enabled: accountId !== null,
    queryFn: () => paperOverview(accountId!),
    retry: false,
    refetchInterval: 60_000,
  });
  const account = accountQuery.data;
  const [showNew, setShowNew] = useState(false);
  const [name, setName] = useState("Paper practice");
  const [start, setStart] = useState("");
  const [acctMode, setAcctMode] = useState<PaperMode | null>(null);
  const showCreate = showNew || listing.data?.accounts.length === 0;
  const blocked = listing.data?.paused || listing.data?.killed;
  const locked = pending || !token.trim();

  async function act(action: () => Promise<unknown>, success: string) {
    if (locked) return false;
    setPending(true);
    setNotice(null);
    try {
      await action();
      setNotice({ error: false, text: success });
      await Promise.all([
        client.invalidateQueries({ queryKey: ["paper-accounts"] }),
        client.invalidateQueries({ queryKey: ["paper-overview"] }),
      ]);
      return true;
    } catch (error) {
      setNotice({
        error: true,
        text: error instanceof Error ? error.message : "Paper action failed.",
      });
      return false;
    } finally {
      setPending(false);
    }
  }

  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const day = start || listing.data?.newest;
    if (!day) return;
    await act(async () => {
      const created = await createPaper(
        name,
        day,
        acctMode ?? listing.data?.defaultMode ?? "learning",
        token.trim(),
      );
      select(created.id);
      setShowNew(false);
    }, "Replay account created.");
  }

  if (listing.isPending) return <p role="status">Loading paper accounts…</p>;
  if (listing.error)
    return (
      <p role="alert" className="text-loss">
        {listing.error.message}
      </p>
    );

  const books = listing.data.accounts;

  return (
    <div className="space-y-4">
      {/* Top bar: account selector + token */}
      <div className={`${PANEL} flex flex-wrap items-end gap-3`}>
        {books.length > 0 && (
          <label className={label}>
            Account
            <select
              className={field}
              value={accountId ?? ""}
              onChange={(e) => {
                select(Number(e.target.value));
                setNotice(null);
              }}
              disabled={pending}
            >
              {books.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name}
                </option>
              ))}
            </select>
          </label>
        )}
        {books.length > 0 && (
          <Button
            variant="outline"
            size="sm"
            onClick={() => setShowNew(!showNew)}
            disabled={pending}
          >
            {showNew ? "Cancel" : "+ New account"}
          </Button>
        )}
        <label className={`${label} min-w-44 md:ml-auto`}>
          Admin token
          <input
            className={field}
            type="password"
            autoComplete="off"
            placeholder="Required to act"
            value={token}
            onChange={(e) => setToken(e.target.value)}
          />
        </label>
        {token && (
          <Button variant="ghost" size="sm" onClick={() => setToken("")} disabled={pending}>
            Clear
          </Button>
        )}
      </div>

      {/* Notices */}
      {notice && (
        <p
          className={`text-sm ${notice.error ? "text-loss" : "text-muted-foreground"}`}
          role={notice.error ? "alert" : "status"}
        >
          {notice.text}
        </p>
      )}

      {/* Create account form */}
      {showCreate && (
        <form onSubmit={create} className={`${PANEL} space-y-3`}>
          <h2 className="font-semibold">Start a replay</h2>
          <p className="text-sm text-muted-foreground">
            {listing.data.oldest
              ? `Finalized archive · ${listing.data.oldest} to ${listing.data.newest}`
              : "No verified NSE archive sessions are available."}
          </p>
          <div className="flex flex-wrap items-end gap-3">
            <label className={label}>
              Name
              <input
                className={field}
                maxLength={60}
                value={name}
                onChange={(e) => setName(e.target.value)}
                required
              />
            </label>
            <label className={label}>
              Start date
              <input
                className={field}
                type="date"
                value={start || listing.data.newest || ""}
                min={listing.data.oldest ?? undefined}
                max={listing.data.newest ?? undefined}
                onChange={(e) => setStart(e.target.value)}
                required
              />
            </label>
            <label className={label}>
              Mode
              <select
                className={field}
                value={acctMode ?? listing.data.defaultMode}
                onChange={(e) => setAcctMode(e.target.value as PaperMode)}
              >
                <option value="learning">Learning</option>
                <option value="realistic">Realistic</option>
              </select>
            </label>
            <Button type="submit" disabled={locked || !listing.data.newest}>
              Create account
            </Button>
          </div>
        </form>
      )}

      {accountQuery.error && (
        <p role="alert" className="text-sm text-loss">
          {accountQuery.error.message}
        </p>
      )}
      {accountQuery.isFetching && !account && accountId !== null && (
        <p role="status">Loading paper account…</p>
      )}

      {account && (
        <>
          {/* Portfolio header */}
          <section className={`${PANEL} space-y-4`} aria-label="Paper portfolio">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <div className="flex items-center gap-2">
                  <h2 className="font-semibold">{account.account.name}</h2>
                  <Badge variant="outline" className="text-xs">
                    {account.account.mode === "learning" ? "Learning" : "Realistic"}
                  </Badge>
                  <span className="inline-flex items-center gap-1 rounded-full bg-primary/10 px-2.5 py-0.5 text-xs font-medium text-primary">
                    Auto-managed
                  </span>
                </div>
                <p className="mt-1 text-sm text-muted-foreground">
                  {account.account.cursor
                    ? `After close of ${account.account.cursor}`
                    : `Before session ${account.account.start}`}
                  {blocked && <span className="ml-2 text-warn">· Paper trading paused</span>}
                </p>
              </div>
              <Sheet>
                <SheetTrigger asChild>
                  <Button variant="outline" disabled={locked || !!blocked}>
                    Queue order
                  </Button>
                </SheetTrigger>
                <SheetContent className="w-full overflow-y-auto sm:max-w-md">
                  <SheetHeader>
                    <SheetTitle>Queue a paper order</SheetTitle>
                  </SheetHeader>
                  <div className="mt-4">
                    <OrderForm
                      key={account.account.id}
                      symbol={symbol}
                      account={account}
                      locked={locked || !!blocked}
                      queue={async (key, order) => {
                        return act(
                          () => queuePaper(account.account.id, key, order, token.trim()),
                          "Paper order queued. It will be evaluated automatically.",
                        );
                      }}
                      onSuccess={() => {}}
                    />
                  </div>
                  <div className="mt-4">
                    <SheetClose asChild>
                      <Button variant="ghost" className="w-full">
                        Close
                      </Button>
                    </SheetClose>
                  </div>
                </SheetContent>
              </Sheet>
            </div>

            {/* Stats */}
            <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <Stat label="Cash" value={formatRupees(account.account.cash)} />
              <Stat label="Total value" value={formatRupees(account.equity)} />
              <Stat
                label="Realized P&L"
                value={formatRupees(account.account.realized)}
                tone={
                  account.account.realized > 0
                    ? "gain"
                    : account.account.realized < 0
                      ? "loss"
                      : undefined
                }
              />
              <Stat
                label="Unrealized P&L"
                value={formatRupees(account.unrealized)}
                tone={account.unrealized > 0 ? "gain" : account.unrealized < 0 ? "loss" : undefined}
              />
            </dl>
          </section>

          {/* Tabbed tables */}
          <div className={PANEL}>
            <TabBar
              active={activeTab}
              onSelect={setActiveTab}
              counts={{
                positions: account.positions.length,
                orders: account.orders.length,
                fills: account.fills.length,
                journal:
                  account.positions.length +
                  account.fills.filter((f) => f.side === "sell" && f.realized !== null).length,
              }}
            />
            <div className="mt-4">
              {activeTab === "positions" && <PositionsTable account={account} />}
              {activeTab === "orders" && (
                <OrdersTable
                  account={account}
                  locked={locked}
                  onCancel={(id) =>
                    void act(
                      () => cancelPaper(account.account.id, id, token.trim()),
                      "Order cancelled.",
                    )
                  }
                />
              )}
              {activeTab === "fills" && <FillsTable account={account} />}
              {activeTab === "journal" && (
                <JournalTab account={account} accountId={account.account.id} token={token.trim()} />
              )}
            </div>
          </div>
        </>
      )}

      {/* Paper controls — collapsed by default */}
      {listing.data && (
        <details className={PANEL}>
          <summary className="cursor-pointer text-sm font-semibold">Paper controls</summary>
          <p className="my-2 text-sm text-muted-foreground">
            Pause and kill switch apply to all accounts. Requires admin token.
          </p>
          <div className="flex flex-wrap gap-2">
            <Button
              variant="outline"
              disabled={locked}
              onClick={() =>
                void act(
                  () => paperControls({ paused: !listing.data.paused }, token.trim()),
                  listing.data.paused ? "Paper pause cleared." : "Paper trading paused.",
                )
              }
            >
              {listing.data.paused ? "Clear pause" : "Pause paper trading"}
            </Button>
            <Button
              variant="outline"
              disabled={locked}
              onClick={() =>
                void act(
                  () => paperControls({ killed: !listing.data.killed }, token.trim()),
                  listing.data.killed ? "Paper kill switch cleared." : "Paper kill switch enabled.",
                )
              }
            >
              {listing.data.killed ? "Clear kill switch" : "Enable kill switch"}
            </Button>
          </div>
        </details>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Order form (unchanged)
// ---------------------------------------------------------------------------

type Order = Parameters<typeof queuePaper>[2];
function OrderForm({
  symbol,
  account,
  locked,
  queue,
  onSuccess,
}: {
  symbol?: string;
  account: PaperOverview;
  locked: boolean;
  queue: (id: string, order: Order) => Promise<boolean>;
  onSuccess?: () => void;
}) {
  const [input, setInput] = useState(symbol ?? "NSE:RELIANCE");
  const symbols = useQuery({ queryKey: ["symbols"], queryFn: fetchSymbols, staleTime: 300_000 });
  const [side, setSide] = useState<PaperSide>("buy");
  const [kind, setKind] = useState<PaperKind>("market");
  const [quantity, setQuantity] = useState("1");
  const [limit, setLimit] = useState("");
  const [trigger, setTrigger] = useState("");
  const [stop, setStop] = useState("");
  const [target, setTarget] = useState("");
  const [error, setError] = useState<string | null>(null);
  const intent = useRef<{ fingerprint: string; key: string } | null>(null);
  const hasLimit = kind === "limit" || kind === "gtt";
  const hasTrigger = kind === "stop_market" || kind === "gtt";
  let estimated: number | null = null;
  try {
    const entry = hasLimit ? paperPrice(limit) : hasTrigger ? paperPrice(trigger) : null;
    const protection = side === "buy" ? paperPrice(stop) : null;
    if (entry && protection && entry > protection && /^\d{1,7}$/.test(quantity))
      estimated = (entry - protection) * Number(quantity);
  } catch {
    // form validates on submit
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    try {
      const ticker = input.trim().toUpperCase();
      const order: Order = {
        symbol: ticker.includes(":") ? ticker : `NSE:${ticker}`,
        side,
        kind,
        quantity: Number(quantity),
        limit_paisa: hasLimit ? paperPrice(limit) : null,
        trigger_paisa: hasTrigger ? paperPrice(trigger) : null,
        risk_stop_paisa: side === "buy" ? paperPrice(stop) : null,
        risk_target_paisa: side === "buy" ? paperPrice(target) : null,
      };
      const fingerprint = JSON.stringify(order);
      if (intent.current?.fingerprint !== fingerprint)
        intent.current = { fingerprint, key: crypto.randomUUID() };
      if (await queue(intent.current.key, order)) {
        intent.current = null;
        onSuccess?.();
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Check the order fields.");
    }
  }

  return (
    <form onSubmit={submit} className="grid gap-4">
      <label className={label}>
        NSE symbol
        <input
          value={input}
          className={field}
          maxLength={68}
          list="paper-equity-symbols"
          onChange={(e) => setInput(e.target.value)}
          required
        />
        <datalist id="paper-equity-symbols">
          {symbols.data
            ?.filter((item) => item.exchange === "NSE" && item.kind === "equity")
            .map((item) => (
              <option key={item.symbol} value={item.symbol} />
            ))}
        </datalist>
      </label>
      {symbols.error && (
        <p className="text-xs text-muted-foreground">
          Stock search is unavailable. Enter an NSE symbol manually.
        </p>
      )}
      <div className="grid grid-cols-2 gap-2">
        <label className={label}>
          Side
          <select
            className={field}
            value={side}
            onChange={(e) => setSide(e.target.value as PaperSide)}
          >
            <option value="buy">Buy</option>
            <option value="sell">Sell holdings</option>
          </select>
        </label>
        <label className={label}>
          Shares
          <input
            className={field}
            type="number"
            min="1"
            max="1000000"
            step="1"
            value={quantity}
            onChange={(e) => setQuantity(e.target.value)}
            required
          />
        </label>
      </div>
      <label className={label}>
        Order type
        <select
          className={field}
          value={kind}
          onChange={(e) => setKind(e.target.value as PaperKind)}
        >
          {Object.entries(KINDS).map(([key, name]) => (
            <option key={key} value={key}>
              {name}
            </option>
          ))}
        </select>
      </label>
      {hasLimit && (
        <label className={label}>
          Limit price (₹)
          <input
            className={field}
            inputMode="decimal"
            value={limit}
            onChange={(e) => setLimit(e.target.value)}
            required
          />
        </label>
      )}
      {hasTrigger && (
        <label className={label}>
          Trigger price (₹)
          <input
            className={field}
            inputMode="decimal"
            value={trigger}
            onChange={(e) => setTrigger(e.target.value)}
            required
          />
        </label>
      )}
      {side === "buy" && (
        <div className="grid grid-cols-2 gap-2">
          <label className={label}>
            Risk stop (₹)
            <input
              className={field}
              inputMode="decimal"
              value={stop}
              onChange={(e) => setStop(e.target.value)}
              required={account.account.mode === "realistic"}
            />
          </label>
          <label className={label}>
            Risk target (₹)
            <input
              className={field}
              inputMode="decimal"
              value={target}
              onChange={(e) => setTarget(e.target.value)}
              required={account.account.mode === "realistic"}
            />
          </label>
        </div>
      )}
      <p className="text-xs text-muted-foreground">
        {estimated !== null ? `Indicative stop risk ${formatRupees(estimated)} before costs. ` : ""}
        Risk levels are used for sizing checks. Queue a sell order to close a holding.
      </p>
      <p className="text-xs text-muted-foreground">
        Modelled slippage {account.slippageBps} bps · Up to {formatPct(account.volumeBps / 100, 2)}{" "}
        of session volume · Simulated fees
      </p>
      {error && (
        <p role="alert" className="text-sm text-loss">
          {error}
        </p>
      )}
      <Button type="submit" disabled={locked}>
        Queue paper order
      </Button>
    </form>
  );
}
