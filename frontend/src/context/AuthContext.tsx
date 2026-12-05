import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import type {
  ComponentOut,
  ComponentRequestOut,
  NotificationOut,
  OfflinePendingEvent,
  OfflineSyncBatchResponse,
  OrderOut,
  UserOut,
} from "../types";
import {
  API_BASE_URL,
  AUTH_SESSION_EXPIRED_EVENT,
  authApi,
  clearAuthSession,
  getStoredToken,
  getStoredUser,
  reportsApi,
  saveAuthSession,
} from "../lib/api";
import {
  clearOfflineUserStores,
  getCachedComponents,
  getCachedOrders,
  getCachedRequests,
  getPendingOfflineEvents,
} from "../lib/offlineDb";
import { flushPendingOfflineQueue, refreshOfflineSnapshot } from "../lib/syncEngine";

interface AuthContextValue {
  user: UserOut | null;
  loading: boolean;
  isOnline: boolean;
  forceOfflineMode: boolean;
  setForceOfflineMode: (val: boolean) => void;
  pendingEvents: OfflinePendingEvent[];
  cachedComponents: ComponentOut[];
  cachedOrders: OrderOut[];
  cachedRequests: ComponentRequestOut[];
  notifications: NotificationOut[];
  unreadCount: number;
  lastSyncMessage: string | null;
  syncing: boolean;
  dataRevision: number;
  loginUser: (email: string, password: string) => Promise<void>;
  registerUser: (payload: {
    full_name: string;
    email: string;
    password: string;
    employee_code?: string;
    department?: string;
  }) => Promise<void>;
  logout: () => Promise<void>;
  syncNow: () => Promise<OfflineSyncBatchResponse | null>;
  refreshData: () => Promise<void>;
  markNotificationRead: (id: number) => Promise<void>;
  markAllNotificationsRead: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<UserOut | null>(() => getStoredUser());
  const [loading, setLoading] = useState(true);
  const [isOnline, setIsOnline] = useState<boolean>(() => navigator.onLine);
  const [forceOfflineMode, setForceOfflineModeState] = useState<boolean>(
    () => localStorage.getItem("indus_qr_force_offline") === "1"
  );
  const [pendingEvents, setPendingEvents] = useState<OfflinePendingEvent[]>([]);
  const [cachedComponents, setCachedComponents] = useState<ComponentOut[]>([]);
  const [cachedOrders, setCachedOrders] = useState<OrderOut[]>([]);
  const [cachedRequests, setCachedRequests] = useState<ComponentRequestOut[]>([]);
  const [notifications, setNotifications] = useState<NotificationOut[]>([]);
  const [lastSyncMessage, setLastSyncMessage] = useState<string | null>(null);
  const [syncing, setSyncing] = useState(false);
  const [dataRevision, setDataRevision] = useState(0);

  const loadLocalStores = useCallback(async (userId: number | null) => {
    const [comps, ords, reqs, pending] = await Promise.all([
      getCachedComponents(),
      getCachedOrders(),
      getCachedRequests(),
      getPendingOfflineEvents(),
    ]);
    setCachedComponents(comps);
    setCachedOrders(ords);
    setCachedRequests(reqs);
    setPendingEvents(userId ? pending.filter((p) => p.user_id === userId) : []);
  }, []);

  const refreshData = useCallback(async () => {
    const activeUser = getStoredUser();
    if (!activeUser) {
      return;
    }
    if (!forceOfflineMode && navigator.onLine) {
      try {
        await refreshOfflineSnapshot(false);
        const notes = await reportsApi.notifications();
        setNotifications(notes);
      } catch {
        // Fallback smoothly to IndexedDB cache when unreachable
      }
    }
    await loadLocalStores(activeUser.id);
    setDataRevision((n) => n + 1);
  }, [forceOfflineMode, loadLocalStores]);

  const syncNow = useCallback(async (): Promise<OfflineSyncBatchResponse | null> => {
    const activeUser = getStoredUser();
    if (!activeUser || forceOfflineMode || !navigator.onLine) {
      return null;
    }
    setSyncing(true);
    try {
      const result = await flushPendingOfflineQueue(activeUser.id);
      if (result) {
        setLastSyncMessage(
          `Synced offline queue: ${result.applied_count} applied, ${result.duplicate_count} duplicate ignored, ${result.conflict_count} conflict, ${result.rejected_count} rejected.`
        );
      }
      await refreshData();
      return result;
    } finally {
      setSyncing(false);
    }
  }, [forceOfflineMode, refreshData]);

