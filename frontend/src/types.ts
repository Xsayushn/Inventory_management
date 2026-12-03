export type UserRole = "client" | "worker" | "admin";

export interface UserOut {
  id: number;
  full_name: string;
  email: string;
  role: UserRole;
  employee_code: string | null;
  department: string | null;
  is_active: boolean;
  last_login_at: string | null;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  user: UserOut;
}

export interface PublicKeyResponse {
  algorithm: string;
  kid: string;
  jwk: JsonWebKey;
}

export interface ComponentOut {
  id: number;
  component_code: string;
  part_number: string | null;
  sap_part_code: string | null;
  new_part_code: string | null;
  name: string;
  category: string;
  machine_line: string | null;
  description: string | null;
  unit_of_measurement: string;
  storage_location: string | null;
  supplier_details: string | null;
  minimum_stock_threshold: number;
  is_active: boolean;
  total_stock: number;
  available_stock: number;
  reserved_stock: number;
  is_low_stock: boolean;
  last_updated_at: string;
  created_at: string;
  updated_at: string;
}

export interface InventoryTransactionOut {
  id: number;
  component_id: number;
  component_code: string;
  component_name: string;
  order_id: number | null;
  order_number: string | null;
  performed_by: number;
  performed_by_name: string;
  transaction_type: string;
  quantity_delta: number;
  available_delta: number;
  reserved_delta: number;
  total_before: number;
  total_after: number;
  available_before: number;
  available_after: number;
  reserved_before: number;
  reserved_after: number;
  reason: string;
  reference_id: string | null;
  created_at: string;
}

export interface QRTokenOut {
  id: number;
  token_uuid: string;
  order_id: number;
  signed_token: string;
  issued_at: string;
  expires_at: string;
  is_active: boolean;
  is_revoked: boolean;
  dispatch_scanned_at: string | null;
  delivery_scanned_at: string | null;
}

export interface DispatchRecordOut {
  id: number;
  order_id: number;
  worker_id: number;
  worker_name: string;
  dispatched_quantity: number;
  dispatch_status: string;
  notes: string | null;
  device_id: string | null;
  device_transaction_id: string | null;
  synced_from_offline: boolean;
  dispatched_at: string;
  recorded_at: string;
}

export interface DeliveryConfirmationOut {
  id: number;
  order_id: number;
  client_id: number;
  client_name: string;
  confirmed_by_user_id: number;
  confirmed_by_name: string;
  confirmed_quantity: number;
  confirmation_status: string;
  notes: string | null;
  device_id: string | null;
  device_transaction_id: string;
  synced_from_offline: boolean;
  confirmed_at: string;
  recorded_at: string;
}

export interface OrderOut {
  id: number;
  order_number: string;
  request_id: number;
  request_number: string;
  request_type: "ISSUE" | "RETURN";
  return_of_order_id: number | null;
  return_of_order_number: string | null;
  client_id: number;
  client_name: string;
  worker_id: number;
  worker_name: string;
  component_id: number;
  component_code: string;
  component_name: string;
  unit_of_measurement: string;
  storage_location: string | null;
  requested_quantity: number;
  approved_quantity: number;
  dispatched_quantity: number | null;
  order_status: "APPROVED" | "DISPATCHED" | "COMPLETED" | "CANCELLED";
  dispatch_status: string;
  confirmation_status: string;
  purpose: string;
  project_name: string | null;
  created_at: string;
  approved_at: string;
  dispatched_at: string | null;
  completed_at: string | null;
  cancelled_at: string | null;
  active_qr_token: QRTokenOut | null;
  dispatch_record: DispatchRecordOut | null;
  delivery_confirmation: DeliveryConfirmationOut | null;
}

export interface ComponentRequestOut {
  id: number;
  request_number: string;
  client_id: number;
  client_name: string;
  client_department: string | null;
  component_id: number;
  request_type: "ISSUE" | "RETURN";
  return_of_order_id: number | null;
  return_of_order_number: string | null;
  component_code: string;
  component_name: string;
  unit_of_measurement: string;
  available_stock: number;
  requested_quantity: number;
  approved_quantity: number | null;
  purpose: string;
  project_name: string | null;
  remarks: string | null;
  status: "PENDING" | "APPROVED" | "REJECTED" | "CANCELLED";
  reviewed_by: number | null;
  reviewer_name: string | null;
  reviewed_at: string | null;
  rejection_reason: string | null;
  created_at: string;
  order_id: number | null;
  order_number: string | null;
  order_status: string | null;
  dispatch_status: string | null;
  confirmation_status: string | null;
}

