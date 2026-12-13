"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import {
  type CategoryPreference,
  type Delivery,
  type DeliveryStatus,
  fetchDeliveries,
  fetchNotificationStatus,
  fetchPreferences,
  fetchQuietHours,
  sendTestNotification,
  updatePreference,
  updateQuietHours,
} from "@/lib/telegram";
import { formatIstDateTime } from "@/lib/format";

const DELIVERY_LABEL: Record<DeliveryStatus, { text: string; className: string }> = {
  sent: { text: "▲ sent", className: "text-gain" },
  failed: { text: "✕ failed", className: "text-loss" },
  suppressed_disabled: { text: "– category off", className: "text-muted-foreground" },
  suppressed_quiet_hours: { text: "– quiet hours", className: "text-warn" },
  suppressed_dedup: { text: "– cooldown", className: "text-warn" },
};

function PreferencesTable({ token }: { token: string }) {
  const client = useQueryClient();
  const prefs = useQuery({ queryKey: ["telegram-preferences"], queryFn: fetchPreferences });
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function toggle(pref: CategoryPreference) {
    if (!token.trim()) {
      setError("Enter the Admin API token to change preferences.");
      return;
    }
    setBusy(pref.category);
    setError(null);
    try {
      await updatePreference(pref.category, token.trim(), { enabled: !pref.enabled });
      await client.invalidateQueries({ queryKey: ["telegram-preferences"] });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't update the preference.");
    } finally {
      setBusy(null);
    }
  }

  if (prefs.isPending) return <p className="text-sm text-muted-foreground">Loading…</p>;
  if (prefs.isError || !prefs.data)
    return <p className="text-sm text-loss">Preferences unavailable.</p>;

  return (
    <div className="flex flex-col gap-2">
      <table className="w-full text-sm">
        <thead className="text-left text-muted-foreground">
          <tr>
            <th className="py-1">Category</th>
            <th className="py-1">Cooldown</th>
            <th className="py-1">Status</th>
            <th className="py-1" />
          </tr>
        </thead>
        <tbody>
          {prefs.data.map((p) => (
            <tr key={p.category} className="border-t">
              <td className="py-1.5">
                {p.category}
                {p.critical && (
                  <span className="ml-2 text-xs text-warn" title="Never suppressed">
                    critical
                  </span>
                )}
              </td>
              <td className="py-1.5 text-muted-foreground">
                {p.cooldownMinutes > 0 ? `${p.cooldownMinutes}m` : "–"}
              </td>
              <td className={`py-1.5 ${p.enabled ? "text-gain" : "text-muted-foreground"}`}>
                {p.enabled ? "▲ on" : "– off"}
              </td>
              <td className="py-1.5 text-right">
                {!p.critical && (
                  <button
                    type="button"
                    onClick={() => toggle(p)}
                    disabled={busy === p.category}
                    className="rounded border px-2 py-0.5 text-xs disabled:opacity-50"
                  >
                    {p.enabled ? "Disable" : "Enable"}
                  </button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {error && <p className="text-xs text-loss">{error}</p>}
    </div>
  );
}

function QuietHoursEditor({ token }: { token: string }) {
  const client = useQueryClient();
  const quiet = useQuery({ queryKey: ["telegram-quiet-hours"], queryFn: fetchQuietHours });
  const [start, setStart] = useState("22:00");
  const [end, setEnd] = useState("07:00");
  const [enabled, setEnabled] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!quiet.data) return;
    setStart(quiet.data.startTime.slice(0, 5));
    setEnd(quiet.data.endTime.slice(0, 5));
    setEnabled(quiet.data.enabled);
  }, [quiet.data]);

  async function save() {
    if (!token.trim()) {
      setError("Enter the Admin API token to change quiet hours.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await updateQuietHours(token.trim(), {
        enabled,
        startTime: `${start}:00`,
        endTime: `${end}:00`,
      });
      await client.invalidateQueries({ queryKey: ["telegram-quiet-hours"] });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't update quiet hours.");
    } finally {
      setBusy(false);
    }
  }

  if (quiet.isPending) return <p className="text-sm text-muted-foreground">Loading…</p>;

  return (
    <div className="flex flex-wrap items-end gap-3 text-sm">
      <label className="flex items-center gap-2">
        <input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} />
        Quiet hours enabled
      </label>
      <label className="flex flex-col gap-1">
        From (IST)
        <input
          type="time"
          value={start}
          onChange={(e) => setStart(e.target.value)}
          className="h-8 rounded-md border bg-background px-2"
        />
      </label>
      <label className="flex flex-col gap-1">
        To (IST)
        <input
          type="time"
          value={end}
          onChange={(e) => setEnd(e.target.value)}
          className="h-8 rounded-md border bg-background px-2"
        />
      </label>
      <button
        type="button"
        onClick={save}
        disabled={busy}
        className="rounded border px-3 py-1 disabled:opacity-50"
      >
        {busy ? "Saving…" : "Save"}
      </button>
      <p className="w-full text-xs text-muted-foreground">
        Critical categories (risk alerts, system alerts, recovery updates) are never held back by
        quiet hours.
      </p>
      {error && <p className="w-full text-xs text-loss">{error}</p>}
    </div>
  );
}

