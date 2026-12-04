import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Activity,
  BarChart3,
  Boxes,
  CheckCircle2,
  Download,
  Edit3,
  FileSpreadsheet,
  Filter,
  History,
  Plus,
  QrCode,
  ShieldAlert,
  Sliders,
  Trash2,
  Truck,
  Upload,
  UserPlus,
  Users,
  X,
} from "lucide-react";
import { Layout, type NavItem } from "../components/Layout";
import { QrCodeDisplayModal } from "../components/QrCodeDisplayModal";
import { StatusBadge } from "../components/StatusBadge";
import { useAuth } from "../context/AuthContext";
import {
  authApi,
  componentsApi,
  downloadAuthenticatedBlob,
  excelApi,
  ordersApi,
  reportsApi,
} from "../lib/api";
import type {
  AuditLogOut,
  ComponentOut,
  DashboardAnalyticsOut,
  ExcelImportMode,
  ExcelImportPreviewResponse,
  InventoryTransactionOut,
  OfflineSyncLogOut,
  OrderOut,
  UserOut,
  UserRole,
} from "../types";

const EXCEL_IMPORT_CHUNK_SIZE = 250;

export const AdminDashboard: React.FC = () => {
  const { user, isOnline, forceOfflineMode, cachedComponents, dataRevision, refreshData } =
    useAuth();

  const [activeTab, setActiveTab] = useState("overview");
  const [banner, setBanner] = useState<{ kind: "success" | "error"; text: string } | null>(null);

  // Server data
  const [analytics, setAnalytics] = useState<DashboardAnalyticsOut | null>(null);
  const [usersList, setUsersList] = useState<UserOut[]>([]);
  const [filteredOrders, setFilteredOrders] = useState<OrderOut[]>([]);
  const [ledgerTxs, setLedgerTxs] = useState<InventoryTransactionOut[]>([]);
  const [auditLogs, setAuditLogs] = useState<AuditLogOut[]>([]);
  const [syncLogs, setSyncLogs] = useState<OfflineSyncLogOut[]>([]);

  // Inventory search/filter
  const [compSearch, setCompSearch] = useState("");
  const [lowStockFilter, setLowStockFilter] = useState(false);

  // Order multi-filters
  const [ordStatusFilter, setOrdStatusFilter] = useState("");
  const [ordClientFilter, setOrdClientFilter] = useState("");
  const [ordWorkerFilter, setOrdWorkerFilter] = useState("");
  const [ordCompFilter, setOrdCompFilter] = useState("");
  const [ordDateFrom, setOrdDateFrom] = useState("");
  const [ordDateTo, setOrdDateTo] = useState("");

  // Audit sub-tab
  const [auditSubTab, setAuditSubTab] = useState<"ledger" | "audits" | "sync">("ledger");

  // Modals
  const [addCompOpen, setAddCompOpen] = useState(false);
  const [editCompTarget, setEditCompTarget] = useState<ComponentOut | null>(null);
  const [adjustTarget, setAdjustTarget] = useState<ComponentOut | null>(null);
  const [adjustDelta, setAdjustDelta] = useState<number>(1);
  const [adjustReason, setAdjustReason] = useState("");

  const [createUserOpen, setCreateUserOpen] = useState(false);
  const [qrModalOrder, setQrModalOrder] = useState<OrderOut | null>(null);

  // New Component form
  const [newComp, setNewComp] = useState({
    component_code: "",
    name: "",
    category: "Finpress Tooling",
    machine_line: "",
    part_number: "",
    sap_part_code: "",
    unit_of_measurement: "PCS",
    storage_location: "",
    supplier_details: "",
    minimum_stock_threshold: 5,
    initial_stock: 0,
  });

  // Edit Component form
  const [editCompForm, setEditCompForm] = useState({
    name: "",
    category: "",
    machine_line: "",
    storage_location: "",
    minimum_stock_threshold: 5,
  });

  // New User form
  const [newUserForm, setNewUserForm] = useState<{
    full_name: string;
    email: string;
    password: string;
    role: UserRole;
    employee_code: string;
    department: string;
  }>({
    full_name: "",
    email: "",
    password: "",
    role: "worker",
    employee_code: "",
    department: "",
  });

  // Excel import state
  const [importMode, setImportMode] = useState<ExcelImportMode>("upsert_merge");
  const [excelFile, setExcelFile] = useState<File | null>(null);
  const [excelPreview, setExcelPreview] = useState<ExcelImportPreviewResponse | null>(null);
  const [excelCommitReason, setExcelCommitReason] = useState("Admin Excel stock reconciliation");
  const [excelBusy, setExcelBusy] = useState(false);

  const loadFilteredOrders = useCallback(async () => {
    if (!isOnline || forceOfflineMode) return;
    try {
      const orders = await ordersApi.list({
        order_status: ordStatusFilter || undefined,
        client_id: ordClientFilter ? Number(ordClientFilter) : undefined,
        worker_id: ordWorkerFilter ? Number(ordWorkerFilter) : undefined,
        component_id: ordCompFilter ? Number(ordCompFilter) : undefined,
        date_from: ordDateFrom ? `${ordDateFrom}T00:00:00Z` : undefined,
        date_to: ordDateTo ? `${ordDateTo}T23:59:59Z` : undefined,
      });
      setFilteredOrders(orders);
    } catch {
      // Ignore transient load error
    }
  }, [
    isOnline,
    forceOfflineMode,
    ordStatusFilter,
    ordClientFilter,
    ordWorkerFilter,
    ordCompFilter,
    ordDateFrom,
    ordDateTo,
  ]);

  const loadAdminData = useCallback(async () => {
    if (!isOnline || forceOfflineMode) return;
    try {
      const [dash, usrs] = await Promise.all([
        reportsApi.dashboardAnalytics(),
        authApi.listUsers(),
      ]);
      setAnalytics(dash);
      setUsersList(usrs);
      await loadFilteredOrders();

      const [txs, audits, syncs] = await Promise.all([
        componentsApi.transactions({ limit: 200 }),
        reportsApi.auditLogs(),
        ordersApi.syncLogs(),
      ]);
      setLedgerTxs(txs);
      setAuditLogs(audits);
      setSyncLogs(syncs);
    } catch {
      // Handled smoothly
    }
  }, [isOnline, forceOfflineMode, loadFilteredOrders]);

  useEffect(() => {
    void loadAdminData();
  }, [loadAdminData, dataRevision]);

  const visibleComponents = useMemo(() => {
    const q = compSearch.trim().toLowerCase();
    return cachedComponents.filter((c) => {
      if (lowStockFilter && !c.is_low_stock) return false;
      if (!q) return true;
      return (
        c.component_code.toLowerCase().includes(q) ||
        c.name.toLowerCase().includes(q) ||
        c.category.toLowerCase().includes(q) ||
        (c.storage_location ?? "").toLowerCase().includes(q)
      );
    });
  }, [cachedComponents, compSearch, lowStockFilter]);

  const navItems: NavItem[] = [
    { id: "overview", label: "Analytics & Alerts", icon: <BarChart3 className="w-4 h-4" /> },
    {
      id: "inventory",
      label: "Inventory & Stock",
      icon: <Boxes className="w-4 h-4" />,
      badgeCount: analytics?.low_stock_count ?? 0,
    },
    { id: "excel", label: "Excel Import & Export", icon: <FileSpreadsheet className="w-4 h-4" /> },
    { id: "users", label: "User Accounts", icon: <Users className="w-4 h-4" /> },
    { id: "orders", label: "Requests & Orders", icon: <Truck className="w-4 h-4" /> },
    { id: "audits", label: "Ledger, Audit & Sync", icon: <History className="w-4 h-4" /> },
  ];

  const handleDownloadExport = async (apiPath: string, filename: string) => {
    try {
      const blob = await downloadAuthenticatedBlob(apiPath);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setBanner({
        kind: "error",
        text: err instanceof Error ? err.message : "Download failed.",
      });
    }
  };

  const handleCreateComponent = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const created = await componentsApi.create({
        ...newComp,
        part_number: newComp.part_number || null,
        sap_part_code: newComp.sap_part_code || null,
        machine_line: newComp.machine_line || null,
        storage_location: newComp.storage_location || null,
        supplier_details: newComp.supplier_details || null,
      });
      setAddCompOpen(false);
      setNewComp({
        component_code: "",
        name: "",
        category: "Finpress Tooling",
        machine_line: "",
        part_number: "",
        sap_part_code: "",
        unit_of_measurement: "PCS",
        storage_location: "",
        supplier_details: "",
        minimum_stock_threshold: 5,
        initial_stock: 0,
      });
      setBanner({ kind: "success", text: `Created component ${created.component_code}.` });
      await refreshData();
    } catch (err) {
      setBanner({ kind: "error", text: err instanceof Error ? err.message : "Create failed." });
    }
  };

  const handleEditComponent = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editCompTarget) return;
    try {
      await componentsApi.update(editCompTarget.id, editCompForm);
      setEditCompTarget(null);
      setBanner({
        kind: "success",
        text: `Updated metadata & threshold for ${editCompTarget.component_code}.`,
      });
      await refreshData();
    } catch (err) {
      setBanner({ kind: "error", text: err instanceof Error ? err.message : "Update failed." });
    }
  };

  const handleDeleteComponent = async (c: ComponentOut) => {
    if (!window.confirm(`Delete or deactivate ${c.component_code} (${c.name})?`)) return;
    try {
      const res = await componentsApi.remove(c.id);
      setBanner({ kind: "success", text: res.detail });
      await refreshData();
    } catch (err) {
      setBanner({ kind: "error", text: err instanceof Error ? err.message : "Delete failed." });
    }
  };

  const handleManualAdjustSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!adjustTarget) return;
    try {
      const updated = await componentsApi.adjustStock(adjustTarget.id, {
        delta: adjustDelta,
        reason: adjustReason,
      });
      setAdjustTarget(null);
      setAdjustReason("");
      setBanner({
        kind: "success",
        text: `Adjusted ${updated.component_code} stock by ${
          adjustDelta > 0 ? `+${adjustDelta}` : adjustDelta
        }. Available: ${updated.available_stock}.`,
      });
      await refreshData();
    } catch (err) {
      setBanner({
        kind: "error",
        text: err instanceof Error ? err.message : "Adjustment failed.",
      });
    }
  };

  const handleExcelPreview = async () => {
    if (!excelFile) return;
    setExcelBusy(true);
    setBanner(null);
    try {
      const prev = await excelApi.previewImport(excelFile, importMode);
      setExcelPreview(prev);
      setBanner(null);
    } catch (err) {
      setBanner({
        kind: "error",
        text:
          err instanceof TypeError
            ? "The inventory API disconnected during workbook validation. Check that indusqr-api is healthy in Render before retrying."
            : err instanceof Error
              ? err.message
              : "Excel preview failed.",
      });
    } finally {
      setExcelBusy(false);
    }
  };

  const handleExcelConfirm = async () => {
    if (!excelPreview) return;
    setExcelBusy(true);
    const rows = excelPreview.rows;
    let processedRows = 0;
    let insertedCount = 0;
    let updatedCount = 0;
    let skippedCount = 0;
    try {
      for (let start = 0; start < rows.length; start += EXCEL_IMPORT_CHUNK_SIZE) {
        const rowChunk = rows.slice(start, start + EXCEL_IMPORT_CHUNK_SIZE);
        const batchNumber = Math.floor(start / EXCEL_IMPORT_CHUNK_SIZE) + 1;
        const isFinalBatch = start + rowChunk.length >= rows.length;
        const res = await excelApi.confirmImport({
          filename: excelPreview.filename,
          import_mode: excelPreview.import_mode,
          reason: excelCommitReason,
          notify_clients: isFinalBatch || batchNumber % 4 === 0,
          rows: rowChunk,
        });
        insertedCount += res.inserted_count;
        updatedCount += res.updated_count;
        skippedCount += res.skipped_count;
        processedRows += rowChunk.length;
        setBanner({
          kind: "success",
          text: `Importing workbook: ${processedRows} of ${rows.length} rows processed. Keep this page open.`,
        });
      }

      setBanner({
        kind: "success",
        text: `Excel import committed: ${insertedCount} inserted, ${updatedCount} updated, ${skippedCount} skipped.`,
      });
      setExcelPreview(null);
      setExcelFile(null);
      void refreshData().catch(() => undefined);
    } catch (err) {
      setExcelPreview(null);
      setBanner({
        kind: "error",
        text:
          err instanceof TypeError
            ? `The import connection stopped after ${processedRows} of ${rows.length} rows were confirmed. The current batch may also have committed. Preview the workbook again before retrying; completed batches can be reconciled safely.`
            : err instanceof Error
              ? `The import stopped after ${processedRows} of ${rows.length} rows were confirmed. Preview the workbook again before retrying. ${err.message}`
              : "Excel commit failed.",
      });
    } finally {
      setExcelBusy(false);
    }
  };

  const handleCreateUser = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const created = await authApi.createUser({
        ...newUserForm,
        employee_code: newUserForm.employee_code || undefined,
        department: newUserForm.department || undefined,
      });
      setCreateUserOpen(false);
      setNewUserForm({
        full_name: "",
        email: "",
        password: "",
        role: "worker",
        employee_code: "",
        department: "",
      });
      setBanner({
        kind: "success",
        text: `Created ${created.role} account for ${created.full_name}.`,
      });
      await loadAdminData();
    } catch (err) {
      setBanner({
        kind: "error",
        text: err instanceof Error ? err.message : "User creation failed.",
      });
    }
  };

  const handleToggleUserStatus = async (target: UserOut) => {
    const actionLabel = target.is_active ? "deactivate" : "activate";
    const reason = window.prompt(`Reason to ${actionLabel} ${target.email}:`);
    if (!reason || reason.trim().length < 3) return;
    try {
      await authApi.updateUserStatus(target.id, {
        is_active: !target.is_active,
        reason: reason.trim(),
      });
      setBanner({
        kind: "success",
        text: `${target.email} is now ${!target.is_active ? "ACTIVE" : "DEACTIVATED"}.`,
      });
      await loadAdminData();
    } catch (err) {
      setBanner({
        kind: "error",
        text: err instanceof Error ? err.message : "Failed to update user status.",
      });
    }
  };

  if (!user) return null;

  return (
    <Layout
      title="Administrator Control Center"
      navItems={navItems}
      activeTab={activeTab}
      onTabChange={setActiveTab}
    >
      {banner && (
        <div
          className={`mb-4 rounded-lg border px-4 py-2.5 text-sm flex items-center justify-between ${
            banner.kind === "success"
              ? "bg-emerald-50 border-emerald-200 text-emerald-900"
              : "bg-rose-50 border-rose-200 text-rose-900"
          }`}
        >
          <span className="flex items-center gap-2">
            {banner.kind === "success" ? (
              <CheckCircle2 className="w-4 h-4 text-emerald-600" />
            ) : (
              <ShieldAlert className="w-4 h-4 text-rose-600" />
            )}
            {banner.text}
          </span>
          <button type="button" onClick={() => setBanner(null)}>
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      {/* TAB 1: ANALYTICS OVERVIEW */}
      {activeTab === "overview" && analytics && (
        <div className="space-y-6">
          <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-4">
            <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
              <span className="text-xs text-slate-500">Total Components</span>
              <div className="text-2xl font-bold text-slate-900 mt-1">
                {analytics.total_components}
              </div>
            </div>
            <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
              <span className="text-xs text-slate-500">Available Stock</span>
              <div className="text-2xl font-bold text-emerald-600 mt-1">
                {analytics.available_stock_units}
              </div>
            </div>
            <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
              <span className="text-xs text-slate-500">Reserved Units</span>
              <div className="text-2xl font-bold text-sky-600 mt-1">
                {analytics.reserved_stock_units}
              </div>
            </div>
            <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
              <span className="text-xs text-slate-500">Pending Requests</span>
              <div className="text-2xl font-bold text-amber-600 mt-1">
                {analytics.pending_requests_count}
              </div>
            </div>
            <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
              <span className="text-xs text-slate-500">Completed Deliveries</span>
              <div className="text-2xl font-bold text-indigo-600 mt-1">
                {analytics.completed_deliveries_count}
              </div>
            </div>
            <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
              <span className="text-xs text-slate-500">Low-Stock Alerts</span>
              <div className="text-2xl font-bold text-rose-600 mt-1">
                {analytics.low_stock_count}
              </div>
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            {/* Category Breakdown */}
            <div className="bg-white rounded-xl border border-slate-200 shadow-sm p-5 space-y-4">
              <div className="flex items-center gap-2">
                <Activity className="w-4 h-4 text-brand-600" />
                <h3 className="text-sm font-semibold text-slate-900">
                  Inventory Distribution by Category
                </h3>
              </div>
              <div className="space-y-3">
                {analytics.category_breakdown.map((cat) => {
                  const maxUnits = Math.max(
                    1,
                    ...analytics.category_breakdown.map((b) => b.total_units)
                  );
                  const pct = Math.max(4, Math.round((cat.total_units / maxUnits) * 100));
                  return (
                    <div key={cat.category} className="space-y-1 text-xs">
                      <div className="flex justify-between">
                        <span className="font-medium text-slate-800">
                          {cat.category} ({cat.component_count} SKUs)
                        </span>
                        <span className="font-mono text-slate-600">
                          {cat.available_units} avail / {cat.total_units} total
                        </span>
                      </div>
                      <div className="w-full h-2 bg-slate-100 rounded-full overflow-hidden">
                        <div className="h-full bg-brand-600 rounded-full" style={{ width: `${pct}%` }} />
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>

            {/* Low Stock Alerts Table */}
            <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
              <div className="px-5 py-4 border-b border-slate-200 flex items-center justify-between">
                <h3 className="text-sm font-semibold text-slate-900">
                  Active Low-Stock Alerts ({analytics.low_stock_items.length})
                </h3>
                <button
                  type="button"
                  onClick={() => {
                    setLowStockFilter(true);
                    setActiveTab("inventory");
                  }}
                  className="text-xs text-brand-600 font-medium hover:underline"
                >
                  Replenish in Inventory →
                </button>
              </div>
              <div className="divide-y divide-slate-200 max-h-80 overflow-y-auto">
                {analytics.low_stock_items.length === 0 ? (
                  <div className="p-6 text-center text-xs text-slate-400">
                    All components are above minimum stock thresholds.
                  </div>
                ) : (
                  analytics.low_stock_items.map((item) => (
                    <div
                      key={item.component_id}
                      className="px-5 py-3 flex items-center justify-between text-xs"
                    >
                      <div>
                        <div className="font-semibold text-slate-900">{item.name}</div>
                        <div className="font-mono text-slate-500">
                          {item.component_code} · {item.storage_location ?? "Main Store"}
                        </div>
                      </div>
                      <div className="text-right">
                        <span className="font-bold text-rose-700">{item.available_stock}</span> /{" "}
                        <span className="text-slate-500">min {item.minimum_stock_threshold}</span>
                      </div>
                    </div>
                  ))
                )}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* TAB 2: INVENTORY CRUD & MANUAL ADJUSTMENT */}
      {activeTab === "inventory" && (
        <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
          <div className="p-4 border-b border-slate-200 flex flex-wrap gap-3 items-center justify-between">
            <div className="flex flex-wrap gap-2 items-center flex-1">
              <input
                type="text"
                value={compSearch}
                onChange={(e) => setCompSearch(e.target.value)}
                placeholder="Filter by IND code, name, category, location..."
                className="px-3 py-2 text-sm rounded-lg border border-slate-300 w-72"
              />
              <label className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-700 cursor-pointer">
                <input
                  type="checkbox"
                  checked={lowStockFilter}
                  onChange={(e) => setLowStockFilter(e.target.checked)}
                  className="accent-rose-600"
                />
                Low Stock Only
              </label>
            </div>
            <button
              type="button"
              onClick={() => setAddCompOpen(true)}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-sm font-medium bg-brand-600 text-white hover:bg-brand-700"
            >
              <Plus className="w-4 h-4" /> Add Component
            </button>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-sm">
              <thead>
                <tr className="bg-slate-50 border-b border-slate-200 text-xs font-semibold text-slate-600">
                  <th className="py-3 px-4">Component</th>
                  <th className="py-3 px-4">Category / Location</th>
                  <th className="py-3 px-4 text-right">Total</th>
                  <th className="py-3 px-4 text-right">Available</th>
                  <th className="py-3 px-4 text-right">Reserved</th>
                  <th className="py-3 px-4 text-right">Min Alert</th>
                  <th className="py-3 px-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {visibleComponents.map((c) => (
                  <tr key={c.id} className="hover:bg-slate-50/70">
                    <td className="py-3 px-4">
                      <div className="font-medium text-slate-900">{c.name}</div>
                      <div className="text-xs font-mono text-slate-500">{c.component_code}</div>
                    </td>
                    <td className="py-3 px-4 text-xs text-slate-600">
                      <div className="font-medium text-slate-800">{c.category}</div>
                      <div>{c.storage_location ?? "Main Store"}</div>
                    </td>
                    <td className="py-3 px-4 text-right tabular-nums">{c.total_stock}</td>
                    <td className="py-3 px-4 text-right font-semibold tabular-nums">
                      {c.available_stock}
                    </td>
                    <td className="py-3 px-4 text-right text-slate-500 tabular-nums">
                      {c.reserved_stock}
                    </td>
                    <td className="py-3 px-4 text-right text-xs tabular-nums">
                      {c.minimum_stock_threshold}{" "}
                      {c.is_low_stock && <StatusBadge status="LOW_STOCK" />}
                    </td>
                    <td className="py-3 px-4 text-right space-x-1">
                      <button
                        type="button"
                        onClick={() => {
                          setAdjustTarget(c);
                          setAdjustDelta(5);
                          setAdjustReason("");
                        }}
                        title="Manual Stock Adjust"
                        className="inline-flex items-center gap-1 px-2 py-1 rounded border border-slate-300 text-xs hover:bg-slate-100"
                      >
                        <Sliders className="w-3.5 h-3.5" /> Adjust
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setEditCompTarget(c);
                          setEditCompForm({
                            name: c.name,
                            category: c.category,
                            machine_line: c.machine_line ?? "",
                            storage_location: c.storage_location ?? "",
                            minimum_stock_threshold: c.minimum_stock_threshold,
                          });
                        }}
                        className="p-1.5 rounded border border-slate-200 text-slate-600 hover:bg-slate-100"
                        title="Edit component & threshold"
                      >
                        <Edit3 className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleDeleteComponent(c)}
                        className="p-1.5 rounded border border-rose-200 text-rose-600 hover:bg-rose-50"
                        title="Delete / Deactivate"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* TAB 3: EXCEL INTEGRATION */}
      {activeTab === "excel" && (
        <div className="space-y-6">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-4">
              <h3 className="text-sm font-semibold text-slate-900">
                Export Inventory &amp; Reports to Excel (.xlsx)
              </h3>
              <p className="text-xs text-slate-500">
                Download live PostgreSQL inventory levels, component balances, or complete transaction
                movements formatted as Excel workbooks.
              </p>
              <div className="flex flex-wrap gap-2.5">
                <button
                  type="button"
                  onClick={() =>
                    void handleDownloadExport("/excel/export/inventory", "indus_inventory_export.xlsx")
                  }
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-sm font-medium bg-slate-900 text-white hover:bg-slate-800"
                >
                  <Download className="w-4 h-4" /> Export Inventory (.xlsx)
                </button>
                <button
                  type="button"
                  onClick={() =>
                    void handleDownloadExport(
                      "/excel/export/transactions",
                      "indus_transactions_export.xlsx"
                    )
                  }
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-sm font-medium bg-brand-600 text-white hover:bg-brand-700"
                >
                  <Download className="w-4 h-4" /> Export Transactions (.xlsx)
                </button>
                <button
                  type="button"
                  onClick={() =>
                    void handleDownloadExport("/excel/template", "inventory_import_template.xlsx")
                  }
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-sm font-medium border border-slate-300 text-slate-700 hover:bg-slate-50"
                >
                  Download Import Template
                </button>
              </div>
            </div>

            <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-4">
              <h3 className="text-sm font-semibold text-slate-900">
                Import Excel Inventory (Validated Preview → Confirm)
              </h3>
              <p className="text-xs text-slate-500">
                Supports both clean flat Excel tables and Indus Tool Room multi-sheet workbooks.
                Detects duplicates and invalid rows before applying changes.
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">
                    Import Mode
                  </label>
                  <select
                    value={importMode}
                    disabled={excelBusy}
                    onChange={(e) => {
                      setImportMode(e.target.value as ExcelImportMode);
                      setExcelPreview(null);
                      setBanner(null);
                    }}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm bg-white"
                  >
                    <option value="upsert_merge">Upsert &amp; Update Stock</option>
                    <option value="insert_new_only">Insert New Components Only</option>
                    <option value="update_stock_only">Update Existing Stock Only</option>
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">
                    Workbook (.xlsx)
                  </label>
                  <input
                    type="file"
                    accept=".xlsx,.xlsm,.xls"
                    disabled={excelBusy}
                    onChange={(e) => {
                      setExcelFile(e.target.files?.[0] ?? null);
                      setExcelPreview(null);
                      setBanner(null);
                    }}
                    className="w-full text-xs text-slate-600 file:mr-2 file:py-1.5 file:px-3 file:rounded-lg file:border-0 file:bg-slate-100 file:text-slate-700"
                  />
                </div>
              </div>
              <button
                type="button"
                disabled={!excelFile || excelBusy}
                onClick={() => void handleExcelPreview()}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-sm font-semibold bg-brand-600 text-white hover:bg-brand-700 disabled:opacity-40"
              >
                <Upload className="w-4 h-4" />
                {excelBusy
                  ? excelPreview
                    ? "Applying Import..."
                    : "Validating Workbook..."
                  : "Validate & Preview Changes"}
              </button>
            </div>
          </div>

          {excelPreview && (
            <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden space-y-4 p-5">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h4 className="text-sm font-semibold text-slate-900">
                    Validation Preview: {excelPreview.filename} ({excelPreview.detected_format})
                  </h4>
                  <p className="text-xs text-slate-500">
                    Scanned {excelPreview.total_rows_scanned} rows — Inserts:{" "}
                    <strong className="text-emerald-700">{excelPreview.valid_insert_count}</strong>,
                    Updates: <strong className="text-sky-700">{excelPreview.valid_update_count}</strong>,
                    Duplicates:{" "}
                    <strong className="text-amber-700">{excelPreview.duplicate_count}</strong>,
                    Invalid: <strong className="text-rose-700">{excelPreview.invalid_count}</strong>,
                    Skipped: <strong>{excelPreview.skipped_count}</strong>
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <input
                    type="text"
                    value={excelCommitReason}
                    onChange={(e) => setExcelCommitReason(e.target.value)}
                    placeholder="Import audit reason"
                    className="px-3 py-1.5 text-xs rounded-lg border border-slate-300 w-60"
                  />
                  <button
                    type="button"
                    disabled={
                      excelBusy ||
                      (excelPreview.valid_insert_count === 0 &&
                        excelPreview.valid_update_count === 0)
                    }
                    onClick={() => void handleExcelConfirm()}
                    className="px-4 py-2 rounded-lg text-xs font-semibold bg-emerald-600 text-white hover:bg-emerald-700 disabled:opacity-40"
                  >
                    {excelBusy ? "Applying Batches..." : "Confirm &amp; Apply Valid Rows"}
                  </button>
                </div>
              </div>

              <div className="overflow-x-auto max-h-96 border border-slate-200 rounded-lg">
                <table className="w-full text-left border-collapse text-xs">
                  <thead className="sticky top-0 bg-slate-50 border-b border-slate-200 text-slate-600">
                    <tr>
                      <th className="py-2.5 px-3">Row / Sheet</th>
                      <th className="py-2.5 px-3">Component ID &amp; Name</th>
                      <th className="py-2.5 px-3 text-right">Current</th>
                      <th className="py-2.5 px-3 text-right">Incoming</th>
                      <th className="py-2.5 px-3">Action</th>
                      <th className="py-2.5 px-3">Validation Issues</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-200">
                    {excelPreview.rows.slice(0, 200).map((row, idx) => (
                      <tr key={`${row.sheet_name}-${row.row_number}-${idx}`}>
                        <td className="py-2 px-3 font-mono text-slate-500">
                          {row.sheet_name} #{row.row_number}
                        </td>
                        <td className="py-2 px-3">
                          <div className="font-mono font-semibold text-slate-900">
                            {row.component_code}
                          </div>
                          <div className="text-slate-600">{row.name}</div>
                        </td>
                        <td className="py-2 px-3 text-right tabular-nums">
                          {row.existing_stock ?? "—"}
                        </td>
                        <td className="py-2 px-3 text-right tabular-nums font-medium">
                          {row.incoming_stock ?? "—"}
                        </td>
                        <td className="py-2 px-3">
                          <StatusBadge status={row.action} />
                        </td>
                        <td className="py-2 px-3 text-rose-700">
                          {row.errors.length > 0 ? row.errors.join("; ") : "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}

      {/* TAB 4: USERS MANAGEMENT */}
      {activeTab === "users" && (
        <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
          <div className="p-4 border-b border-slate-200 flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-900">
              System Users (Clients, Workers &amp; Administrators)
            </h3>
            <button
              type="button"
              onClick={() => setCreateUserOpen(true)}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-sm font-medium bg-brand-600 text-white hover:bg-brand-700"
            >
              <UserPlus className="w-4 h-4" /> New User
            </button>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-sm">
              <thead>
                <tr className="bg-slate-50 border-b border-slate-200 text-xs font-semibold text-slate-600">
                  <th className="py-3 px-4">User</th>
                  <th className="py-3 px-4">Role</th>
                  <th className="py-3 px-4">Employee Code / Dept</th>
                  <th className="py-3 px-4">Account Status</th>
                  <th className="py-3 px-4 text-right">Control</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {usersList.map((u) => (
                  <tr key={u.id}>
                    <td className="py-3 px-4">
                      <div className="font-medium text-slate-900">{u.full_name}</div>
                      <div className="text-xs text-slate-500">{u.email}</div>
                    </td>
                    <td className="py-3 px-4 capitalize text-xs font-semibold text-slate-700">
                      {u.role}
                    </td>
                    <td className="py-3 px-4 text-xs text-slate-600">
                      {u.employee_code ?? "—"} · {u.department ?? "—"}
                    </td>
                    <td className="py-3 px-4">
                      <StatusBadge
                        status={u.is_active ? "OK" : "REJECTED"}
                        label={u.is_active ? "ACTIVE" : "DEACTIVATED"}
                      />
                    </td>
                    <td className="py-3 px-4 text-right">
                      {u.id !== user.id && (
                        <button
                          type="button"
                          onClick={() => void handleToggleUserStatus(u)}
                          className={`px-3 py-1.5 rounded-lg text-xs font-medium border ${
                            u.is_active
                              ? "border-rose-200 text-rose-700 hover:bg-rose-50"
                              : "border-emerald-200 text-emerald-700 hover:bg-emerald-50"
                          }`}
                        >
                          {u.is_active ? "Deactivate" : "Activate"}
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* TAB 5: REQUESTS & ORDERS MULTI-FILTER MONITOR */}
      {activeTab === "orders" && (
        <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
          <div className="p-4 border-b border-slate-200 space-y-3">
            <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
              <Filter className="w-4 h-4 text-brand-600" />
              Orders, Dispatches &amp; Delivery Confirmation Monitor
            </div>
            <div className="grid grid-cols-2 md:grid-cols-6 gap-2 text-xs">
              <select
                value={ordStatusFilter}
                onChange={(e) => setOrdStatusFilter(e.target.value)}
                className="rounded-lg border border-slate-300 px-2.5 py-2 bg-white"
              >
                <option value="">All Statuses</option>
                <option value="APPROVED">APPROVED</option>
                <option value="DISPATCHED">DISPATCHED</option>
                <option value="COMPLETED">COMPLETED</option>
                <option value="CANCELLED">CANCELLED</option>
              </select>
              <select
                value={ordClientFilter}
                onChange={(e) => setOrdClientFilter(e.target.value)}
                className="rounded-lg border border-slate-300 px-2.5 py-2 bg-white"
              >
                <option value="">All Clients</option>
                {usersList
                  .filter((u) => u.role === "client")
                  .map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.full_name}
                    </option>
                  ))}
              </select>
              <select
                value={ordWorkerFilter}
                onChange={(e) => setOrdWorkerFilter(e.target.value)}
                className="rounded-lg border border-slate-300 px-2.5 py-2 bg-white"
              >
                <option value="">All Workers</option>
                {usersList
                  .filter((u) => u.role === "worker")
                  .map((w) => (
                    <option key={w.id} value={w.id}>
                      {w.full_name}
                    </option>
                  ))}
              </select>
              <select
                value={ordCompFilter}
                onChange={(e) => setOrdCompFilter(e.target.value)}
                className="rounded-lg border border-slate-300 px-2.5 py-2 bg-white"
              >
                <option value="">All Components</option>
                {cachedComponents.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.component_code}
                  </option>
                ))}
              </select>
              <input
                type="date"
                value={ordDateFrom}
                onChange={(e) => setOrdDateFrom(e.target.value)}
                className="rounded-lg border border-slate-300 px-2.5 py-2 bg-white"
              />
              <input
                type="date"
                value={ordDateTo}
                onChange={(e) => setOrdDateTo(e.target.value)}
                className="rounded-lg border border-slate-300 px-2.5 py-2 bg-white"
              />
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="bg-slate-50 border-b border-slate-200 font-semibold text-slate-600">
                  <th className="py-3 px-4">Order / Request</th>
                  <th className="py-3 px-4">Client / Worker</th>
                  <th className="py-3 px-4">Component</th>
                  <th className="py-3 px-4">Qtys</th>
                  <th className="py-3 px-4">Separated Statuses</th>
                  <th className="py-3 px-4">Timeline</th>
                  <th className="py-3 px-4 text-right">QR</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {filteredOrders.map((o) => (
                  <tr key={o.id}>
                    <td className="py-3 px-4 font-mono">
                      <div className="font-semibold text-slate-900">{o.order_number}</div>
                      <div className="text-slate-500">{o.request_number}</div>
                    </td>
                    <td className="py-3 px-4">
                      <div>C: {o.client_name}</div>
                      <div className="text-slate-500">W: {o.worker_name}</div>
                    </td>
                    <td className="py-3 px-4">
                      <div className="font-medium text-slate-900">{o.component_name}</div>
                      <div className="font-mono text-slate-500">{o.component_code}</div>
                    </td>
                    <td className="py-3 px-4 tabular-nums">
                      Req {o.requested_quantity} / Appr {o.approved_quantity} / Disp{" "}
                      {o.dispatched_quantity ?? "—"}
                    </td>
                    <td className="py-3 px-4 space-y-1">
                      <div className="flex flex-wrap gap-1">
                        <StatusBadge status={o.order_status} label={`Order: ${o.order_status}`} />
                        <StatusBadge
                          status={o.dispatch_status}
                          label={`Disp: ${o.dispatch_status}`}
                        />
                        <StatusBadge
                          status={o.confirmation_status}
                          label={`Recv: ${o.confirmation_status}`}
                        />
                      </div>
                    </td>
                    <td className="py-3 px-4 text-slate-500 space-y-0.5">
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
                    <td className="py-3 px-4 text-right">
                      {o.active_qr_token && (
                        <button
                          type="button"
                          onClick={() => setQrModalOrder(o)}
                          className="inline-flex items-center gap-1 px-2 py-1 rounded border border-slate-300 text-slate-700 hover:bg-slate-100"
                        >
                          <QrCode className="w-3.5 h-3.5" />
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* TAB 6: STOCK LEDGER, AUDIT LOGS & OFFLINE SYNC LOGS */}
      {activeTab === "audits" && (
        <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
          <div className="p-4 border-b border-slate-200 flex gap-2">
            {(
              [
                ["ledger", "Stock Movement Ledger"],
                ["audits", "Security & Admin Audit Logs"],
                ["sync", "Offline Sync Logs"],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                onClick={() => setAuditSubTab(key)}
                className={`px-3.5 py-1.5 rounded-lg text-xs font-medium border ${
                  auditSubTab === key
                    ? "bg-slate-900 text-white border-slate-900"
                    : "bg-white text-slate-700 border-slate-200"
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          <div className="overflow-x-auto">
            {auditSubTab === "ledger" && (
              <table className="w-full text-left border-collapse text-xs">
                <thead>
                  <tr className="bg-slate-50 border-b border-slate-200 font-semibold text-slate-600">
                    <th className="py-3 px-4">Timestamp</th>
                    <th className="py-3 px-4">Component</th>
                    <th className="py-3 px-4">Type</th>
                    <th className="py-3 px-4">Actor</th>
                    <th className="py-3 px-4 text-right">Delta (Avail / Res)</th>
                    <th className="py-3 px-4 text-right">Total After</th>
                    <th className="py-3 px-4">Reason</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200">
                  {ledgerTxs.map((tx) => (
                    <tr key={tx.id}>
                      <td className="py-2.5 px-4 text-slate-500">
                        {new Date(tx.created_at).toLocaleString()}
                      </td>
                      <td className="py-2.5 px-4 font-mono">{tx.component_code}</td>
                      <td className="py-2.5 px-4 font-mono">{tx.transaction_type}</td>
                      <td className="py-2.5 px-4">{tx.performed_by_name}</td>
                      <td className="py-2.5 px-4 text-right font-mono tabular-nums">
                        {tx.available_delta} / {tx.reserved_delta}
                      </td>
                      <td className="py-2.5 px-4 text-right font-semibold tabular-nums">
                        {tx.total_after}
                      </td>
                      <td className="py-2.5 px-4 text-slate-600">{tx.reason}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}

            {auditSubTab === "audits" && (
              <table className="w-full text-left border-collapse text-xs">
                <thead>
                  <tr className="bg-slate-50 border-b border-slate-200 font-semibold text-slate-600">
                    <th className="py-3 px-4">Timestamp</th>
                    <th className="py-3 px-4">Actor &amp; Role</th>
                    <th className="py-3 px-4">Action</th>
                    <th className="py-3 px-4">Entity</th>
                    <th className="py-3 px-4">Mandatory Reason / Details</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200">
                  {auditLogs.map((a) => (
                    <tr key={a.id}>
                      <td className="py-2.5 px-4 text-slate-500">
                        {new Date(a.created_at).toLocaleString()}
                      </td>
                      <td className="py-2.5 px-4">
                        <div className="font-medium text-slate-900">{a.actor_email ?? "System"}</div>
                        <div className="text-slate-500 capitalize">{a.actor_role ?? "—"}</div>
                      </td>
                      <td className="py-2.5 px-4 font-mono font-semibold">{a.action}</td>
                      <td className="py-2.5 px-4 font-mono">
                        {a.entity_type} #{a.entity_id ?? "—"}
                      </td>
                      <td className="py-2.5 px-4 text-slate-700">
                        <div>{a.reason ?? "—"}</div>
                        {a.details_json && (
                          <div className="font-mono text-[11px] text-slate-400 truncate max-w-md">
                            {a.details_json}
                          </div>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}

            {auditSubTab === "sync" && (
              <table className="w-full text-left border-collapse text-xs">
                <thead>
                  <tr className="bg-slate-50 border-b border-slate-200 font-semibold text-slate-600">
                    <th className="py-3 px-4">Synced At</th>
                    <th className="py-3 px-4">User / Device</th>
                    <th className="py-3 px-4">Event / Order</th>
                    <th className="py-3 px-4">Idempotency UUID</th>
                    <th className="py-3 px-4">Sync Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200">
                  {syncLogs.map((s) => (
                    <tr key={s.id}>
                      <td className="py-2.5 px-4 text-slate-500">
                        {new Date(s.synced_at).toLocaleString()}
                      </td>
                      <td className="py-2.5 px-4">
                        <div className="font-medium text-slate-900">{s.user_name}</div>
                        <div className="font-mono text-slate-500">{s.device_id ?? "—"}</div>
                      </td>
                      <td className="py-2.5 px-4 font-mono">
                        {s.event_type} (Order #{s.order_id ?? "—"})
                      </td>
                      <td className="py-2.5 px-4 font-mono text-slate-600">
                        {s.client_transaction_uuid}
                      </td>
                      <td className="py-2.5 px-4">
                        <StatusBadge status={s.sync_status} />
                        {s.error_message && (
                          <div className="text-rose-700 mt-0.5">{s.error_message}</div>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </div>
      )}

      {/* ADD COMPONENT MODAL */}
      {addCompOpen && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-white rounded-xl shadow-2xl max-w-lg w-full border border-slate-200 p-5 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="font-semibold text-slate-900">Add New Component</h3>
              <button type="button" onClick={() => setAddCompOpen(false)}>
                <X className="w-4 h-4 text-slate-500" />
              </button>
            </div>
            <form onSubmit={(e) => void handleCreateComponent(e)} className="grid grid-cols-2 gap-3 text-sm">
              <div>
                <label className="text-xs font-medium text-slate-700">Component ID / Code</label>
                <input
                  required
                  value={newComp.component_code}
                  onChange={(e) => setNewComp({ ...newComp, component_code: e.target.value })}
                  placeholder="IND-5409999"
                  className="w-full mt-1 rounded-lg border border-slate-300 px-3 py-1.5"
                />
              </div>
              <div>
                <label className="text-xs font-medium text-slate-700">Component Name</label>
                <input
                  required
                  value={newComp.name}
                  onChange={(e) => setNewComp({ ...newComp, name: e.target.value })}
                  className="w-full mt-1 rounded-lg border border-slate-300 px-3 py-1.5"
                />
              </div>
              <div>
                <label className="text-xs font-medium text-slate-700">Category</label>
                <input
                  required
                  value={newComp.category}
                  onChange={(e) => setNewComp({ ...newComp, category: e.target.value })}
                  className="w-full mt-1 rounded-lg border border-slate-300 px-3 py-1.5"
                />
              </div>
              <div>
                <label className="text-xs font-medium text-slate-700">Storage Location</label>
                <input
                  value={newComp.storage_location}
                  onChange={(e) => setNewComp({ ...newComp, storage_location: e.target.value })}
                  className="w-full mt-1 rounded-lg border border-slate-300 px-3 py-1.5"
                />
              </div>
              <div>
                <label className="text-xs font-medium text-slate-700">Initial Stock</label>
                <input
                  type="number"
                  min={0}
                  value={newComp.initial_stock}
                  onChange={(e) =>
                    setNewComp({ ...newComp, initial_stock: Math.max(0, Number(e.target.value)) })
                  }
                  className="w-full mt-1 rounded-lg border border-slate-300 px-3 py-1.5"
                />
              </div>
              <div>
                <label className="text-xs font-medium text-slate-700">Min Stock Threshold</label>
                <input
                  type="number"
                  min={0}
                  value={newComp.minimum_stock_threshold}
                  onChange={(e) =>
                    setNewComp({
                      ...newComp,
                      minimum_stock_threshold: Math.max(0, Number(e.target.value)),
                    })
                  }
                  className="w-full mt-1 rounded-lg border border-slate-300 px-3 py-1.5"
                />
              </div>
              <button
                type="submit"
                className="col-span-2 mt-2 py-2.5 rounded-lg font-semibold bg-brand-600 text-white hover:bg-brand-700"
              >
                Create Component
              </button>
            </form>
          </div>
        </div>
      )}

      {/* EDIT COMPONENT MODAL */}
      {editCompTarget && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-white rounded-xl shadow-2xl max-w-md w-full border border-slate-200 p-5 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="font-semibold text-slate-900">
                Edit {editCompTarget.component_code}
              </h3>
              <button type="button" onClick={() => setEditCompTarget(null)}>
                <X className="w-4 h-4 text-slate-500" />
              </button>
            </div>
            <form onSubmit={(e) => void handleEditComponent(e)} className="space-y-3 text-sm">
              <div>
                <label className="text-xs font-medium text-slate-700">Name</label>
                <input
                  required
                  value={editCompForm.name}
                  onChange={(e) => setEditCompForm({ ...editCompForm, name: e.target.value })}
                  className="w-full mt-1 rounded-lg border border-slate-300 px-3 py-1.5"
                />
              </div>
              <div>
                <label className="text-xs font-medium text-slate-700">Category</label>
                <input
                  required
                  value={editCompForm.category}
                  onChange={(e) => setEditCompForm({ ...editCompForm, category: e.target.value })}
                  className="w-full mt-1 rounded-lg border border-slate-300 px-3 py-1.5"
                />
              </div>
              <div>
                <label className="text-xs font-medium text-slate-700">Storage Location</label>
                <input
                  value={editCompForm.storage_location}
                  onChange={(e) =>
                    setEditCompForm({ ...editCompForm, storage_location: e.target.value })
                  }
                  className="w-full mt-1 rounded-lg border border-slate-300 px-3 py-1.5"
                />
              </div>
              <div>
                <label className="text-xs font-medium text-slate-700">Minimum Stock Threshold</label>
                <input
                  type="number"
                  min={0}
                  value={editCompForm.minimum_stock_threshold}
                  onChange={(e) =>
                    setEditCompForm({
                      ...editCompForm,
                      minimum_stock_threshold: Math.max(0, Number(e.target.value)),
                    })
                  }
                  className="w-full mt-1 rounded-lg border border-slate-300 px-3 py-1.5"
                />
              </div>
              <button
                type="submit"
                className="w-full py-2.5 rounded-lg font-semibold bg-brand-600 text-white hover:bg-brand-700"
              >
                Save Component Changes
              </button>
            </form>
          </div>
        </div>
      )}

      {/* MANUAL STOCK ADJUST MODAL */}
      {adjustTarget && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-white rounded-xl shadow-2xl max-w-md w-full border border-slate-200 p-5 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="font-semibold text-slate-900">
                Manual Stock Adjustment — {adjustTarget.component_code}
              </h3>
              <button type="button" onClick={() => setAdjustTarget(null)}>
                <X className="w-4 h-4 text-slate-500" />
              </button>
            </div>
            <form onSubmit={(e) => void handleManualAdjustSubmit(e)} className="space-y-3 text-sm">
              <div className="rounded-lg bg-slate-50 border border-slate-200 p-3 text-xs">
                Current Available Stock: <strong>{adjustTarget.available_stock}</strong>{" "}
                {adjustTarget.unit_of_measurement}
              </div>
              <div>
                <label className="text-xs font-medium text-slate-700">
                  Adjustment Delta (+ to add, - to deduct)
                </label>
                <input
                  type="number"
                  required
                  value={adjustDelta}
                  onChange={(e) => setAdjustDelta(Number(e.target.value))}
                  className="w-full mt-1 rounded-lg border border-slate-300 px-3 py-2"
                />
              </div>
              <div>
                <label className="text-xs font-medium text-slate-700">
                  Mandatory Reason (Recorded in Immutable Audit Log)
                </label>
                <textarea
                  required
                  minLength={4}
                  rows={2}
                  value={adjustReason}
                  onChange={(e) => setAdjustReason(e.target.value)}
                  placeholder="e.g. Physical cycle count reconciliation / Supplier GRN #442"
                  className="w-full mt-1 rounded-lg border border-slate-300 px-3 py-2"
                />
              </div>
              <button
                type="submit"
                disabled={adjustDelta === 0}
                className="w-full py-2.5 rounded-lg font-semibold bg-slate-900 text-white hover:bg-slate-800 disabled:opacity-40"
              >
                Commit Stock Adjustment
              </button>
            </form>
          </div>
        </div>
      )}

      {/* CREATE USER MODAL */}
      {createUserOpen && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-white rounded-xl shadow-2xl max-w-md w-full border border-slate-200 p-5 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="font-semibold text-slate-900">Create User Account</h3>
              <button type="button" onClick={() => setCreateUserOpen(false)}>
                <X className="w-4 h-4 text-slate-500" />
              </button>
            </div>
            <form onSubmit={(e) => void handleCreateUser(e)} className="space-y-3 text-sm">
              <div>
                <label className="text-xs font-medium text-slate-700">Full Name</label>
                <input
                  required
                  value={newUserForm.full_name}
                  onChange={(e) => setNewUserForm({ ...newUserForm, full_name: e.target.value })}
                  className="w-full mt-1 rounded-lg border border-slate-300 px-3 py-1.5"
                />
              </div>
              <div>
                <label className="text-xs font-medium text-slate-700">Email</label>
                <input
                  type="email"
                  required
                  value={newUserForm.email}
                  onChange={(e) => setNewUserForm({ ...newUserForm, email: e.target.value })}
                  className="w-full mt-1 rounded-lg border border-slate-300 px-3 py-1.5"
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-medium text-slate-700">Role</label>
                  <select
                    value={newUserForm.role}
                    onChange={(e) =>
                      setNewUserForm({ ...newUserForm, role: e.target.value as UserRole })
                    }
                    className="w-full mt-1 rounded-lg border border-slate-300 px-3 py-1.5 bg-white"
                  >
                    <option value="worker">Worker</option>
                    <option value="client">Client</option>
                    <option value="admin">Administrator</option>
                  </select>
                </div>
                <div>
                  <label className="text-xs font-medium text-slate-700">Password</label>
                  <input
                    type="password"
                    required
                    minLength={8}
                    value={newUserForm.password}
                    onChange={(e) => setNewUserForm({ ...newUserForm, password: e.target.value })}
                    className="w-full mt-1 rounded-lg border border-slate-300 px-3 py-1.5"
                  />
                </div>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-medium text-slate-700">Employee Code</label>
                  <input
                    value={newUserForm.employee_code}
                    onChange={(e) =>
                      setNewUserForm({ ...newUserForm, employee_code: e.target.value })
                    }
                    className="w-full mt-1 rounded-lg border border-slate-300 px-3 py-1.5"
                  />
                </div>
                <div>
                  <label className="text-xs font-medium text-slate-700">Department</label>
                  <input
                    value={newUserForm.department}
                    onChange={(e) => setNewUserForm({ ...newUserForm, department: e.target.value })}
                    className="w-full mt-1 rounded-lg border border-slate-300 px-3 py-1.5"
                  />
                </div>
              </div>
              <button
                type="submit"
                className="w-full py-2.5 rounded-lg font-semibold bg-brand-600 text-white hover:bg-brand-700"
              >
                Create Account
              </button>
            </form>
          </div>
        </div>
      )}

      <QrCodeDisplayModal order={qrModalOrder} onClose={() => setQrModalOrder(null)} />
    </Layout>
  );
};