  const setForceOfflineMode = (val: boolean) => {
    localStorage.setItem("indus_qr_force_offline", val ? "1" : "0");
    setForceOfflineModeState(val);
  };

  useEffect(() => {
    const onOnline = () => setIsOnline(true);
    const onOffline = () => setIsOnline(false);
    window.addEventListener("online", onOnline);
    window.addEventListener("offline", onOffline);
    return () => {
      window.removeEventListener("online", onOnline);
      window.removeEventListener("offline", onOffline);
    };
  }, []);

  // A 401 from an authenticated API call means the saved bearer token cannot
  // be used anymore (for example, after it expires or the server secret changes).
  // Return to login while keeping IndexedDB data and any queued offline actions.
  useEffect(() => {
    const onAuthSessionExpired = () => {
      clearAuthSession();
      setUser(null);
      setNotifications([]);
    };
    window.addEventListener(AUTH_SESSION_EXPIRED_EVENT, onAuthSessionExpired);
    return () => window.removeEventListener(AUTH_SESSION_EXPIRED_EVENT, onAuthSessionExpired);
  }, []);

  // Bootstrap authenticated user session + local IndexedDB snapshot
  useEffect(() => {
    let mounted = true;
    const init = async () => {
      const token = getStoredToken();
      const storedUser = getStoredUser();
      if (!token || !storedUser) {
        if (mounted) setLoading(false);
        return;
      }

      if (navigator.onLine) {
        try {
          const freshUser = await authApi.me();
          saveAuthSession(token, freshUser);
          if (mounted) setUser(freshUser);
        } catch {
          // Preserve cached session if temporarily offline
        }
      }
      await loadLocalStores(storedUser.id);
      if (mounted) {
        setLoading(false);
        void refreshData();
      }
    };
    void init();
    return () => {
      mounted = false;
    };
  }, [loadLocalStores, refreshData]);

  // Automatic background sync when connection returns or force-offline switches off
  useEffect(() => {
    if (user && isOnline && !forceOfflineMode) {
      void syncNow();
    }
  }, [user, isOnline, forceOfflineMode, syncNow]);

  // Real-time WebSocket subscription while online
  useEffect(() => {
    const token = getStoredToken();
    if (!user || !token || !isOnline || forceOfflineMode) {
      return;
    }
    const wsUrl = new URL("/api/ws", API_BASE_URL || window.location.origin);
    wsUrl.protocol = wsUrl.protocol === "https:" ? "wss:" : "ws:";
    let ws: WebSocket | null = null;
    try {
      ws = new WebSocket(wsUrl, ["bearer", token]);
      ws.onmessage = () => {
        void refreshData();
      };
    } catch {
      // Ignore transient WS errors
    }
    return () => {
      if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) {
        ws.close();
      }
    };
  }, [user, isOnline, forceOfflineMode, refreshData]);

  const loginUser = async (email: string, password: string) => {
    const resp = await authApi.login(email, password);
    saveAuthSession(resp.access_token, resp.user);
    setUser(resp.user);
    setLastSyncMessage(null);
    await refreshData();
  };

  const registerUser = async (payload: {
    full_name: string;
    email: string;
    password: string;
    employee_code?: string;
    department?: string;
  }) => {
    const resp = await authApi.register(payload);
    saveAuthSession(resp.access_token, resp.user);
    setUser(resp.user);
    await refreshData();
  };

  const logout = async () => {
    clearAuthSession();
    await clearOfflineUserStores();
    setUser(null);
    setNotifications([]);
    setCachedComponents([]);
    setCachedOrders([]);
    setCachedRequests([]);
  };

  const markNotificationRead = async (id: number) => {
    if (!navigator.onLine || forceOfflineMode) return;
    await reportsApi.markRead(id);
    setNotifications((prev) => prev.map((n) => (n.id === id ? { ...n, is_read: true } : n)));
  };

  const markAllNotificationsRead = async () => {
    if (!navigator.onLine || forceOfflineMode) return;
    await reportsApi.markAllRead();
    setNotifications((prev) => prev.map((n) => ({ ...n, is_read: true })));
  };

  const unreadCount = notifications.filter((n) => !n.is_read).length;

  return (
    <AuthContext.Provider
      value={{
        user,
        loading,
        isOnline,
        forceOfflineMode,
        setForceOfflineMode,
        pendingEvents,
        cachedComponents,
        cachedOrders,
        cachedRequests,
        notifications,
        unreadCount,
        lastSyncMessage,
        syncing,
        dataRevision,
        loginUser,
        registerUser,
        logout,
        syncNow,
        refreshData,
        markNotificationRead,
        markAllNotificationsRead,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}
