/**
 * Telegram alert management contracts: /api/notifications/*.
 * Parsed strictly: an unexpected shape is an error, never a guessed value (honest surfaces).
 */
export class TelegramContractError extends Error {}

type Rec = Record<string, unknown>;

function isRecord(v: unknown): v is Rec {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}

function fail(what: string): never {
  throw new TelegramContractError(`notifications contract: ${what}`);
}

function rec(v: unknown, what: string): Rec {
  return isRecord(v) ? v : fail(what);
}

function arr(v: unknown, what: string): unknown[] {
  return Array.isArray(v) ? v : fail(what);
}

function str(v: unknown, what: string): string {
  return typeof v === "string" ? v : fail(what);
}

function bool(v: unknown, what: string): boolean {
  return typeof v === "boolean" ? v : fail(what);
}

function int(v: unknown, what: string): number {
  return typeof v === "number" && Number.isInteger(v) ? v : fail(what);
}

function optStr(v: unknown, what: string): string | null {
  return v === null || v === undefined ? null : str(v, what);
}

// --- Status -----------------------------------------------------------------------------

export type NotificationStatus = {
  telegramConfigured: boolean;
  deliveryVerified: boolean;
};

export function parseStatus(body: unknown): NotificationStatus {
  const b = rec(body, "status");
  return {
    telegramConfigured: bool(b.telegram_configured, "telegram_configured"),
    deliveryVerified: bool(b.delivery_verified, "delivery_verified"),
  };
}

// --- Preferences --------------------------------------------------------------------------

export type CategoryPreference = {
  category: string;
  enabled: boolean;
  cooldownMinutes: number;
  critical: boolean;
};

export function parsePreferences(body: unknown): CategoryPreference[] {
  const b = rec(body, "preferences");
  return arr(b.categories, "categories").map((v, i) => {
    const c = rec(v, `categories[${i}]`);
    return {
      category: str(c.category, "category"),
      enabled: bool(c.enabled, "enabled"),
      cooldownMinutes: int(c.cooldown_minutes, "cooldown_minutes"),
      critical: bool(c.critical, "critical"),
    };
  });
}

export function parsePreference(body: unknown): Omit<CategoryPreference, "critical"> {
  const b = rec(body, "preference");
  return {
    category: str(b.category, "category"),
    enabled: bool(b.enabled, "enabled"),
    cooldownMinutes: int(b.cooldown_minutes, "cooldown_minutes"),
  };
}

// --- Quiet hours --------------------------------------------------------------------------

export type QuietHours = {
  enabled: boolean;
  startTime: string;
  endTime: string;
};

export function parseQuietHours(body: unknown): QuietHours {
  const b = rec(body, "quiet hours");
  return {
    enabled: bool(b.enabled, "enabled"),
    startTime: str(b.start_time, "start_time"),
    endTime: str(b.end_time, "end_time"),
  };
}

// --- Delivery ledger ----------------------------------------------------------------------

export type DeliveryStatus =
  "sent" | "failed" | "suppressed_disabled" | "suppressed_quiet_hours" | "suppressed_dedup";

const DELIVERY_STATUSES: readonly DeliveryStatus[] = [
  "sent",
  "failed",
  "suppressed_disabled",
  "suppressed_quiet_hours",
  "suppressed_dedup",
];

function deliveryStatus(v: unknown, what: string): DeliveryStatus {
  const s = str(v, what);
  return (DELIVERY_STATUSES as readonly string[]).includes(s) ? (s as DeliveryStatus) : fail(what);
}

export type Delivery = {
  category: string;
  sentAt: string;
  status: DeliveryStatus;
  critical: boolean;
  dedupeKey: string | null;
  summary: string;
};

export function parseDeliveries(body: unknown): Delivery[] {
  const b = rec(body, "deliveries");
  return arr(b.deliveries, "deliveries").map((v, i) => {
    const d = rec(v, `deliveries[${i}]`);
    return {
      category: str(d.category, "category"),
      sentAt: str(d.sent_at, "sent_at"),
      status: deliveryStatus(d.status, "status"),
      critical: bool(d.critical, "critical"),
      dedupeKey: optStr(d.dedupe_key, "dedupe_key"),
      summary: str(d.summary, "summary"),
    };
  });
}

// --- Fetchers (same-origin /api/*, rewritten to BACKEND_URL by Next) ----------------------

async function getJson(path: string): Promise<unknown> {
  const response = await fetch(path, { cache: "no-store" });
  if (!response.ok) fail(`${path} returned ${response.status}`);
  return (await response.json()) as unknown;
}

async function mutateJson(
  path: string,
  method: "PUT" | "POST",
  token: string,
  body?: unknown,
): Promise<unknown> {
  const response = await fetch(path, {
    method,
    headers: {
      Authorization: `Bearer ${token}`,
      ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
    },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (!response.ok) {
    const text = await response.text().catch(() => "");
    throw new Error(text || `${path} returned ${response.status}`);
  }
  return (await response.json()) as unknown;
}

export async function fetchNotificationStatus(): Promise<NotificationStatus> {
  return parseStatus(await getJson("/api/notifications/status"));
}

export async function fetchPreferences(): Promise<CategoryPreference[]> {
  return parsePreferences(await getJson("/api/notifications/preferences"));
}

export async function updatePreference(
  category: string,
  token: string,
  update: { enabled?: boolean; cooldownMinutes?: number },
): Promise<Omit<CategoryPreference, "critical">> {
  return parsePreference(
    await mutateJson(
      `/api/notifications/preferences/${encodeURIComponent(category)}`,
      "PUT",
      token,
      {
        enabled: update.enabled,
        cooldown_minutes: update.cooldownMinutes,
      },
    ),
  );
}

export async function fetchQuietHours(): Promise<QuietHours> {
  return parseQuietHours(await getJson("/api/notifications/quiet-hours"));
}

export async function updateQuietHours(token: string, value: QuietHours): Promise<QuietHours> {
  return parseQuietHours(
    await mutateJson("/api/notifications/quiet-hours", "PUT", token, {
      enabled: value.enabled,
      start_time: value.startTime,
      end_time: value.endTime,
    }),
  );
}

export async function fetchDeliveries(limit = 50): Promise<Delivery[]> {
  return parseDeliveries(await getJson(`/api/notifications/deliveries?limit=${limit}`));
}

export async function sendTestNotification(token: string): Promise<boolean> {
  const response = await fetch("/api/notifications/telegram/test", {
    method: "POST",
    headers: { Authorization: `Bearer ${token}` },
  });
  return response.ok;
}
