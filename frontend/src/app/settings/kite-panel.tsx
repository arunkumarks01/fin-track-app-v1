"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { FormEvent } from "react";

import {
  fetchKiteStatus,
  fetchLoginUrl,
  logoutKite,
  saveKiteCredentials,
  type KiteState,
} from "@/lib/admin";
import { formatIstDateTime } from "@/lib/format";

const LABEL: Record<KiteState, { text: string; className: string }> = {
  connected: { text: "▲ connected", className: "text-gain" },
  expired: { text: "▼ expired", className: "text-warn" },
  disconnected: { text: "▼ not logged in", className: "text-warn" },
  not_configured: { text: "✕ not configured", className: "text-loss" },
};

export function KitePanel() {
  const kite = useQuery({
    queryKey: ["kite-status"],
    queryFn: () => fetchKiteStatus(),
    refetchInterval: 30_000,
  });
  const [loginError, setLoginError] = useState<string | null>(null);
  const [loggingOut, setLoggingOut] = useState(false);
  const [logoutError, setLogoutError] = useState<string | null>(null);
  const [logoutMessage, setLogoutMessage] = useState<string | null>(null);
  const client = useQueryClient();
  const [apiKey, setApiKey] = useState("");
  const [apiSecret, setApiSecret] = useState("");
  const [adminToken, setAdminToken] = useState("");
  const [saving, setSaving] = useState(false);
  const [saveMessage, setSaveMessage] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);

  async function saveCredentials(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaving(true);
    setSaveError(null);
    setSaveMessage(null);
    try {
      await saveKiteCredentials(apiKey, apiSecret, adminToken.trim());
      setApiKey("");
      setApiSecret("");
      setSaveMessage("Credentials saved. Log in to Kite again to refresh the session.");
      await client.invalidateQueries({ queryKey: ["kite-status"] });
    } catch (error) {
      setSaveError(error instanceof Error ? error.message : "Couldn't save Kite credentials.");
    } finally {
      setSaving(false);
    }
  }

  async function login() {
    setLoginError(null);
    try {
      // a fresh URL every time: it carries a one-time state nonce the callback checks
      window.open(await fetchLoginUrl(), "_blank", "noopener");
    } catch {
      setLoginError("Couldn't get a login link from the backend.");
    }
  }

  async function logout() {
    setLogoutError(null);
    setLogoutMessage(null);
    const token = adminToken.trim();
    if (!token) {
      setLogoutError("Enter the Admin API token above first, then log out.");
      return;
    }
    setLoggingOut(true);
    try {
      const { remoteInvalidated } = await logoutKite(token);
      setLogoutMessage(
        remoteInvalidated
          ? "Logged out — the Kite session was also invalidated on Zerodha's side."
          : "Logged out locally. Zerodha's side couldn't be reached to invalidate it remotely.",
      );
      await client.invalidateQueries({ queryKey: ["kite-status"] });
    } catch (error) {
      setLogoutError(error instanceof Error ? error.message : "Couldn't log out of Kite.");
    } finally {
      setLoggingOut(false);
    }
  }

  if (kite.isPending) return <p className="text-muted-foreground">Checking Kite session…</p>;
  if (kite.error) {
    return (
      <p role="alert" className="text-loss">
        ✕ Couldn&apos;t read the Kite session — treat it as not connected.
      </p>
    );
  }
  const k = kite.data;
  const style = LABEL[k.status];
  return (
    <div className="flex flex-col gap-3 text-sm">
      <form onSubmit={saveCredentials} className="flex flex-col gap-3 border-b pb-4">
        <p className="text-muted-foreground">
          Update the Kite Connect app credentials. Saved values are never shown. If you change the
          Admin API token later, save these credentials again.
        </p>
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="flex flex-col gap-1">
            API key
            <input
              required
              autoComplete="off"
              value={apiKey}
              onChange={(e) => setApiKey(e.target.value)}
              className="h-9 rounded-md border bg-background px-3"
            />
          </label>
          <label className="flex flex-col gap-1">
            API secret
            <input
              required
              type="password"
              autoComplete="new-password"
              value={apiSecret}
              onChange={(e) => setApiSecret(e.target.value)}
              className="h-9 rounded-md border bg-background px-3"
            />
          </label>
        </div>
        <label className="flex max-w-md flex-col gap-1">
          Admin API token
          <input
            required
            type="password"
            autoComplete="off"
            value={adminToken}
            onChange={(e) => setAdminToken(e.target.value)}
            className="h-9 rounded-md border bg-background px-3"
          />
        </label>
        <div>
          <button
            type="submit"
            disabled={saving}
            className="rounded border border-primary px-3 py-1 text-primary hover:bg-accent disabled:opacity-50"
          >
            {saving ? "Saving…" : "Save credentials"}
          </button>
        </div>
        {saveMessage && (
          <p role="status" className="text-gain">
            {saveMessage}
          </p>
        )}
        {saveError && (
          <p role="alert" className="text-loss">
            {saveError}
          </p>
        )}
      </form>
      <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-1">
        <dt className="text-muted-foreground">Session</dt>
        <dd className={style.className}>{style.text}</dd>
        {k.userId && (
          <>
            <dt className="text-muted-foreground">User</dt>
            <dd>{k.userId}</dd>
          </>
        )}
        {k.expiresAt && (
          <>
            <dt className="text-muted-foreground">
              {k.status === "connected" ? "Expires" : "Expired"}
            </dt>
            <dd>
              {formatIstDateTime(k.expiresAt)}
              {k.hoursLeft !== null && ` · ${k.hoursLeft.toFixed(1)} h left`}
            </dd>
          </>
        )}
      </dl>
      {k.status !== "not_configured" && (
        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            onClick={login}
            className="rounded border border-primary px-3 py-1 text-primary hover:bg-accent"
          >
            {k.status === "connected" ? "Log in again" : "Log in to Kite"}
          </button>
          <span className="text-muted-foreground">Opens Kite in a new tab; you sign in there.</span>
        </div>
      )}
      {loginError && (
        <p role="alert" className="text-loss">
          ✕ {loginError}
        </p>
      )}
      {(k.status === "connected" || k.status === "expired") && (
        <div className="flex flex-wrap items-center gap-3 border-t pt-3">
          <button
            type="button"
            onClick={logout}
            disabled={loggingOut}
            className="rounded border border-loss px-3 py-1 text-loss hover:bg-accent disabled:opacity-50"
          >
            {loggingOut ? "Logging out…" : "Log out of Kite"}
          </button>
          <span className="text-muted-foreground">
            Uses the Admin API token above. Clears the session here and on Zerodha&apos;s side —
            useful before switching to a different Zerodha account.
          </span>
        </div>
      )}
      {logoutMessage && (
        <p role="status" className="text-gain">
          {logoutMessage}
        </p>
      )}
      {logoutError && (
        <p role="alert" className="text-loss">
          ✕ {logoutError}
        </p>
      )}
    </div>
  );
}