function DeliveryRow({ d }: { d: Delivery }) {
  const label = DELIVERY_LABEL[d.status];
  return (
    <tr className="border-t">
      <td className="py-1.5 text-muted-foreground">{formatIstDateTime(d.sentAt)}</td>
      <td className="py-1.5">{d.category}</td>
      <td className={`py-1.5 ${label.className}`}>{label.text}</td>
      <td className="py-1.5 text-muted-foreground">{d.summary}</td>
    </tr>
  );
}

function DeliveryHistory() {
  const deliveries = useQuery({
    queryKey: ["telegram-deliveries"],
    queryFn: () => fetchDeliveries(50),
    refetchInterval: 60_000,
  });
  if (deliveries.isPending) return <p className="text-sm text-muted-foreground">Loading…</p>;
  if (deliveries.isError || !deliveries.data)
    return <p className="text-sm text-loss">Delivery history unavailable.</p>;
  if (deliveries.data.length === 0)
    return <p className="text-sm text-muted-foreground">No deliveries recorded yet.</p>;
  return (
    <div className="max-h-64 overflow-y-auto">
      <table className="w-full text-sm">
        <thead className="sticky top-0 bg-card text-left text-muted-foreground">
          <tr>
            <th className="py-1">When</th>
            <th className="py-1">Category</th>
            <th className="py-1">Result</th>
            <th className="py-1">Summary</th>
          </tr>
        </thead>
        <tbody>
          {deliveries.data.map((d, i) => (
            <DeliveryRow key={`${d.sentAt}-${i}`} d={d} />
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function TelegramPanel() {
  const [token, setToken] = useState("");
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const client = useQueryClient();
  const status = useQuery({
    queryKey: ["notifications-status"],
    queryFn: fetchNotificationStatus,
  });

  async function sendTest() {
    setBusy(true);
    setMessage(null);
    try {
      const ok = await sendTestNotification(token.trim());
      setMessage(
        ok ? "Test message sent." : "Test delivery failed. Check the server configuration.",
      );
      await client.invalidateQueries({ queryKey: ["notifications-status"] });
      await client.invalidateQueries({ queryKey: ["telegram-deliveries"] });
    } catch {
      setMessage("Test delivery could not be confirmed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col gap-5 text-sm">
      <div className="flex flex-col gap-3">
        <p>
          {status.isPending
            ? "Checking configuration…"
            : status.isError || !status.data
              ? "Configuration status unavailable."
              : status.data.telegramConfigured
                ? status.data.deliveryVerified
                  ? "Telegram configured. Delivery has been verified by a successful send."
                  : "Telegram configured. Delivery has not been verified yet."
                : "Telegram is not configured on the server."}
        </p>
        <label className="flex max-w-md flex-col gap-1">
          Admin API token
          <input
            type="password"
            autoComplete="off"
            value={token}
            onChange={(e) => setToken(e.target.value)}
            className="h-9 rounded-md border bg-background px-3"
          />
        </label>
        <div>
          <button
            type="button"
            onClick={sendTest}
            disabled={!status.data?.telegramConfigured || !token.trim() || busy}
            className="rounded border px-3 py-1 disabled:opacity-50"
          >
            {busy ? "Sending…" : "Send test notification"}
          </button>
        </div>
        {message && <p role="status">{message}</p>}
      </div>

      <div>
        <h3 className="mb-2 font-medium">Category subscriptions</h3>
        <PreferencesTable token={token} />
      </div>

      <div>
        <h3 className="mb-2 font-medium">Quiet hours</h3>
        <QuietHoursEditor token={token} />
      </div>

      <div>
        <h3 className="mb-2 font-medium">Delivery history</h3>
        <DeliveryHistory />
      </div>
    </div>
  );
}
