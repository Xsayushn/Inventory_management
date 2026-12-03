import { openDB, type DBSchema, type IDBPDatabase } from "idb";
import type {
  ComponentOut,
  ComponentRequestOut,
  OfflinePendingEvent,
  OfflineSyncEventResult,
  OrderOut,
} from "../types";

interface MetaEntry {
  key: string;
  value: unknown;
}

interface SyncHistoryEntry extends OfflineSyncEventResult {
  id?: number;
  synced_at: string;
}

interface InventoryDBSchema extends DBSchema {
  meta: {
    key: string;
    value: MetaEntry;
  };
  components: {
    key: number;
    value: ComponentOut;
  };
  orders: {
    key: number;
    value: OrderOut;
  };
  requests: {
    key: number;
    value: ComponentRequestOut;
  };
  pendingEvents: {
    key: string;
    value: OfflinePendingEvent;
  };
  syncResults: {
    key: number;
    value: SyncHistoryEntry;
  };
}

const DB_NAME = "indus_qr_inventory_db";
const DB_VERSION = 1;

let dbPromise: Promise<IDBPDatabase<InventoryDBSchema>> | null = null;

export function getOfflineDb(): Promise<IDBPDatabase<InventoryDBSchema>> {
  if (!dbPromise) {
    dbPromise = openDB<InventoryDBSchema>(DB_NAME, DB_VERSION, {
      upgrade(db) {
        if (!db.objectStoreNames.contains("meta")) {
          db.createObjectStore("meta", { keyPath: "key" });
        }
        if (!db.objectStoreNames.contains("components")) {
          db.createObjectStore("components", { keyPath: "id" });
        }
        if (!db.objectStoreNames.contains("orders")) {
          db.createObjectStore("orders", { keyPath: "id" });
        }
        if (!db.objectStoreNames.contains("requests")) {
          db.createObjectStore("requests", { keyPath: "id" });
        }
        if (!db.objectStoreNames.contains("pendingEvents")) {
          db.createObjectStore("pendingEvents", { keyPath: "client_transaction_uuid" });
        }
        if (!db.objectStoreNames.contains("syncResults")) {
          db.createObjectStore("syncResults", { keyPath: "id", autoIncrement: true });
        }
      },
    });
  }
  return dbPromise;
}

export async function getMeta<T>(key: string): Promise<T | null> {
  const db = await getOfflineDb();
  const row = await db.get("meta", key);
  return row ? (row.value as T) : null;
}

export async function setMeta<T>(key: string, value: T): Promise<void> {
  const db = await getOfflineDb();
  await db.put("meta", { key, value });
}

export async function getOrCreateDeviceId(): Promise<string> {
  const existing = await getMeta<string>("device_id");
  if (existing) {
    return existing;
  }
  const generated =
    typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
      ? `pwa-${crypto.randomUUID()}`
      : `pwa-${Date.now()}-${Math.random().toString(16).slice(2)}`;
  await setMeta("device_id", generated);
  return generated;
}

export async function cachePublicJwk(jwk: JsonWebKey): Promise<void> {
  await setMeta("qr_public_jwk", jwk);
}

export async function getCachedPublicJwk(): Promise<JsonWebKey | null> {
  return getMeta<JsonWebKey>("qr_public_jwk");
}

export async function cacheComponents(items: ComponentOut[]): Promise<void> {
  const db = await getOfflineDb();
  const tx = db.transaction("components", "readwrite");
  await tx.store.clear();
  for (const item of items) {
    await tx.store.put(item);
  }
  await tx.done;
}

export async function getCachedComponents(): Promise<ComponentOut[]> {
  const db = await getOfflineDb();
  return db.getAll("components");
}

export async function cacheOrders(orders: OrderOut[]): Promise<void> {
  const db = await getOfflineDb();
  const tx = db.transaction("orders", "readwrite");
  await tx.store.clear();
  for (const order of orders) {
    await tx.store.put(order);
  }
  await tx.done;
  await setMeta("orders_cached_at", new Date().toISOString());
}

export async function getCachedOrders(): Promise<OrderOut[]> {
  const db = await getOfflineDb();
  return db.getAll("orders");
}

export async function getCachedOrderById(orderId: number): Promise<OrderOut | null> {
  const db = await getOfflineDb();
  const item = await db.get("orders", orderId);
  return item ?? null;
}

export async function cacheRequests(requests: ComponentRequestOut[]): Promise<void> {
  const db = await getOfflineDb();
  const tx = db.transaction("requests", "readwrite");
  await tx.store.clear();
  for (const req of requests) {
    await tx.store.put(req);
  }
  await tx.done;
}

export async function getCachedRequests(): Promise<ComponentRequestOut[]> {
  const db = await getOfflineDb();
  return db.getAll("requests");
}

export async function enqueueOfflineEvent(event: OfflinePendingEvent): Promise<void> {
  const db = await getOfflineDb();
  await db.put("pendingEvents", event);
}

export async function getPendingOfflineEvents(): Promise<OfflinePendingEvent[]> {
  const db = await getOfflineDb();
  return db.getAll("pendingEvents");
}

export async function removePendingOfflineEvent(uuid: string): Promise<void> {
  const db = await getOfflineDb();
  await db.delete("pendingEvents", uuid);
}

export async function recordSyncHistory(results: OfflineSyncEventResult[]): Promise<void> {
  const db = await getOfflineDb();
  const tx = db.transaction("syncResults", "readwrite");
  const now = new Date().toISOString();
  for (const r of results) {
    await tx.store.add({ ...r, synced_at: now });
  }
  await tx.done;
}

export async function clearOfflineUserStores(): Promise<void> {
  const db = await getOfflineDb();
  await Promise.all([
    db.clear("orders"),
    db.clear("requests"),
    db.clear("components"),
  ]);
}
