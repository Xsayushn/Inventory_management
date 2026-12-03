import React, { useState } from "react";
import {
  Bell,
  CheckCheck,
  LogOut,
  Menu,
  QrCode,
  RefreshCw,
  Shield,
  Wifi,
  WifiOff,
  X,
} from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { StatusBadge } from "./StatusBadge";

export interface NavItem {
  id: string;
  label: string;
  icon: React.ReactNode;
  badgeCount?: number;
}

interface LayoutProps {
  title: string;
  navItems: NavItem[];
  activeTab: string;
  onTabChange: (tabId: string) => void;
  children: React.ReactNode;
}

export const Layout: React.FC<LayoutProps> = ({
  title,
  navItems,
  activeTab,
  onTabChange,
  children,
}) => {
  const {
    user,
    isOnline,
    forceOfflineMode,
    setForceOfflineMode,
    pendingEvents,
    notifications,
    unreadCount,
    lastSyncMessage,
    syncing,
    syncNow,
    logout,
    markNotificationRead,
    markAllNotificationsRead,
  } = useAuth();

  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [notifOpen, setNotifOpen] = useState(false);
  const [queueOpen, setQueueOpen] = useState(false);

  const effectiveOnline = isOnline && !forceOfflineMode;

  return (
    <div className="min-h-screen flex bg-slate-50 text-slate-900">
      {/* Mobile backdrop */}
      {sidebarOpen && (
        <div
          className="fixed inset-0 z-30 bg-slate-900/50 lg:hidden"
          onClick={() => setSidebarOpen(false)}
        />
      )}

      {/* Sidebar */}
      <aside
        className={`no-print fixed lg:static inset-y-0 left-0 z-40 w-64 bg-slate-900 text-slate-100 flex flex-col transition-transform duration-200 ${
          sidebarOpen ? "translate-x-0" : "-translate-x-full lg:translate-x-0"
        }`}
      >
        <div className="px-5 py-4 border-b border-slate-800 flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="w-9 h-9 rounded-lg bg-sky-500/20 border border-sky-400/30 flex items-center justify-center">
              <QrCode className="w-5 h-5 text-sky-400" />
            </div>
            <div>
              <div className="text-sm font-bold tracking-tight text-white">IndusQR Track</div>
              <div className="text-[11px] text-slate-400">Tool Room &amp; Inventory</div>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setSidebarOpen(false)}
            className="lg:hidden text-slate-400 hover:text-white"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <nav className="flex-1 p-3 space-y-1 overflow-y-auto">
          {navItems.map((item) => {
            const active = activeTab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => {
                  onTabChange(item.id);
                  setSidebarOpen(false);
                }}
                className={`w-full flex items-center justify-between px-3 py-2.5 rounded-lg text-sm font-medium transition-colors ${
                  active
                    ? "bg-brand-600 text-white shadow-sm"
                    : "text-slate-300 hover:bg-slate-800 hover:text-white"
                }`}
              >
                <span className="flex items-center gap-2.5">
                  {item.icon}
                  {item.label}
                </span>
                {typeof item.badgeCount === "number" && item.badgeCount > 0 && (
                  <span
                    className={`px-2 py-0.5 text-xs rounded-full font-semibold ${
                      active ? "bg-white/20 text-white" : "bg-slate-800 text-sky-300"
                    }`}
                  >
                    {item.badgeCount}
                  </span>
                )}
              </button>
            );
          })}
        </nav>

        <div className="p-4 border-t border-slate-800 space-y-3">
          <div className="rounded-lg bg-slate-800/80 p-3 space-y-2 border border-slate-700/60">
            <div className="flex items-center justify-between text-xs">
              <span className="text-slate-400">Offline PWA Mode</span>
              <input
                type="checkbox"
                checked={forceOfflineMode}
                onChange={(e) => setForceOfflineMode(e.target.checked)}
                className="h-4 w-4 accent-amber-500 cursor-pointer"
                title="Toggle local offline queue simulation without turning off Wi-Fi"
              />
            </div>
            <p className="text-[11px] text-slate-400 leading-relaxed">
              Toggle to simulate floor connectivity loss and test IndexedDB queueing.
            </p>
          </div>

          {user && (
            <div className="flex items-center justify-between pt-1">
              <div className="min-w-0">
                <div className="text-sm font-medium text-white truncate">{user.full_name}</div>
                <div className="text-xs text-slate-400 flex items-center gap-1 capitalize">
                  <Shield className="w-3 h-3 text-sky-400" />
                  {user.role}
                </div>
              </div>
              <button
                type="button"
                onClick={() => void logout()}
                title="Sign out"
                className="p-2 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800"
              >
                <LogOut className="w-4 h-4" />
              </button>
            </div>
          )}
        </div>
      </aside>

      {/* Main Content */}
      <div className="flex-1 flex flex-col min-w-0">
        <header className="no-print sticky top-0 z-20 bg-white border-b border-slate-200 px-4 lg:px-6 h-16 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              onClick={() => setSidebarOpen(true)}
              className="lg:hidden p-2 rounded-lg text-slate-600 hover:bg-slate-100"
            >
              <Menu className="w-5 h-5" />
            </button>
            <h1 className="text-lg font-semibold text-slate-900 truncate">{title}</h1>
          </div>

          <div className="flex items-center gap-2.5">
            {/* Connectivity Indicator */}
            <div
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-medium border ${
                effectiveOnline
                  ? "bg-emerald-50 text-emerald-800 border-emerald-200"
                  : "bg-amber-50 text-amber-800 border-amber-200"
              }`}
            >
              {effectiveOnline ? <Wifi className="w-3.5 h-3.5" /> : <WifiOff className="w-3.5 h-3.5" />}
              <span className="hidden sm:inline">
                {effectiveOnline ? "Online" : forceOfflineMode ? "Offline (Simulated)" : "Offline"}
              </span>
            </div>

            {/* Pending Sync Queue Button */}
            <div className="relative">
              <button
                type="button"
                onClick={() => {
                  setQueueOpen((prev) => !prev);
                  setNotifOpen(false);
                }}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-medium border ${
                  pendingEvents.length > 0
                    ? "bg-amber-100 text-amber-900 border-amber-300"
                    : "bg-slate-100 text-slate-700 border-slate-200 hover:bg-slate-200"
                }`}
              >
                <RefreshCw className={`w-3.5 h-3.5 ${syncing ? "animate-spin" : ""}`} />
                <span>Pending Sync: {pendingEvents.length}</span>
              </button>

              {queueOpen && (
                <div className="absolute right-0 mt-2 w-80 sm:w-96 bg-white rounded-xl shadow-xl border border-slate-200 p-4 z-50 space-y-3">
                  <div className="flex items-center justify-between">
                    <h4 className="text-sm font-semibold text-slate-900">
                      IndexedDB Offline Sync Queue ({pendingEvents.length})
                    </h4>
                    <button
                      type="button"
                      disabled={!effectiveOnline || syncing || pendingEvents.length === 0}
                      onClick={() => void syncNow()}
                      className="px-2.5 py-1 rounded-md text-xs font-medium bg-brand-600 text-white hover:bg-brand-700 disabled:opacity-40"
                    >
                      {syncing ? "Syncing..." : "Sync Now"}
                    </button>
                  </div>
                  {pendingEvents.length === 0 ? (
                    <p className="text-xs text-slate-500">
                      All local offline scans are synchronized with PostgreSQL.
                    </p>
                  ) : (
                    <div className="max-h-56 overflow-y-auto space-y-2">
                      {pendingEvents.map((ev) => (
                        <div
                          key={ev.client_transaction_uuid}
                          className="p-2.5 rounded-lg border border-slate-200 bg-slate-50 text-xs space-y-1"
                        >
                          <div className="flex items-center justify-between">
                            <span className="font-mono font-semibold text-slate-800">
                              {ev.order_number}
                            </span>
                            <StatusBadge status={ev.event_type} />
                          </div>
                          <div className="text-slate-600">
                            {ev.component_name} (Qty: {ev.quantity})
                          </div>
                          <div className="text-[11px] font-mono text-slate-400">
                            UUID: {ev.client_transaction_uuid.slice(0, 18)}...
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>

            {/* Notifications Bell */}
            <div className="relative">
              <button
                type="button"
                onClick={() => {
                  setNotifOpen((prev) => !prev);
                  setQueueOpen(false);
                }}
                className="relative p-2 rounded-lg border border-slate-200 text-slate-600 hover:bg-slate-100"
              >
                <Bell className="w-4 h-4" />
                {unreadCount > 0 && (
                  <span className="absolute -top-1 -right-1 w-4 h-4 rounded-full bg-rose-600 text-white text-[10px] font-bold flex items-center justify-center">
                    {unreadCount > 9 ? "9+" : unreadCount}
                  </span>
                )}
              </button>

              {notifOpen && (
                <div className="absolute right-0 mt-2 w-80 sm:w-96 bg-white rounded-xl shadow-xl border border-slate-200 p-4 z-50 space-y-3">
                  <div className="flex items-center justify-between">
                    <h4 className="text-sm font-semibold text-slate-900">Notifications</h4>
                    {unreadCount > 0 && (
                      <button
                        type="button"
                        onClick={() => void markAllNotificationsRead()}
                        className="inline-flex items-center gap-1 text-xs text-brand-600 hover:underline"
                      >
                        <CheckCheck className="w-3.5 h-3.5" /> Mark all read
                      </button>
                    )}
                  </div>
                  <div className="max-h-72 overflow-y-auto space-y-2">
                    {notifications.length === 0 ? (
                      <p className="text-xs text-slate-500">No notifications yet.</p>
                    ) : (
                      notifications.slice(0, 20).map((note) => (
                        <div
                          key={note.id}
                          onClick={() => void markNotificationRead(note.id)}
                          className={`p-2.5 rounded-lg border text-xs cursor-pointer transition-colors ${
                            note.is_read
                              ? "bg-white border-slate-200 text-slate-600"
                              : "bg-sky-50/70 border-sky-200 text-slate-900"
                          }`}
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-semibold">{note.title}</span>
                            <span className="text-[10px] text-slate-400">
                              {new Date(note.created_at).toLocaleTimeString()}
                            </span>
                          </div>
                          <p className="mt-1 text-slate-600">{note.message}</p>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              )}
            </div>
          </div>
        </header>

        {(!effectiveOnline || lastSyncMessage) && (
          <div className="no-print px-4 lg:px-6 pt-3">
            {!effectiveOnline && (
              <div className="rounded-lg bg-amber-50 border border-amber-200 px-4 py-2.5 text-xs text-amber-900 flex items-center justify-between gap-3">
                <span>
                  <strong>Offline Mode:</strong> Viewing cached IndexedDB inventory &amp; orders.
                  QR scans verify locally using ECDSA P-256 cryptography and queue safely until reconnected.
                </span>
                {forceOfflineMode && (
                  <button
                    type="button"
                    onClick={() => setForceOfflineMode(false)}
                    className="px-2.5 py-1 rounded bg-amber-800 text-white font-medium shrink-0"
                  >
                    Reconnect &amp; Sync
                  </button>
                )}
              </div>
            )}
            {effectiveOnline && lastSyncMessage && (
              <div className="rounded-lg bg-emerald-50 border border-emerald-200 px-4 py-2 text-xs text-emerald-900 mt-1">
                {lastSyncMessage}
              </div>
            )}
          </div>
        )}

        <main className="flex-1 p-4 lg:p-6 max-w-7xl w-full mx-auto">{children}</main>
      </div>
    </div>
  );
};
