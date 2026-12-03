import React, { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  Boxes,
  CheckCircle2,
  ClipboardCheck,
  History,
  QrCode,
  RotateCcw,
  Truck,
  X,
  XCircle,
} from "lucide-react";
import { Layout, type NavItem } from "../components/Layout";
import { QrCodeDisplayModal } from "../components/QrCodeDisplayModal";
import { StatusBadge } from "../components/StatusBadge";
import { useAuth } from "../context/AuthContext";
import { componentsApi, ordersApi, requestsApi } from "../lib/api";
import type { ComponentRequestOut, InventoryTransactionOut, OrderOut } from "../types";

export const WorkerDashboard: React.FC = () => {
  const {
    user,
    isOnline,
    forceOfflineMode,
    cachedComponents,
    cachedOrders,
    cachedRequests,
    dataRevision,
    refreshData,
  } = useAuth();

  const [activeTab, setActiveTab] = useState("requests");
  const [banner, setBanner] = useState<{ kind: "success" | "error"; text: string } | null>(null);
  const [qrModalOrder, setQrModalOrder] = useState<OrderOut | null>(null);

  // Approve modal state
  const [approveTarget, setApproveTarget] = useState<ComponentRequestOut | null>(null);
  const [approveQty, setApproveQty] = useState<number>(1);
  const [approveNotes, setApproveNotes] = useState("");

  // Reject modal state
  const [rejectTarget, setRejectTarget] = useState<ComponentRequestOut | null>(null);
  const [rejectReason, setRejectReason] = useState("");

  // Ledger history state (online)
  const [ledgerTxs, setLedgerTxs] = useState<InventoryTransactionOut[]>([]);

  useEffect(() => {
    if (isOnline && !forceOfflineMode && activeTab === "ledger") {
      componentsApi
        .transactions({ limit: 150 })
        .then(setLedgerTxs)
        .catch(() => {});
    }
  }, [isOnline, forceOfflineMode, activeTab, dataRevision]);

  const pendingRequests = useMemo(
    () => cachedRequests.filter((r) => r.status === "PENDING"),
    [cachedRequests]
  );
  const pendingDeliveries = useMemo(
    () => cachedOrders.filter((o) => o.order_status === "APPROVED" || o.order_status === "DISPATCHED"),
    [cachedOrders]
  );
  const lowStockComponents = useMemo(
    () => cachedComponents.filter((c) => c.is_low_stock),
    [cachedComponents]
  );

  const navItems: NavItem[] = [
    {
      id: "requests",
      label: "Incoming Requests",
      icon: <ClipboardCheck className="w-4 h-4" />,
      badgeCount: pendingRequests.length,
    },
    {
      id: "deliveries",
      label: "Pending Deliveries & QRs",
      icon: <Truck className="w-4 h-4" />,
      badgeCount: pendingDeliveries.length,
    },
    {
      id: "stock",
      label: "Current Stock & Alerts",
      icon: <Boxes className="w-4 h-4" />,
      badgeCount: lowStockComponents.length,
    },
    { id: "ledger", label: "Transactions History", icon: <History className="w-4 h-4" /> },
  ];

  const handleApproveSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!approveTarget) return;
    try {
      const order = await requestsApi.approve(approveTarget.id, {
        approved_quantity: approveQty,
        notes: approveNotes || undefined,
      });
      setApproveTarget(null);
      setApproveNotes("");
      setBanner({
        kind: "success",
        text: `Approved ${approveTarget.request_number} -> Created Order ${order.order_number} & unique signed QR token.`,
      });
      await refreshData();
      setQrModalOrder(order);
    } catch (err) {
      setBanner({
        kind: "error",
        text: err instanceof Error ? err.message : "Failed to approve request.",
      });
    }
  };

  const handleRejectSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!rejectTarget) return;
    try {
      await requestsApi.reject(rejectTarget.id, { rejection_reason: rejectReason });
      setRejectTarget(null);
      setRejectReason("");
      setBanner({
        kind: "success",
        text: `Rejected request ${rejectTarget.request_number}.`,
      });
      await refreshData();
    } catch (err) {
      setBanner({
        kind: "error",
        text: err instanceof Error ? err.message : "Failed to reject request.",
      });
    }
  };

  const handleCancelOrder = async (order: OrderOut) => {
    const reason = window.prompt("Enter reason for cancelling " + order.order_number + ":");
    if (!reason || reason.trim().length < 3) return;
    try {
      await ordersApi.cancel(order.id, reason.trim());
      setBanner({
        kind: "success",
        text: "Order " + order.order_number + " cancelled and its reserved stock released.",
      });
      await refreshData();
    } catch (err) {
      setBanner({
        kind: "error",
        text: err instanceof Error ? err.message : "Failed to cancel order.",
      });
    }
  };

  if (!user) return null;

  return (
    <Layout
      title="Worker Tool-Room & Dispatch Console"
      navItems={navItems}
      activeTab={activeTab}
      onTabChange={setActiveTab}
    >
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
        <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
          <span className="text-xs font-medium text-slate-500">Pending Approval</span>
          <div className="mt-1 text-2xl font-bold text-amber-600">{pendingRequests.length}</div>
        </div>
        <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
          <span className="text-xs font-medium text-slate-500">Ready for Dispatch</span>
          <div className="mt-1 text-2xl font-bold text-sky-600">
            {cachedOrders.filter((o) => o.order_status === "APPROVED").length}
          </div>
        </div>
        <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
          <span className="text-xs font-medium text-slate-500">In Transit / Dispatched</span>
          <div className="mt-1 text-2xl font-bold text-indigo-600">
            {cachedOrders.filter((o) => o.order_status === "DISPATCHED").length}
          </div>
        </div>
        <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
          <span className="text-xs font-medium text-slate-500">Low Stock Items</span>
          <div className="mt-1 text-2xl font-bold text-rose-600">{lowStockComponents.length}</div>
        </div>
      </div>

      {banner && (
        <div
          className={`mb-4 rounded-lg border px-4 py-2.5 text-sm flex items-center justify-between ${
            banner.kind === "success"
              ? "bg-emerald-50 border-emerald-200 text-emerald-900"
              : "bg-rose-50 border-rose-200 text-rose-900"
          }`}
        >
          <span>{banner.text}</span>
          <button type="button" onClick={() => setBanner(null)}>
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      {activeTab === "requests" && (
        <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
          <div className="p-4 border-b border-slate-200">
            <h3 className="text-sm font-semibold text-slate-900">
              Incoming Client Component Requests
            </h3>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="bg-slate-50 border-b border-slate-200 text-xs font-semibold text-slate-600">
                  <th className="py-3 px-4">Request</th>
                  <th className="py-3 px-4">Client</th>
                  <th className="py-3 px-4">Component</th>
                  <th className="py-3 px-4 text-right">Requested vs Stock</th>
                  <th className="py-3 px-4">Purpose</th>
                  <th className="py-3 px-4">Status</th>
                  <th className="py-3 px-4 text-right">Review Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200 text-sm">
                {cachedRequests.length === 0 ? (
                  <tr>
                    <td colSpan={7} className="py-10 text-center text-slate-400">
                      No requests available.
                    </td>
                  </tr>
                ) : (
                  cachedRequests.map((r) => {
                    const isReturn = r.request_type === "RETURN";
                    const insufficient = !isReturn && r.requested_quantity > r.available_stock;
                    return (
                      <tr key={r.id} className="hover:bg-slate-50/80">
                        <td className="py-3 px-4">
                          <div className="font-mono text-xs font-semibold text-slate-900">
                            {r.request_number}
                          </div>
                          <div className="text-[11px] font-semibold text-slate-500">
                            {isReturn ? "RETURN" : "ISSUE"}
                            {r.return_of_order_number && " · for " + r.return_of_order_number}
                          </div>
                          <div className="text-[11px] text-slate-400">
                            {new Date(r.created_at).toLocaleString()}
                          </div>
                        </td>
                        <td className="py-3 px-4 text-xs">
                          <div className="font-medium text-slate-900">{r.client_name}</div>
                          <div className="text-slate-500">{r.client_department ?? "—"}</div>
                        </td>
                        <td className="py-3 px-4 text-xs">
                          <div className="font-medium text-slate-900">{r.component_name}</div>
                          <div className="font-mono text-slate-500">{r.component_code}</div>
                        </td>
                        <td className="py-3 px-4 text-right text-xs tabular-nums">
                          <div className="font-semibold text-slate-900">
                            Req: {r.requested_quantity} {r.unit_of_measurement}
                          </div>
                          {isReturn ? (
                            <div className="text-orange-700">Linked return; stock availability not required</div>
                          ) : (
                            <div className={insufficient ? "text-rose-700 font-semibold" : "text-emerald-700"}>
                              Avail: {r.available_stock}
                            </div>
                          )}
                          {r.status === "PENDING" && insufficient && (
                            <span className="inline-flex items-center gap-1 mt-1 text-[11px] text-rose-700 font-medium">
                              <AlertTriangle className="w-3 h-3" /> Exceeds stock
                            </span>
                          )}
                        </td>
                        <td className="py-3 px-4 text-xs text-slate-600 max-w-xs">
                          <div>{r.purpose}</div>
                          {r.project_name && <div className="text-slate-400">{r.project_name}</div>}
                          {r.remarks && <div className="mt-1 text-slate-500">Note: {r.remarks}</div>}
                        </td>
                        <td className="py-3 px-4">
                          <StatusBadge status={r.status} />
                        </td>
                        <td className="py-3 px-4 text-right">
                          {r.status === "PENDING" ? (
                            <div className="inline-flex gap-1.5">
                              <button
                                type="button"
                                disabled={!isOnline || forceOfflineMode || (!isReturn && r.available_stock === 0)}
                                onClick={() => {
                                  setApproveTarget(r);
                                  setApproveQty(
                                    isReturn ? r.requested_quantity : Math.min(r.requested_quantity, r.available_stock)
                                  );
                                }}
                                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-medium bg-emerald-600 text-white hover:bg-emerald-700 disabled:opacity-40"
                              >
                                <CheckCircle2 className="w-3.5 h-3.5" /> {isReturn ? "Accept Return" : "Approve"}
                              </button>
                              <button
                                type="button"
                                disabled={!isOnline || forceOfflineMode}
                                onClick={() => {
                                  setRejectTarget(r);
                                  setRejectReason("");
                                }}
                                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-medium bg-rose-50 text-rose-700 border border-rose-200 hover:bg-rose-100 disabled:opacity-40"
                              >
                                <XCircle className="w-3.5 h-3.5" /> Reject
                              </button>
                            </div>
                          ) : (
                            <span className="text-xs font-mono text-slate-500">
                              {r.order_number ?? "Reviewed"}
                            </span>
                          )}
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {activeTab === "deliveries" && (
        <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
          <div className="p-4 border-b border-slate-200">
            <h3 className="text-sm font-semibold text-slate-900">
              Approved Requests, QR Codes &amp; Handover Status
            </h3>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="bg-slate-50 border-b border-slate-200 text-xs font-semibold text-slate-600">
                  <th className="py-3 px-4">Order</th>
                  <th className="py-3 px-4">Client</th>
                  <th className="py-3 px-4">Component</th>
                  <th className="py-3 px-4">Quantities</th>
                  <th className="py-3 px-4">Status Breakdown</th>
                  <th className="py-3 px-4 text-right">QR / Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200 text-sm">
                {cachedOrders.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="py-10 text-center text-slate-400">
                      No orders created yet.
                    </td>
                  </tr>
                ) : (
                  cachedOrders.map((o) => (
                    <tr key={o.id} className="hover:bg-slate-50/80">
                      <td className="py-3 px-4">
                        <div className="font-mono text-xs font-semibold text-slate-900">
                          {o.order_number}
                        </div>
                        <div className="text-[11px] font-semibold text-slate-500">
                          {o.request_type === "RETURN" ? "RETURN" : "ISSUE"}
                          {o.return_of_order_number && " · for " + o.return_of_order_number}
                        </div>
                        <div className="text-[11px] text-slate-400">
                          Appr: {new Date(o.approved_at).toLocaleString()}
                        </div>
                      </td>
                      <td className="py-3 px-4 text-xs font-medium text-slate-900">
                        {o.client_name}
                      </td>
                      <td className="py-3 px-4 text-xs">
                        <div className="font-medium text-slate-900">{o.component_name}</div>
                        <div className="font-mono text-slate-500">
                          {o.component_code} · {o.storage_location ?? "Main Store"}
                        </div>
                      </td>
                      <td className="py-3 px-4 text-xs tabular-nums">
                        <div>Appr: {o.approved_quantity}</div>
                        <div>Disp: {o.dispatched_quantity ?? "—"}</div>
                      </td>
                      <td className="py-3 px-4">
                        <div className="flex flex-wrap gap-1">
                          <StatusBadge status={o.order_status} />
                          <span className="rounded-full bg-sky-50 px-2 py-1 text-[10px] font-medium text-sky-800">
                            {o.order_status === "COMPLETED"
                              ? o.request_type === "RETURN"
                                ? "Return received"
                                : "Client received"
                              : o.request_type === "RETURN"
                                ? "Waiting for client return scan"
                                : "Waiting for client receipt scan"}
                          </span>
                        </div>
                      </td>
                      <td className="py-3 px-4 text-right space-x-1.5">
                        {o.active_qr_token &&
                          (o.order_status === "APPROVED" || o.order_status === "DISPATCHED") && (
                          <button
                            type="button"
                            onClick={() => setQrModalOrder(o)}
                            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-medium border border-slate-300 text-slate-700 hover:bg-slate-100"
                          >
                            <QrCode className="w-3.5 h-3.5" /> QR Slip
                          </button>
                        )}
                        {o.order_status === "APPROVED" && isOnline && !forceOfflineMode && (
                          <button
                            type="button"
                            onClick={() => void handleCancelOrder(o)}
                            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-medium border border-rose-200 text-rose-700 hover:bg-rose-50"
                          >
                            <RotateCcw className="w-3.5 h-3.5" />{" "}
                            Cancel
                          </button>
                        )}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {activeTab === "stock" && (
        <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
          <div className="p-4 border-b border-slate-200">
            <h3 className="text-sm font-semibold text-slate-900">
              Current Stock Levels &amp; Low-Stock Alerts
            </h3>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-sm">
              <thead>
                <tr className="bg-slate-50 border-b border-slate-200 text-xs font-semibold text-slate-600">
                  <th className="py-3 px-4">Component</th>
                  <th className="py-3 px-4">Location</th>
                  <th className="py-3 px-4 text-right">Total</th>
                  <th className="py-3 px-4 text-right">Available</th>
                  <th className="py-3 px-4 text-right">Reserved</th>
                  <th className="py-3 px-4 text-right">Min Threshold</th>
                  <th className="py-3 px-4">Alert</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {cachedComponents.map((c) => (
                  <tr key={c.id} className={c.is_low_stock ? "bg-amber-50/40" : ""}>
                    <td className="py-3 px-4">
                      <div className="font-medium text-slate-900">{c.name}</div>
                      <div className="text-xs font-mono text-slate-500">{c.component_code}</div>
                    </td>
                    <td className="py-3 px-4 text-xs text-slate-600">
                      {c.storage_location ?? "Main Store"}
                    </td>
                    <td className="py-3 px-4 text-right tabular-nums">{c.total_stock}</td>
                    <td className="py-3 px-4 text-right font-semibold tabular-nums">
                      {c.available_stock}
                    </td>
                    <td className="py-3 px-4 text-right text-slate-500 tabular-nums">
                      {c.reserved_stock}
                    </td>
                    <td className="py-3 px-4 text-right text-slate-500 tabular-nums">
                      {c.minimum_stock_threshold}
                    </td>
                    <td className="py-3 px-4">
                      <StatusBadge
                        status={
                          c.available_stock === 0
                            ? "OUT_OF_STOCK"
                            : c.is_low_stock
                              ? "LOW_STOCK"
                              : "OK"
                        }
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {activeTab === "ledger" && (
        <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
          <div className="p-4 border-b border-slate-200">
            <h3 className="text-sm font-semibold text-slate-900">Stock Movement Ledger</h3>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="bg-slate-50 border-b border-slate-200 font-semibold text-slate-600">
                  <th className="py-3 px-4">Timestamp</th>
                  <th className="py-3 px-4">Component</th>
                  <th className="py-3 px-4">Type</th>
                  <th className="py-3 px-4 text-right">Avail Delta</th>
                  <th className="py-3 px-4 text-right">Res Delta</th>
                  <th className="py-3 px-4 text-right">After (Tot/Avail)</th>
                  <th className="py-3 px-4">Reason</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {ledgerTxs.map((tx) => (
                  <tr key={tx.id}>
                    <td className="py-2.5 px-4 text-slate-500">
                      {new Date(tx.created_at).toLocaleString()}
                    </td>
                    <td className="py-2.5 px-4">
                      <span className="font-medium text-slate-900">{tx.component_code}</span>{" "}
                      {tx.component_name}
                    </td>
                    <td className="py-2.5 px-4 font-mono">{tx.transaction_type}</td>
                    <td className="py-2.5 px-4 text-right font-mono tabular-nums">
                      {tx.available_delta > 0 ? `+${tx.available_delta}` : tx.available_delta}
                    </td>
                    <td className="py-2.5 px-4 text-right font-mono tabular-nums">
                      {tx.reserved_delta > 0 ? `+${tx.reserved_delta}` : tx.reserved_delta}
                    </td>
                    <td className="py-2.5 px-4 text-right tabular-nums">
                      {tx.total_after} / {tx.available_after}
                    </td>
                    <td className="py-2.5 px-4 text-slate-600">{tx.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Approve Modal */}
      {approveTarget && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-white rounded-xl shadow-2xl max-w-md w-full border border-slate-200 p-5 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="font-semibold text-slate-900">
                {approveTarget.request_type === "RETURN" ? "Accept Return" : "Approve Request"} {approveTarget.request_number}
              </h3>
              <button type="button" onClick={() => setApproveTarget(null)}>
                <X className="w-4 h-4 text-slate-500" />
              </button>
            </div>
            <form onSubmit={(e) => void handleApproveSubmit(e)} className="space-y-3 text-sm">
              <div className="rounded-lg bg-slate-50 border border-slate-200 p-3 text-xs space-y-1">
                <div className="font-semibold text-slate-900">{approveTarget.component_name}</div>
                <div className="font-semibold text-orange-700">
                  {approveTarget.request_type === "RETURN" ? "Client return" : "Component issue"}
                  {approveTarget.return_of_order_number && " · Original " + approveTarget.return_of_order_number}
                </div>
                <div>
                  Requested: <strong>{approveTarget.requested_quantity}</strong> · Available:{" "}
                  <strong>{approveTarget.request_type === "RETURN" ? "Not required" : approveTarget.available_stock}</strong>
                </div>
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">
                  {approveTarget.request_type === "RETURN" ? "Accepted" : "Approved"} Quantity (Max {approveTarget.request_type === "RETURN" ? approveTarget.requested_quantity : Math.min(approveTarget.requested_quantity, approveTarget.available_stock)})
                </label>
                <input
                  type="number"
                  min={1}
                  max={approveTarget.request_type === "RETURN" ? approveTarget.requested_quantity : Math.min(approveTarget.requested_quantity, approveTarget.available_stock)}
                  value={approveQty}
                  onChange={(e) => setApproveQty(Math.max(1, Number(e.target.value)))}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">
                  Approval Notes (Optional)
                </label>
                <input
                  type="text"
                  value={approveNotes}
                  onChange={(e) => setApproveNotes(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2"
                />
              </div>
              <button
                type="submit"
                className="w-full py-2.5 rounded-lg font-semibold bg-emerald-600 text-white hover:bg-emerald-700"
              >
                {approveTarget.request_type === "RETURN"
                  ? "Accept Return & Generate QR Code"
                  : "Reserve Stock & Generate Signed QR Code"}
              </button>
            </form>
          </div>
        </div>
      )}

      {/* Reject Modal */}
      {rejectTarget && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-white rounded-xl shadow-2xl max-w-md w-full border border-slate-200 p-5 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="font-semibold text-slate-900">Reject {rejectTarget.request_number}</h3>
              <button type="button" onClick={() => setRejectTarget(null)}>
                <X className="w-4 h-4 text-slate-500" />
              </button>
            </div>
            <form onSubmit={(e) => void handleRejectSubmit(e)} className="space-y-3 text-sm">
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">
                  Rejection Reason (Required)
                </label>
                <textarea
                  required
                  minLength={3}
                  rows={3}
                  value={rejectReason}
                  onChange={(e) => setRejectReason(e.target.value)}
                  placeholder="e.g. Insufficient stock on hand, procurement ETA 3 days"
                  className="w-full rounded-lg border border-slate-300 px-3 py-2"
                />
              </div>
              <button
                type="submit"
                className="w-full py-2.5 rounded-lg font-semibold bg-rose-600 text-white hover:bg-rose-700"
              >
                Confirm Rejection
              </button>
            </form>
          </div>
        </div>
      )}

      <QrCodeDisplayModal order={qrModalOrder} onClose={() => setQrModalOrder(null)} />
    </Layout>
  );
};