export interface QRVerifyResponse {
  valid: boolean;
  reason: string | null;
  order: OrderOut | null;
  can_dispatch: boolean;
  can_confirm_delivery: boolean;
}

export type OfflineEventType = "DISPATCH" | "DELIVERY_CONFIRM";

export interface OfflineSyncEventInput {
  client_transaction_uuid: string;
  event_type: OfflineEventType;
  qr_token: string;
  quantity?: number;
  notes?: string;
  device_id?: string;
  client_timestamp: string;
}

export interface OfflinePendingEvent {
  client_transaction_uuid: string;
  event_type: OfflineEventType;
  order_id: number;
  order_number: string;
  component_name: string;
  qr_token: string;
  quantity: number;
  notes?: string;
  device_id: string;
  client_timestamp: string;
  user_id: number;
}

export interface OfflineSyncEventResult {
  client_transaction_uuid: string;
  sync_status: "APPLIED" | "DUPLICATE_IGNORED" | "CONFLICT" | "REJECTED";
  order_id: number | null;
  order_number: string | null;
  order_status: string | null;
  message: string;
}

export interface OfflineSyncBatchResponse {
  results: OfflineSyncEventResult[];
  applied_count: number;
  duplicate_count: number;
  conflict_count: number;
  rejected_count: number;
}

export interface OfflineSyncLogOut {
  id: number;
  client_transaction_uuid: string;
  user_id: number;
  user_name: string;
  device_id: string | null;
  event_type: string;
  order_id: number | null;
  qr_token_uuid: string | null;
  sync_status: string;
  error_message: string | null;
  client_timestamp: string;
  synced_at: string;
}

export type ExcelImportMode = "insert_new_only" | "update_stock_only" | "upsert_merge";

export interface ExcelImportRowPreview {
  row_number: number;
  sheet_name: string;
  component_code: string;
  name: string;
  category: string;
  machine_line: string | null;
  part_number: string | null;
  sap_part_code: string | null;
  new_part_code: string | null;
  unit_of_measurement: string;
  storage_location: string | null;
  supplier_details: string | null;
  description: string | null;
  incoming_stock: number | null;
  minimum_stock_threshold: number | null;
  existing_stock: number | null;
  action: "INSERT" | "UPDATE" | "SKIP_EXISTS" | "SKIP_NOT_FOUND" | "DUPLICATE" | "INVALID";
  errors: string[];
}

export interface ExcelImportPreviewResponse {
  filename: string;
  import_mode: ExcelImportMode;
  detected_format: string;
  total_rows_scanned: number;
  valid_insert_count: number;
  valid_update_count: number;
  duplicate_count: number;
  invalid_count: number;
  skipped_count: number;
  rows: ExcelImportRowPreview[];
}

export interface ExcelImportConfirmResponse {
  inserted_count: number;
  updated_count: number;
  skipped_count: number;
  errors: string[];
}

export interface LowStockItemOut {
  component_id: number;
  component_code: string;
  name: string;
  category: string;
  available_stock: number;
  reserved_stock: number;
  minimum_stock_threshold: number;
  storage_location: string | null;
}

export interface CategoryBreakdownOut {
  category: string;
  component_count: number;
  total_units: number;
  available_units: number;
}

export interface DashboardAnalyticsOut {
  total_components: number;
  total_stock_units: number;
  available_stock_units: number;
  reserved_stock_units: number;
  low_stock_count: number;
  pending_requests_count: number;
  approved_orders_count: number;
  dispatched_orders_count: number;
  completed_deliveries_count: number;
  rejected_requests_count: number;
  cancelled_orders_count: number;
  low_stock_items: LowStockItemOut[];
  category_breakdown: CategoryBreakdownOut[];
}

export interface AuditLogOut {
  id: number;
  actor_user_id: number | null;
  actor_email: string | null;
  actor_role: string | null;
  action: string;
  entity_type: string;
  entity_id: string | null;
  reason: string | null;
  details_json: string | null;
  ip_address: string | null;
  created_at: string;
}

export interface NotificationOut {
  id: number;
  user_id: number | null;
  target_role: string | null;
  notification_type: string;
  title: string;
  message: string;
  related_entity_type: string | null;
  related_entity_id: number | null;
  is_read: boolean;
  created_at: string;
  read_at: string | null;
}
