import React, { useMemo, useState } from "react";
import {
  CheckCircle2,
  ClipboardList,
  History,
  Package,
  Plus,
  QrCode,
  Search,
  Send,
  X,
} from "lucide-react";
import { Layout, type NavItem } from "../components/Layout";
import { QrCodeDisplayModal } from "../components/QrCodeDisplayModal";
import { QrScannerPanel } from "../components/QrScannerPanel";
import { StatusBadge } from "../components/StatusBadge";
import { useAuth } from "../context/AuthContext";
import { requestsApi } from "../lib/api";
import { submitOrderScanAction } from "../lib/syncEngine";
import type { ComponentOut, OrderOut } from "../types";

export const ClientDashboard: React.FC = () => {
  const {
    user,
    isOnline,
    forceOfflineMode,
    cachedComponents,
    cachedOrders,
    cachedRequests,
    refreshData,
  } = useAuth();

  const [activeTab, setActiveTab] = useState("catalogue");
  const [searchTerm, setSearchTerm] = useState("");
  const [selectedCategory, setSelectedCategory] = useState("ALL");
  const [requestStatusFilter, setRequestStatusFilter] = useState("ALL");

  // Request creation modal state
  const [requestTarget, setRequestTarget] = useState<ComponentOut | null>(null);
  const [reqQty, setReqQty] = useState<number>(1);
  const [reqPurpose, setReqPurpose] = useState("");
  const [reqProject, setReqProject] = useState("");
  const [reqRemarks, setReqRemarks] = useState("");
  const [submittingReq, setSubmittingReq] = useState(false);
  const [reqError, setReqError] = useState<string | null>(null);
  const [banner, setBanner] = useState<string | null>(null);

  const [qrPreviewOrder, setQrPreviewOrder] = useState<OrderOut | null>(null);

  const categories = useMemo(
    () => ["ALL", ...Array.from(new Set(cachedComponents.map((c) => c.category))).sort()],
    [cachedComponents]
  );

  const filteredComponents = useMemo(() => {
    const q = searchTerm.trim().toLowerCase();
    return cachedComponents.filter((c) => {
      if (selectedCategory !== "ALL" && c.category !== selectedCategory) return false;
      if (!q) return true;
      return (
        c.name.toLowerCase().includes(q) ||
        c.component_code.toLowerCase().includes(q) ||
        (c.machine_line ?? "").toLowerCase().includes(q) ||
        (c.part_number ?? "").toLowerCase().includes(q)
      );
    });
  }, [cachedComponents, searchTerm, selectedCategory]);

  const filteredRequests = useMemo(() => {
    return cachedRequests.filter((r) => {
      if (requestStatusFilter === "ALL") return true;
      if (requestStatusFilter === "DISPATCHED" || requestStatusFilter === "COMPLETED") {
        return r.order_status === requestStatusFilter;
      }
      return r.status === requestStatusFilter;
    });
  }, [cachedRequests, requestStatusFilter]);

  const stats = useMemo(() => {
    return {
      pending: cachedRequests.filter((r) => r.status === "PENDING").length,
      approved: cachedOrders.filter((o) => o.order_status === "APPROVED").length,
      dispatched: cachedOrders.filter((o) => o.order_status === "DISPATCHED").length,
      completed: cachedOrders.filter((o) => o.order_status === "COMPLETED").length,
    };
  }, [cachedRequests, cachedOrders]);

  const navItems: NavItem[] = [
    { id: "catalogue", label: "Component Catalogue", icon: <Package className="w-4 h-4" /> },
    {
      id: "requests",
      label: "My Requests & Tracking",
      icon: <ClipboardList className="w-4 h-4" />,
      badgeCount: stats.pending + stats.dispatched,
    },
    {
      id: "scan",
      label: "Scan QR & Confirm Receipt",
      icon: <QrCode className="w-4 h-4" />,
      badgeCount: stats.dispatched,
    },
    { id: "history", label: "Delivery History", icon: <History className="w-4 h-4" /> },
  ];

  const handleSubmitRequest = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!requestTarget) return;
    if (!isOnline || forceOfflineMode) {
      setReqError("Submitting new component requests requires online connectivity.");
      return;
    }
    setSubmittingReq(true);
    setReqError(null);
    try {
      const created = await requestsApi.create({
        component_id: requestTarget.id,
        requested_quantity: reqQty,
        purpose: reqPurpose,
        project_name: reqProject || undefined,
        remarks: reqRemarks || undefined,
      });
      setBanner(`Request ${created.request_number} submitted with status PENDING.`);
      setRequestTarget(null);
      setReqQty(1);
      setReqPurpose("");
      setReqProject("");
      setReqRemarks("");
      await refreshData();
      setActiveTab("requests");
    } catch (err) {
      setReqError(err instanceof Error ? err.message : "Unable to submit request.");
    } finally {
      setSubmittingReq(false);
    }
  };

  if (!user) return null;

  return (
    <Layout
      title="Client Operations Portal"
      navItems={navItems}
      activeTab={activeTab}
      onTabChange={setActiveTab}
    >
      {/* KPI Cards */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
        <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
          <span className="text-xs font-medium text-slate-500">Pending Requests</span>
          <div className="mt-1 text-2xl font-bold text-amber-600">{stats.pending}</div>
        </div>
        <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
          <span className="text-xs font-medium text-slate-500">Approved (Ready)</span>
          <div className="mt-1 text-2xl font-bold text-sky-600">{stats.approved}</div>
        </div>
        <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
          <span className="text-xs font-medium text-slate-500">Awaiting Receipt Scan</span>
          <div className="mt-1 text-2xl font-bold text-indigo-600">{stats.dispatched}</div>
        </div>
        <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
          <span className="text-xs font-medium text-slate-500">Completed Deliveries</span>
          <div className="mt-1 text-2xl font-bold text-emerald-600">{stats.completed}</div>
        </div>
      </div>

      {banner && (
        <div className="mb-4 rounded-lg bg-emerald-50 border border-emerald-200 px-4 py-2.5 text-sm text-emerald-900 flex items-center justify-between">
          <span className="flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 text-emerald-600" />
            {banner}
          </span>
          <button type="button" onClick={() => setBanner(null)} className="text-emerald-700">
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      {activeTab === "catalogue" && (
        <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
          <div className="p-4 border-b border-slate-200 flex flex-wrap gap-3 items-center justify-between">
            <div className="relative flex-1 min-w-[220px]">
              <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                placeholder="Search components by name, IND code, part no., or machine line..."
                className="w-full pl-9 pr-3 py-2 text-sm rounded-lg border border-slate-300 focus:ring-2 focus:ring-brand-500 outline-none"
              />
            </div>
            <select
              value={selectedCategory}
              onChange={(e) => setSelectedCategory(e.target.value)}
              className="px-3 py-2 text-sm rounded-lg border border-slate-300 bg-white"
            >
              {categories.map((cat) => (
                <option key={cat} value={cat}>
                  {cat === "ALL" ? "All Categories" : cat}
                </option>
              ))}
            </select>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="bg-slate-50 border-b border-slate-200 text-xs font-semibold text-slate-600">
                  <th className="py-3 px-4">Component ID &amp; Name</th>
                  <th className="py-3 px-4">Category / Machine</th>
                  <th className="py-3 px-4">Location</th>
                  <th className="py-3 px-4 text-right">Available</th>
                  <th className="py-3 px-4 text-right">Reserved</th>
                  <th className="py-3 px-4">Availability</th>
                  <th className="py-3 px-4 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200 text-sm">
                {filteredComponents.length === 0 ? (
                  <tr>
                    <td colSpan={7} className="py-10 text-center text-slate-400">
                      No matching components found in catalog.
                    </td>
                  </tr>
                ) : (
                  filteredComponents.map((c) => (
                    <tr key={c.id} className="hover:bg-slate-50/80">
                      <td className="py-3 px-4">
                        <div className="font-medium text-slate-900">{c.name}</div>
                        <div className="text-xs font-mono text-slate-500">
                          {c.component_code}
                          {c.part_number ? ` · ${c.part_number}` : ""}
                        </div>
                      </td>
                      <td className="py-3 px-4 text-xs text-slate-600">
                        <div className="font-medium text-slate-800">{c.category}</div>
                        <div>{c.machine_line ?? "—"}</div>
                      </td>
                      <td className="py-3 px-4 text-xs text-slate-600">
                        {c.storage_location ?? "Main Store"}
                      </td>
                      <td className="py-3 px-4 text-right font-semibold tabular-nums">
                        {c.available_stock} {c.unit_of_measurement}
                      </td>
                      <td className="py-3 px-4 text-right text-slate-500 tabular-nums">
                        {c.reserved_stock}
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
                      <td className="py-3 px-4 text-right">
                        <button
                          type="button"
                          onClick={() => {
                            setRequestTarget(c);
                            setReqQty(1);
                            setReqError(null);
                          }}
                          className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-medium bg-brand-600 text-white hover:bg-brand-700"
                        >
                          <Plus className="w-3.5 h-3.5" /> Request
                        </button>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {activeTab === "requests" && (
        <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
          <div className="p-4 border-b border-slate-200 flex flex-wrap gap-2 items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-900">
              Submitted Requests &amp; Live Order Lifecycle
            </h3>
            <div className="flex flex-wrap gap-1.5">
              {["ALL", "PENDING", "APPROVED", "DISPATCHED", "COMPLETED", "REJECTED"].map((st) => (
                <button
                  key={st}
                  type="button"
                  onClick={() => setRequestStatusFilter(st)}
                  className={`px-3 py-1 rounded-full text-xs font-medium border ${
                    requestStatusFilter === st
                      ? "bg-slate-900 text-white border-slate-900"
                      : "bg-white text-slate-600 border-slate-200 hover:bg-slate-50"
                  }`}
                >
                  {st}
                </button>
              ))}
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="bg-slate-50 border-b border-slate-200 text-xs font-semibold text-slate-600">
                  <th className="py-3 px-4">Request / Order</th>
                  <th className="py-3 px-4">Component</th>
                  <th className="py-3 px-4">Qty</th>
                  <th className="py-3 px-4">Purpose / Project</th>
                  <th className="py-3 px-4">Request Status</th>
                  <th className="py-3 px-4">Order / Delivery Status</th>
                  <th className="py-3 px-4 text-right">QR / Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200 text-sm">
                {filteredRequests.length === 0 ? (
                  <tr>
                    <td colSpan={7} className="py-10 text-center text-slate-400">
                      No requests match the selected filter.
                    </td>
                  </tr>
                ) : (
                  filteredRequests.map((r) => {
                    const linkedOrder = cachedOrders.find((o) => o.id === r.order_id);
                    return (
                      <tr key={r.id} className="hover:bg-slate-50/80">
                        <td className="py-3 px-4">
                          <div className="font-mono text-xs font-semibold text-slate-900">
                            {r.request_number}
                          </div>
                          {r.order_number && (
                            <div className="font-mono text-xs text-sky-700">{r.order_number}</div>
                          )}
                          <div className="text-[11px] text-slate-400">
                            {new Date(r.created_at).toLocaleString()}
                          </div>
                        </td>
                        <td className="py-3 px-4">
                          <div className="font-medium text-slate-900">{r.component_name}</div>
                          <div className="text-xs font-mono text-slate-500">{r.component_code}</div>
                        </td>
                        <td className="py-3 px-4 text-xs tabular-nums">
                          <div>Req: {r.requested_quantity}</div>
                          {r.approved_quantity !== null && (
                            <div className="text-emerald-700 font-medium">
                              Appr: {r.approved_quantity}
                            </div>
                          )}
                        </td>
                        <td className="py-3 px-4 text-xs text-slate-600 max-w-xs">
                          <div className="font-medium text-slate-800">{r.purpose}</div>
                          {r.project_name && <div>Project: {r.project_name}</div>}
                          {r.rejection_reason && (
                            <div className="text-rose-700 mt-1">
                              Rejected: {r.rejection_reason}
                            </div>
                          )}
                        </td>
                        <td className="py-3 px-4">
                          <StatusBadge status={r.status} />
                        </td>
                        <td className="py-3 px-4 space-y-1">
                          {r.order_status ? (
                            <div className="flex flex-wrap gap-1">
                              <StatusBadge status={r.order_status} />
                              {r.confirmation_status === "CONFIRMED" && (
                                <StatusBadge status="CONFIRMED" label="Receipt Confirmed" />
                              )}
                            </div>
                          ) : (
                            <span className="text-xs text-slate-400">—</span>
                          )}
                        </td>
                        <td className="py-3 px-4 text-right">
                          {linkedOrder && linkedOrder.active_qr_token ? (
                            <button
                              type="button"
                              onClick={() => setQrPreviewOrder(linkedOrder)}
                              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-medium border border-slate-300 text-slate-700 hover:bg-slate-100"
                            >
                              <QrCode className="w-3.5 h-3.5" /> View QR
                            </button>
                          ) : (
                            <span className="text-xs text-slate-400">—</span>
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

      {activeTab === "scan" && (
        <QrScannerPanel
          currentUser={user}
          forceOfflineMode={forceOfflineMode}
          isOnline={isOnline}
          cachedOrders={cachedOrders}
          mode="client_receipt"
          onSubmitAction={async ({ actionType, order, qrToken, quantity, notes }) => {
            const res = await submitOrderScanAction({
              actionType,
              order,
              qrToken,
              quantity,
              notes,
              currentUser: user,
              forceOfflineMode,
            });
            setBanner(res.message);
            await refreshData();
          }}
        />
      )}

      {activeTab === "history" && (
        <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
          <div className="p-4 border-b border-slate-200">
            <h3 className="text-sm font-semibold text-slate-900">
              Complete Delivery &amp; Receipt Transaction History
            </h3>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="bg-slate-50 border-b border-slate-200 text-xs font-semibold text-slate-600">
                  <th className="py-3 px-4">Order</th>
                  <th className="py-3 px-4">Component</th>
                  <th className="py-3 px-4">Worker</th>
                  <th className="py-3 px-4">Qty (Appr / Disp / Conf)</th>
                  <th className="py-3 px-4">Timestamps</th>
                  <th className="py-3 px-4">Device / Sync</th>
                  <th className="py-3 px-4">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200 text-xs">
                {cachedOrders.length === 0 ? (
                  <tr>
                    <td colSpan={7} className="py-10 text-center text-slate-400">
                      No order transactions yet.
                    </td>
                  </tr>
                ) : (
                  cachedOrders.map((o) => (
                    <tr key={o.id} className="hover:bg-slate-50/80">
                      <td className="py-3 px-4 font-mono font-semibold text-slate-900">
                        {o.order_number}
                      </td>
                      <td className="py-3 px-4">
                        <div className="font-medium text-slate-900">{o.component_name}</div>
                        <div className="font-mono text-slate-500">{o.component_code}</div>
                      </td>
                      <td className="py-3 px-4">{o.worker_name}</td>
                      <td className="py-3 px-4 tabular-nums">
                        {o.approved_quantity} / {o.dispatched_quantity ?? "—"} /{" "}
                        {o.delivery_confirmation?.confirmed_quantity ?? "—"}
                      </td>
                      <td className="py-3 px-4 space-y-0.5 text-slate-600">
                        <div>Appr: {new Date(o.approved_at).toLocaleString()}</div>
                        {o.dispatched_at && (
                          <div>Disp: {new Date(o.dispatched_at).toLocaleString()}</div>
                        )}
                        {o.completed_at && (
                          <div className="text-emerald-700 font-medium">
                            Comp: {new Date(o.completed_at).toLocaleString()}
                          </div>
                        )}
                      </td>
                      <td className="py-3 px-4 font-mono text-[11px] text-slate-500">
                        {o.delivery_confirmation ? (
                          <div>
                            TX: {o.delivery_confirmation.device_transaction_id.slice(0, 12)}...
                            {o.delivery_confirmation.synced_from_offline && (
                              <span className="ml-1 text-amber-700">(Synced Offline)</span>
                            )}
                          </div>
                        ) : (
                          "—"
                        )}
                      </td>
                      <td className="py-3 px-4">
                        <StatusBadge status={o.order_status} />
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Request Creation Modal */}
      {requestTarget && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-white rounded-xl shadow-2xl max-w-md w-full border border-slate-200 overflow-hidden">
            <div className="px-5 py-4 border-b border-slate-200 bg-slate-50 flex items-center justify-between">
              <h3 className="font-semibold text-slate-900">Request Component</h3>
              <button
                type="button"
                onClick={() => setRequestTarget(null)}
                className="text-slate-500 hover:text-slate-800"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <form onSubmit={(e) => void handleSubmitRequest(e)} className="p-5 space-y-4">
              <div className="rounded-lg bg-slate-50 border border-slate-200 p-3 text-xs">
                <div className="font-semibold text-slate-900">{requestTarget.name}</div>
                <div className="font-mono text-slate-500 mt-0.5">
                  {requestTarget.component_code} · Available: {requestTarget.available_stock}{" "}
                  {requestTarget.unit_of_measurement}
                </div>
              </div>

              {reqError && (
                <div className="rounded-lg bg-rose-50 border border-rose-200 p-3 text-xs text-rose-800">
                  {reqError}
                </div>
              )}

              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">
                  Required Quantity ({requestTarget.unit_of_measurement})
                </label>
                <input
                  type="number"
                  required
                  min={1}
                  value={reqQty}
                  onChange={(e) => setReqQty(Math.max(1, Number(e.target.value)))}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
                {reqQty > requestTarget.available_stock && (
                  <p className="text-xs text-amber-700 mt-1">
                    Note: Requested quantity exceeds current available stock (
                    {requestTarget.available_stock}). Worker may partially issue or reject.
                  </p>
                )}
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">
                  Purpose / Machine Requirement
                </label>
                <input
                  type="text"
                  required
                  minLength={3}
                  value={reqPurpose}
                  onChange={(e) => setReqPurpose(e.target.value)}
                  placeholder="e.g. Replace worn die on Finpress mc101"
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">
                  Project / Work Order (Optional)
                </label>
                <input
                  type="text"
                  value={reqProject}
                  onChange={(e) => setReqProject(e.target.value)}
                  placeholder="e.g. PM-Q4-LINE1"
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">
                  Additional Remarks (Optional)
                </label>
                <textarea
                  rows={2}
                  value={reqRemarks}
                  onChange={(e) => setReqRemarks(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>

              <button
                type="submit"
                disabled={submittingReq}
                className="w-full inline-flex items-center justify-center gap-2 py-2.5 px-4 rounded-lg text-sm font-semibold bg-brand-600 text-white hover:bg-brand-700 disabled:opacity-50"
              >
                <Send className="w-4 h-4" />
                {submittingReq ? "Submitting Request..." : "Submit Component Request"}
              </button>
            </form>
          </div>
        </div>
      )}

      <QrCodeDisplayModal order={qrPreviewOrder} onClose={() => setQrPreviewOrder(null)} />
    </Layout>
  );
};
