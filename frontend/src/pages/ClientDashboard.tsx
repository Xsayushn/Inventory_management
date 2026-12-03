import React, { useMemo, useState } from "react";
import {
  CheckCircle2,
  ClipboardList,
  History,
  Package,
  Plus,
  QrCode,
  RotateCcw,
  Search,
  Send,
  X,
} from "lucide-react";
import { Layout, type NavItem } from "../components/Layout";
import { QrScannerPanel } from "../components/QrScannerPanel";
import { StatusBadge } from "../components/StatusBadge";
import { useAuth } from "../context/AuthContext";
import { requestsApi } from "../lib/api";
import { submitOrderScanAction } from "../lib/syncEngine";
import type { ComponentOut } from "../types";

export const ClientDashboard: React.FC = () => {
  const {
    user,
    isOnline,
    forceOfflineMode,
    pendingEvents,
    cachedComponents,
    cachedOrders,
    cachedRequests,
    refreshData,
  } = useAuth();

  const [activeTab, setActiveTab] = useState("catalogue");
  const [searchTerm, setSearchTerm] = useState("");
  const [selectedCategory, setSelectedCategory] = useState("ALL");
  const [requestStatusFilter, setRequestStatusFilter] = useState("ALL");
  const [showSuggestions, setShowSuggestions] = useState(false);
  const [highlightedSuggestion, setHighlightedSuggestion] = useState(-1);

  // Request creation modal state
  const [requestTarget, setRequestTarget] = useState<ComponentOut | null>(null);
  const [reqQty, setReqQty] = useState<number>(1);
  const [reqPurpose, setReqPurpose] = useState("");
  const [reqProject, setReqProject] = useState("");
  const [reqRemarks, setReqRemarks] = useState("");
  const [submittingReq, setSubmittingReq] = useState(false);
  const [reqError, setReqError] = useState<string | null>(null);
  const [banner, setBanner] = useState<string | null>(null);
  const [returnTarget, setReturnTarget] = useState<(typeof cachedOrders)[number] | null>(null);
  const [returnQty, setReturnQty] = useState(1);
  const [returnNotes, setReturnNotes] = useState("");
  const [returnError, setReturnError] = useState<string | null>(null);
  const [submittingReturn, setSubmittingReturn] = useState(false);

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

  const componentSuggestions = useMemo(() => {
    const query = searchTerm.trim().toLowerCase();
    if (!query) return [];
    return [...filteredComponents]
      .sort((a, b) => {
        const score = (component: ComponentOut) => {
          const code = component.component_code.toLowerCase();
          const name = component.name.toLowerCase();
          const part = (component.part_number ?? "").toLowerCase();
          if (code === query || part === query) return 0;
          if (name === query) return 1;
          if (code.startsWith(query) || part.startsWith(query)) return 2;
          if (name.startsWith(query)) return 3;
          return 4;
        };
        return score(a) - score(b) || a.name.localeCompare(b.name);
      })
      .slice(0, 6);
  }, [filteredComponents, searchTerm]);

  const filteredRequests = useMemo(() => {
    return cachedRequests.filter((r) => {
      if (requestStatusFilter === "ALL") return true;
      if (requestStatusFilter === "DISPATCHED" || requestStatusFilter === "COMPLETED") {
        return r.order_status === requestStatusFilter;
      }
      return r.status === requestStatusFilter;
    });
  }, [cachedRequests, requestStatusFilter]);

  const returnableQuantities = useMemo(() => {
    const quantities = new Map<number, number>();
    for (const order of cachedOrders) {
      if (
        order.request_type !== "ISSUE" ||
        order.order_status !== "COMPLETED" ||
        !order.delivery_confirmation
      ) {
        continue;
      }

      const alreadyRequestedOrReturned = cachedRequests
        .filter(
          (request) =>
            request.request_type === "RETURN" &&
            request.return_of_order_id === order.id &&
            (request.status === "PENDING" || request.status === "APPROVED")
        )
        .reduce((total, request) => {
          const returnOrder = cachedOrders.find((candidate) => candidate.id === request.order_id);
          if (returnOrder?.order_status === "CANCELLED") return total;
          if (returnOrder?.order_status === "COMPLETED" && returnOrder.delivery_confirmation) {
            return total + returnOrder.delivery_confirmation.confirmed_quantity;
          }
          return total + (request.approved_quantity ?? request.requested_quantity);
        }, 0);

      quantities.set(
        order.id,
        Math.max(0, order.delivery_confirmation.confirmed_quantity - alreadyRequestedOrReturned)
      );
    }
    return quantities;
  }, [cachedOrders, cachedRequests]);

  const pendingReceiptOrderIds = useMemo(
    () =>
      new Set(
        pendingEvents
          .filter((event) => event.event_type === "DELIVERY_CONFIRM" && event.user_id === user?.id)
          .map((event) => event.order_id)
      ),
    [pendingEvents, user?.id]
  );
  const stats = useMemo(
    () => ({
      pending: cachedRequests.filter((r) => r.status === "PENDING").length,
      readyForScan: cachedOrders.filter(
        (o) =>
          (o.order_status === "APPROVED" || o.order_status === "DISPATCHED") &&
          !pendingReceiptOrderIds.has(o.id)
      ).length,
      offlineReceived: pendingReceiptOrderIds.size,
      completed: cachedOrders.filter((o) => o.order_status === "COMPLETED").length,
    }),
    [cachedRequests, cachedOrders, pendingReceiptOrderIds]
  );

  const navItems: NavItem[] = [
    { id: "catalogue", label: "Component Catalogue", icon: <Package className="w-4 h-4" /> },
    {
      id: "requests",
      label: "My Requests & Tracking",
      icon: <ClipboardList className="w-4 h-4" />,
      badgeCount: stats.pending + stats.readyForScan + stats.offlineReceived,
    },
    {
      id: "scan",
      label: "Scan QR & Confirm Receipt",
      icon: <QrCode className="w-4 h-4" />,
      badgeCount: stats.readyForScan,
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
        purpose: reqPurpose.trim() || "Component request",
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
      setReqError(
        err instanceof TypeError
          ? "Could not reach the inventory server. Check your connection and try again."
          : err instanceof Error
            ? err.message
            : "Unable to submit request."
      );
    } finally {
      setSubmittingReq(false);
    }
  };

  const openRequestForComponent = (component: ComponentOut) => {
    setRequestTarget(component);
    setReqQty(1);
    setReqPurpose("");
    setReqProject("");
    setReqRemarks("");
    setReqError(null);
    setShowSuggestions(false);
  };

  const handleSubmitReturn = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!returnTarget) return;
    if (!isOnline || forceOfflineMode) {
      setReturnError("Submitting a return request requires online connectivity.");
      return;
    }
    const remaining = returnableQuantities.get(returnTarget.id) ?? 0;
    if (returnQty > remaining) {
      setReturnError(`Only ${remaining} units remain available to return.`);
      return;
    }

    setSubmittingReturn(true);
    setReturnError(null);
    try {
      const created = await requestsApi.create({
        component_id: returnTarget.component_id,
        request_type: "RETURN",
        return_of_order_id: returnTarget.id,
        requested_quantity: returnQty,
        purpose: `Return against ${returnTarget.order_number}`,
        remarks: returnNotes || undefined,
      });
      setBanner(`Return request ${created.request_number} submitted for worker approval.`);
      setReturnTarget(null);
      setReturnQty(1);
      setReturnNotes("");
      await refreshData();
      setActiveTab("requests");
    } catch (err) {
      setReturnError(err instanceof Error ? err.message : "Unable to submit return request.");
    } finally {
      setSubmittingReturn(false);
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
          <span className="text-xs font-medium text-slate-500">Waiting for Worker</span>
          <div className="mt-1 text-2xl font-bold text-amber-600">{stats.pending}</div>
        </div>
        <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
          <span className="text-xs font-medium text-slate-500">Ready for Client Scan</span>
          <div className="mt-1 text-2xl font-bold text-sky-600">{stats.readyForScan}</div>
        </div>
        <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
          <span className="text-xs font-medium text-slate-500">Offline Confirmations · Pending Sync</span>
          <div className="mt-1 text-2xl font-bold text-indigo-600">{stats.offlineReceived}</div>
        </div>
        <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
          <span className="text-xs font-medium text-slate-500">Completed Handovers</span>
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
                role="combobox"
                aria-autocomplete="list"
                aria-expanded={showSuggestions && searchTerm.trim().length > 0}
                aria-controls="component-suggestions"
                aria-activedescendant={
                  componentSuggestions[highlightedSuggestion]
                    ? "component-suggestion-" + componentSuggestions[highlightedSuggestion].id
                    : undefined
                }
                type="text"
                value={searchTerm}
                onFocus={() => setShowSuggestions(searchTerm.trim().length > 0)}
                onBlur={(e) => {
                  if (!e.currentTarget.parentElement?.contains(e.relatedTarget as Node | null)) {
                    setShowSuggestions(false);
                  }
                }}
                onChange={(e) => {
                  setSearchTerm(e.target.value);
                  setHighlightedSuggestion(-1);
                  setShowSuggestions(true);
                }}
                onKeyDown={(e) => {
                  if (e.key === "Escape") {
                    setShowSuggestions(false);
                  } else if (e.key === "ArrowDown" && componentSuggestions.length > 0) {
                    e.preventDefault();
                    setShowSuggestions(true);
                    setHighlightedSuggestion((index) =>
                      index < 0 ? 0 : (index + 1) % componentSuggestions.length
                    );
                  } else if (e.key === "ArrowUp" && componentSuggestions.length > 0) {
                    e.preventDefault();
                    setShowSuggestions(true);
                    setHighlightedSuggestion(
                      (index) =>
                        index < 0
                          ? componentSuggestions.length - 1
                          : (index - 1 + componentSuggestions.length) % componentSuggestions.length
                    );
                  } else if (e.key === "Enter" && showSuggestions) {
                    const selectedSuggestion =
                      componentSuggestions[highlightedSuggestion] ?? componentSuggestions[0];
                    if (selectedSuggestion) {
                      e.preventDefault();
                      openRequestForComponent(selectedSuggestion);
                    }
                  }
                }}
                placeholder="Start typing a component name, code, or part number..."
                className="w-full pl-9 pr-3 py-2 text-sm rounded-lg border border-slate-300 focus:ring-2 focus:ring-brand-500 outline-none"
              />
              {showSuggestions && searchTerm.trim() && (
                <div
                  id="component-suggestions"
                  role="listbox"
                  className="absolute left-0 right-0 top-full z-30 mt-1 max-h-80 overflow-y-auto rounded-lg border border-slate-200 bg-white py-1 shadow-xl"
                >
                  {componentSuggestions.length > 0 ? (
                    componentSuggestions.map((component, index) => (
                      <button
                        key={component.id}
                        id={"component-suggestion-" + component.id}
                        type="button"
                        role="option"
                        aria-selected={highlightedSuggestion === index}
                        onMouseEnter={() => setHighlightedSuggestion(index)}
                        onMouseDown={(e) => e.preventDefault()}
                        onClick={() => openRequestForComponent(component)}
                        className={
                          "flex w-full items-center justify-between gap-3 px-3 py-2.5 text-left hover:bg-slate-50 " +
                          (highlightedSuggestion === index ? "bg-slate-50" : "")
                        }
                      >
                        <span className="min-w-0">
                          <span className="block truncate text-sm font-medium text-slate-900">
                            {component.name}
                          </span>
                          <span className="block truncate font-mono text-[11px] text-slate-500">
                            {component.component_code}
                            {component.part_number ? " · " + component.part_number : ""}
                            {component.machine_line ? " · " + component.machine_line : ""}
                          </span>
                        </span>
                        <span className="shrink-0 text-right text-[11px] text-slate-600">
                          <span className="block font-semibold">
                            {component.available_stock} {component.unit_of_measurement}
                          </span>
                          <span className="text-slate-400">available</span>
                        </span>
                      </button>
                    ))
                  ) : (
                    <p className="px-3 py-3 text-sm text-slate-500">
                      {cachedComponents.length === 0
                        ? "No inventory items are loaded yet. Ask the administrator to import the stock workbook."
                        : "No matching components found."}
                    </p>
                  )}
                </div>
              )}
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
                      {cachedComponents.length === 0
                        ? "No inventory items are loaded yet. Ask the administrator to import the stock workbook."
                        : "No matching components found in catalog."}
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
                          onClick={() => openRequestForComponent(c)}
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
                  <th className="py-3 px-4 text-right">Next Step</th>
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
                    const receiptPendingSync =
                      r.order_id !== null && pendingReceiptOrderIds.has(r.order_id);
                    return (
                      <tr key={r.id} className="hover:bg-slate-50/80">
                        <td className="py-3 px-4">
                          <div className="font-mono text-xs font-semibold text-slate-900">
                            {r.request_number}
                          </div>
                          <div className="text-[11px] font-semibold text-slate-500">
                            {r.request_type === "RETURN" ? "RETURN" : "ISSUE"}
                            {r.return_of_order_number && ` · for ${r.return_of_order_number}`}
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
                          {r.remarks && <div className="mt-1 text-slate-500">Note: {r.remarks}</div>}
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
                          {receiptPendingSync ? (
                            <StatusBadge
                              status="PENDING_SYNC"
                              label={r.request_type === "RETURN" ? "RETURNED · PENDING SYNC" : "RECEIVED · PENDING SYNC"}
                            />
                          ) : r.order_status ? (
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
                        <td className="py-3 px-4 text-right text-xs text-slate-600">
                          {receiptPendingSync
                            ? "Saved on this device; will sync when online"
                            : r.order_status === "APPROVED" || r.order_status === "DISPATCHED"
                              ? r.request_type === "RETURN"
                                ? "Scan worker QR to confirm return"
                                : "Scan worker QR to confirm receipt"
                            : r.order_status === "COMPLETED"
                              ? r.request_type === "RETURN"
                                ? "Returned"
                                : "Received"
                              : r.status === "PENDING"
                                ? "Waiting for worker"
                                : "—"}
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
              Completed Delivery &amp; Return History
            </h3>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="bg-slate-50 border-b border-slate-200 text-xs font-semibold text-slate-600">
                  <th className="py-3 px-4">Order</th>
                  <th className="py-3 px-4">Type</th>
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
                    <td colSpan={8} className="py-10 text-center text-slate-400">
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
                        <div className="font-semibold text-slate-700">
                          {o.request_type === "RETURN" ? "Return" : "Issue"}
                        </div>
                        {o.return_of_order_number && (
                          <div className="font-mono text-[10px] text-slate-500">
                            For {o.return_of_order_number}
                          </div>
                        )}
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
                        <div className="flex flex-wrap items-center gap-2">
                          <StatusBadge status={o.order_status} />
                          {o.request_type === "ISSUE" &&
                            (returnableQuantities.get(o.id) ?? 0) > 0 && (
                              <button
                                type="button"
                                onClick={() => {
                                  setReturnTarget(o);
                                  setReturnQty(1);
                                  setReturnError(null);
                                }}
                                className="inline-flex items-center gap-1 rounded-md border border-orange-200 px-2 py-1 text-[11px] font-medium text-orange-800 hover:bg-orange-50"
                              >
                                <RotateCcw className="h-3 w-3" /> Return ({returnableQuantities.get(o.id)})
                              </button>
                            )}
                        </div>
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
                  Purpose / Machine Requirement (Optional)
                </label>
                <input
                  type="text"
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
                disabled={submittingReq || !isOnline || forceOfflineMode}
                className="w-full inline-flex items-center justify-center gap-2 py-2.5 px-4 rounded-lg text-sm font-semibold bg-brand-600 text-white hover:bg-brand-700 disabled:opacity-50"
              >
                <Send className="w-4 h-4" />
                {submittingReq ? "Submitting Request..." : "Submit Component Request"}
              </button>
              {(!isOnline || forceOfflineMode) && (
                <p className="text-center text-xs text-amber-700">
                  Connect to the internet and turn off Offline Mode to submit a request.
                </p>
              )}
            </form>
          </div>
        </div>
      )}

      {returnTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-sm">
          <div className="w-full max-w-md overflow-hidden rounded-xl border border-slate-200 bg-white shadow-2xl">
            <div className="flex items-center justify-between border-b border-slate-200 bg-slate-50 px-5 py-4">
              <div>
                <h3 className="font-semibold text-slate-900">Request a Component Return</h3>
                <p className="mt-0.5 text-xs text-slate-500">Worker approval is required before handover.</p>
              </div>
              <button type="button" onClick={() => setReturnTarget(null)} className="text-slate-500 hover:text-slate-800">
                <X className="h-4 w-4" />
              </button>
            </div>
            <form onSubmit={(e) => void handleSubmitReturn(e)} className="space-y-4 p-5">
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs">
                <div className="font-semibold text-slate-900">{returnTarget.component_name}</div>
                <div className="mt-1 font-mono text-slate-500">
                  {returnTarget.component_code} · Original order {returnTarget.order_number}
                </div>
                <div className="mt-1 text-slate-600">
                  Available to return: {returnableQuantities.get(returnTarget.id) ?? 0} {returnTarget.unit_of_measurement}
                </div>
              </div>
              {returnError && (
                <div className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800">
                  {returnError}
                </div>
              )}
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">
                  Quantity to return ({returnTarget.unit_of_measurement})
                </label>
                <input
                  type="number"
                  required
                  min={1}
                  max={returnableQuantities.get(returnTarget.id) ?? 0}
                  value={returnQty}
                  onChange={(e) => setReturnQty(Math.max(1, Number(e.target.value)))}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">Return note (optional)</label>
                <textarea
                  rows={2}
                  value={returnNotes}
                  onChange={(e) => setReturnNotes(e.target.value)}
                  placeholder="Condition or reason for return"
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <button
                type="submit"
                disabled={submittingReturn || !isOnline || forceOfflineMode || (returnableQuantities.get(returnTarget.id) ?? 0) < 1}
                className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-orange-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-orange-700 disabled:opacity-50"
              >
                <RotateCcw className="h-4 w-4" />
                {submittingReturn ? "Submitting Return..." : "Submit Return Request"}
              </button>
            </form>
          </div>
        </div>
      )}

    </Layout>
  );
};
