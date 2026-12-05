import type {
  AuditLogOut,
  ComponentOut,
  ComponentRequestOut,
  DashboardAnalyticsOut,
  ExcelImportConfirmResponse,
  ExcelImportMode,
  ExcelImportPreviewResponse,
  ExcelImportRowPreview,
  InventoryTransactionOut,
  NotificationOut,
  OfflineSyncBatchResponse,
  OfflineSyncEventInput,
  OfflineSyncLogOut,
  OrderOut,
  PublicKeyResponse,
  QRVerifyResponse,
  TokenResponse,
  UserOut,
  UserRole,
} from "../types";

const TOKEN_STORAGE_KEY = "indus_qr_auth_token";
const USER_STORAGE_KEY = "indus_qr_auth_user";
export const AUTH_SESSION_EXPIRED_EVENT = "indusqr:auth-session-expired";
export const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/$/, "");

export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_STORAGE_KEY);
}

export function getStoredUser(): UserOut | null {
  const raw = localStorage.getItem(USER_STORAGE_KEY);
  if (!raw) {
    return null;
  }
  try {
    return JSON.parse(raw) as UserOut;
  } catch {
    return null;
  }
}

export function saveAuthSession(token: string, user: UserOut): void {
  localStorage.setItem(TOKEN_STORAGE_KEY, token);
  localStorage.setItem(USER_STORAGE_KEY, JSON.stringify(user));
}

export function clearAuthSession(): void {
  localStorage.removeItem(TOKEN_STORAGE_KEY);
  localStorage.removeItem(USER_STORAGE_KEY);
}

async function apiRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  const token = getStoredToken();
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (!(init.body instanceof FormData) && !headers.has("Content-Type") && init.body) {
    headers.set("Content-Type", "application/json");
  }

  const response = await fetch(`${API_BASE_URL}/api${path}`, {
    ...init,
    headers,
  });

  if (!response.ok) {
    let detail = `Request failed with status ${response.status}`;
    try {
      const errBody = (await response.json()) as { detail?: unknown };
      if (typeof errBody.detail === "string") {
        detail = errBody.detail;
      } else if (Array.isArray(errBody.detail)) {
        detail = errBody.detail
          .map((item: { msg?: string }) => item.msg ?? JSON.stringify(item))
          .join("; ");
      }
    } catch {
      // Ignore parse failures on non-JSON error responses
    }
    if (
      response.status === 401 &&
      path !== "/auth/login" &&
      path !== "/auth/register" &&
      getStoredToken()
    ) {
      window.dispatchEvent(new Event(AUTH_SESSION_EXPIRED_EVENT));
    }
    throw new ApiError(response.status, detail);
  }

  return (await response.json()) as T;
}

export async function downloadAuthenticatedBlob(path: string): Promise<Blob> {
  const headers = new Headers();
  const token = getStoredToken();
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  const resp = await fetch(`/api${path}`, { headers });
  if (!resp.ok) {
    throw new ApiError(resp.status, `Download failed (${resp.status})`);
  }
  return resp.blob();
}

