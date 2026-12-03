import type {
  OfflineSyncBatchResponse,
  OfflineSyncEventInput,
  OrderOut,
  QRVerifyResponse,
  UserOut,
} from "../types";
import { ApiError, authApi, componentsApi, ordersApi, requestsApi } from "./api";
import { verifyQrOffline } from "./offlineCrypto";
import {
  cacheComponents,
  cacheOrders,
  cachePublicJwk,
  cacheRequests,
  enqueueOfflineEvent,
  getCachedOrders,
  getCachedPublicJwk,
  getOrCreateDeviceId,
  getPendingOfflineEvents,
  recordSyncHistory,
  removePendingOfflineEvent,
} from "./offlineDb";

function generateUuid(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `tx-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

/**
 * Fetches latest orders, components, requests, and ES256 public JWK when online
 * and saves them locally inside IndexedDB so offline QR scans stay verifiable.
 */
export async function refreshOfflineSnapshot(forceOfflineMode = false): Promise<void> {
  if (forceOfflineMode || !navigator.onLine) {
    return;
  }
  const [pkResp, components, orders, requests] = await Promise.all([
    authApi.publicKey(),
    componentsApi.list(),
    ordersApi.list(),
    requestsApi.list(),
  ]);
  await Promise.all([
    cachePublicJwk(pkResp.jwk),
    cacheComponents(components),
    cacheOrders(orders),
    cacheRequests(requests),
  ]);
}

/**
 * Validates a QR token online when connected, or falls back transparently to
 * IndexedDB + WebCrypto ES256 signature verification when offline.
 */
export async function verifyQrSmart(params: {
  qrToken: string;
  currentUser: UserOut;
  forceOfflineMode: boolean;
}): Promise<{ result: QRVerifyResponse; verifiedOffline: boolean }> {
  if (!params.forceOfflineMode && navigator.onLine) {
    try {
      const online = await ordersApi.verifyQr(params.qrToken);
      return { result: online, verifiedOffline: false };
    } catch (err) {
      if (err instanceof ApiError) {
        throw err;
      }
      // Network failure -> fall through cleanly to offline WebCrypto verifier
    }
  }

  const [publicJwk, cachedOrders, pendingEvents] = await Promise.all([
    getCachedPublicJwk(),
    getCachedOrders(),
    getPendingOfflineEvents(),
  ]);

  let matchedOrder: OrderOut | null = null;
  try {
    const parts = params.qrToken.trim().split(".");
    if (parts.length === 3 && parts[1]) {
      const padded =
        parts[1].replace(/-/g, "+").replace(/_/g, "/") +
        "=".repeat((4 - (parts[1].length % 4)) % 4);
      const parsed = JSON.parse(atob(padded)) as { oid?: number };
      if (typeof parsed.oid === "number") {
        matchedOrder = cachedOrders.find((o) => o.id === parsed.oid) ?? null;
      }
    }
  } catch {
    matchedOrder = null;
  }

  const offlineRes = await verifyQrOffline({
    qrToken: params.qrToken,
    publicJwk,
    cachedOrder: matchedOrder,
    currentUser: params.currentUser,
    pendingEvents,
  });
  return { result: offlineRes, verifiedOffline: true };
}

/**
 * Executes a Dispatch or Delivery Confirmation immediately when online,
 * OR atomically queues an idempotent UUID event into IndexedDB when offline.
 */
export async function submitOrderScanAction(params: {
  actionType: "DISPATCH" | "DELIVERY_CONFIRM";
  order: OrderOut;
  qrToken: string;
  quantity: number;
  notes?: string;
  currentUser: UserOut;
  forceOfflineMode: boolean;
}): Promise<{ mode: "ONLINE" | "OFFLINE_QUEUED"; message: string }> {
  const deviceId = await getOrCreateDeviceId();
  const txUuid = generateUuid();
  const nowIso = new Date().toISOString();

  const queueLocally = async (): Promise<{ mode: "OFFLINE_QUEUED"; message: string }> => {
    const existingQueue = await getPendingOfflineEvents();
    const alreadyQueued = existingQueue.some(
      (item) => item.order_id === params.order.id && item.event_type === params.actionType
    );
    if (alreadyQueued) {
      throw new Error(
        `Duplicate ${params.actionType} blocked locally: already queued for sync on ${params.order.order_number}.`
      );
    }

    await enqueueOfflineEvent({
      client_transaction_uuid: txUuid,
      event_type: params.actionType,
      order_id: params.order.id,
      order_number: params.order.order_number,
      component_name: params.order.component_name,
      qr_token: params.qrToken,
      quantity: params.quantity,
      notes: params.notes,
      device_id: deviceId,
      client_timestamp: nowIso,
      user_id: params.currentUser.id,
    });
    return {
      mode: "OFFLINE_QUEUED",
      message: `Saved offline (${txUuid.slice(0, 8)}). Will auto-sync when online.`,
    };
  };

  if (params.forceOfflineMode || !navigator.onLine) {
    return queueLocally();
  }

  try {
    if (params.actionType === "DISPATCH") {
      await ordersApi.dispatch(params.order.id, {
        qr_token: params.qrToken,
        dispatched_quantity: params.quantity,
        notes: params.notes,
        device_id: deviceId,
        device_transaction_id: txUuid,
        client_timestamp: nowIso,
      });
      return {
        mode: "ONLINE",
        message: `Order ${params.order.order_number} marked DISPATCHED in PostgreSQL.`,
      };
    }

    await ordersApi.confirmDelivery(params.order.id, {
      qr_token: params.qrToken,
      confirmed_quantity: params.quantity,
      notes: params.notes,
      device_id: deviceId,
      device_transaction_id: txUuid,
      client_timestamp: nowIso,
    });
    return {
      mode: "ONLINE",
      message: `Delivery confirmed for ${params.order.order_number} -> COMPLETED.`,
    };
  } catch (err) {
    if (err instanceof ApiError) {
      throw err;
    }
    return queueLocally();
  }
}

/**
 * Flushes all pending IndexedDB offline events for the current user to `/api/sync/events`.
 */
export async function flushPendingOfflineQueue(
  currentUserId: number
): Promise<OfflineSyncBatchResponse | null> {
  const allPending = await getPendingOfflineEvents();
  const userPending = allPending.filter((ev) => ev.user_id === currentUserId);
  if (userPending.length === 0) {
    return null;
  }

  const payload: OfflineSyncEventInput[] = userPending.map((ev) => ({
    client_transaction_uuid: ev.client_transaction_uuid,
    event_type: ev.event_type,
    qr_token: ev.qr_token,
    quantity: ev.quantity,
    notes: ev.notes,
    device_id: ev.device_id,
    client_timestamp: ev.client_timestamp,
  }));

  const response = await ordersApi.syncEvents(payload);
  await recordSyncHistory(response.results);

  for (const res of response.results) {
    await removePendingOfflineEvent(res.client_transaction_uuid);
  }
  return response;
}