export const authApi = {
  login: (email: string, password: string) =>
    apiRequest<TokenResponse>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  register: (payload: {
    full_name: string;
    email: string;
    password: string;
    employee_code?: string;
    department?: string;
  }) =>
    apiRequest<TokenResponse>("/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  me: () => apiRequest<UserOut>("/auth/me"),
  publicKey: () => apiRequest<PublicKeyResponse>("/auth/public-key"),
  listUsers: (params?: { role?: string; search?: string }) => {
    const qs = new URLSearchParams();
    if (params?.role) qs.set("role", params.role);
    if (params?.search) qs.set("search", params.search);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return apiRequest<UserOut[]>(`/users${suffix}`);
  },
  createUser: (payload: {
    full_name: string;
    email: string;
    password: string;
    role: UserRole;
    employee_code?: string;
    department?: string;
  }) =>
    apiRequest<UserOut>("/users", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateUserStatus: (userId: number, payload: { is_active: boolean; reason: string }) =>
    apiRequest<UserOut>(`/users/${userId}/status`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
};

export const componentsApi = {
  list: (params?: {
    search?: string;
    category?: string;
    low_stock_only?: boolean;
    include_inactive?: boolean;
  }) => {
    const qs = new URLSearchParams();
    if (params?.search) qs.set("search", params.search);
    if (params?.category) qs.set("category", params.category);
    if (params?.low_stock_only) qs.set("low_stock_only", "true");
    if (params?.include_inactive) qs.set("include_inactive", "true");
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return apiRequest<ComponentOut[]>(`/components${suffix}`);
  },
  categories: () => apiRequest<string[]>("/components/categories"),
  create: (payload: {
    component_code: string;
    part_number?: string | null;
    sap_part_code?: string | null;
    new_part_code?: string | null;
    name: string;
    category: string;
    machine_line?: string | null;
    description?: string | null;
    unit_of_measurement: string;
    storage_location?: string | null;
    supplier_details?: string | null;
    minimum_stock_threshold: number;
    initial_stock: number;
    reason?: string;
  }) =>
    apiRequest<ComponentOut>("/components", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  update: (componentId: number, payload: Partial<ComponentOut>) =>
    apiRequest<ComponentOut>(`/components/${componentId}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  remove: (componentId: number) =>
    apiRequest<{ detail: string; deleted: boolean }>(`/components/${componentId}`, {
      method: "DELETE",
    }),
  adjustStock: (componentId: number, payload: { delta: number; reason: string }) =>
    apiRequest<ComponentOut>(`/components/${componentId}/adjust-stock`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  transactions: (params?: { component_id?: number; transaction_type?: string; limit?: number }) => {
    const qs = new URLSearchParams();
    if (params?.component_id) qs.set("component_id", String(params.component_id));
    if (params?.transaction_type) qs.set("transaction_type", params.transaction_type);
    if (params?.limit) qs.set("limit", String(params.limit));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return apiRequest<InventoryTransactionOut[]>(`/inventory/transactions${suffix}`);
  },
};

export const requestsApi = {
  create: (payload: {
    component_id: number;
    requested_quantity: number;
    request_type?: "ISSUE" | "RETURN";
    return_of_order_id?: number;
    purpose: string;
    project_name?: string;
    remarks?: string;
  }) =>
    apiRequest<ComponentRequestOut>("/requests", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  list: (params?: { status?: string; search?: string; component_id?: number; client_id?: number }) => {
    const qs = new URLSearchParams();
    if (params?.status) qs.set("status", params.status);
    if (params?.search) qs.set("search", params.search);
    if (params?.component_id) qs.set("component_id", String(params.component_id));
    if (params?.client_id) qs.set("client_id", String(params.client_id));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return apiRequest<ComponentRequestOut[]>(`/requests${suffix}`);
  },
  approve: (requestId: number, payload: { approved_quantity?: number; notes?: string } = {}) =>
    apiRequest<OrderOut>(`/requests/${requestId}/approve`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  reject: (requestId: number, payload: { rejection_reason: string }) =>
    apiRequest<ComponentRequestOut>(`/requests/${requestId}/reject`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
};

export const ordersApi = {
  list: (params?: {
    order_status?: string;
    component_id?: number;
    worker_id?: number;
    client_id?: number;
    date_from?: string;
    date_to?: string;
    search?: string;
  }) => {
    const qs = new URLSearchParams();
    if (params?.order_status) qs.set("order_status", params.order_status);
    if (params?.component_id) qs.set("component_id", String(params.component_id));
    if (params?.worker_id) qs.set("worker_id", String(params.worker_id));
    if (params?.client_id) qs.set("client_id", String(params.client_id));
    if (params?.date_from) qs.set("date_from", params.date_from);
    if (params?.date_to) qs.set("date_to", params.date_to);
    if (params?.search) qs.set("search", params.search);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return apiRequest<OrderOut[]>(`/orders${suffix}`);
  },
  verifyQr: (qr_token: string) =>
    apiRequest<QRVerifyResponse>("/qr/verify", {
      method: "POST",
      body: JSON.stringify({ qr_token }),
    }),
  dispatch: (
    orderId: number,
    payload: {
      dispatched_quantity?: number;
      qr_token: string;
      notes?: string;
      device_id?: string;
      device_transaction_id?: string;
      client_timestamp?: string;
    }
  ) =>
    apiRequest<OrderOut>(`/orders/${orderId}/dispatch`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  confirmDelivery: (
    orderId: number,
    payload: {
      qr_token: string;
      confirmed_quantity?: number;
      notes?: string;
      device_id?: string;
      device_transaction_id: string;
      client_timestamp?: string;
    }
  ) =>
    apiRequest<OrderOut>(`/orders/${orderId}/confirm-delivery`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  cancel: (orderId: number, reason: string) =>
    apiRequest<OrderOut>(`/orders/${orderId}/cancel`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),
  syncEvents: (events: OfflineSyncEventInput[]) =>
    apiRequest<OfflineSyncBatchResponse>("/sync/events", {
      method: "POST",
      body: JSON.stringify({ events }),
    }),
  syncLogs: () => apiRequest<OfflineSyncLogOut[]>("/sync/logs"),
};

export const excelApi = {
  previewImport: (file: File, importMode: ExcelImportMode) => {
    const form = new FormData();
    form.append("file", file);
    form.append("import_mode", importMode);
    return apiRequest<ExcelImportPreviewResponse>("/excel/import/preview", {
      method: "POST",
      body: form,
    });
  },
  confirmImport: (payload: {
    filename: string;
    import_mode: ExcelImportMode;
    reason: string;
    notify_clients?: boolean;
    rows: ExcelImportRowPreview[];
  }) =>
    apiRequest<ExcelImportConfirmResponse>("/excel/import/confirm", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
};

export const reportsApi = {
  dashboardAnalytics: () => apiRequest<DashboardAnalyticsOut>("/analytics/dashboard"),
  auditLogs: (params?: { action?: string; search?: string }) => {
    const qs = new URLSearchParams();
    if (params?.action) qs.set("action", params.action);
    if (params?.search) qs.set("search", params.search);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return apiRequest<AuditLogOut[]>(`/audit-logs${suffix}`);
  },
  notifications: (unreadOnly = false) =>
    apiRequest<NotificationOut[]>(`/notifications${unreadOnly ? "?unread_only=true" : ""}`),
  markRead: (id: number) =>
    apiRequest<NotificationOut>(`/notifications/${id}/read`, { method: "POST" }),
  markAllRead: () =>
    apiRequest<{ marked_read: number }>("/notifications/read-all", { method: "POST" }),
};
