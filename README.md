# IndusQR Track — QR-Based Component Inventory & Delivery Tracking System

Enterprise Progressive Web App (PWA) for digitising industrial component requests, worker approvals, cryptographically signed QR code issuance, dispatch tracking, offline QR receipt confirmation, Excel inventory reconciliation, and full auditability backed by **PostgreSQL**.

---

## Key Capabilities

- **Three Strict RBAC Roles (`client`, `worker`, `admin`)**:
  - **Client**: Register/login, browse component catalogue & real-time stock, submit component requests (`PENDING`), track request/order/dispatch/delivery status in real time, scan QR codes (online or offline), confirm receipt (`COMPLETED`), view transaction history.
  - **Worker**: Review incoming requests with stock warnings, approve or reject requests (atomic reservation preventing over-allocation), generate unique ES256-signed QR codes per order (PNG/SVG download & printable slip), scan QR to dispatch (`DISPATCHED`), record delivery confirmations, view stock & low-stock alerts.
  - **Administrator**: KPI analytics dashboard & category distribution, add/edit/delete components, configure minimum stock thresholds, manual stock adjustments with mandatory audit reason, Excel import (Validated Preview -> Duplicate/Invalid flagging -> Confirm) and Excel export (inventory & transaction history), user account activation/deactivation, multi-filter order monitoring, stock ledger, immutable audit logs, and offline sync logs.
- **Offline-First PWA & Cryptographic QR Verification**:
  - QR tokens use **ECDSA P-256 (`ES256`) JWS signatures** bound to unique `token_uuid`, `nonce`, `order_id`, `component_code`, and `approved_quantity`.
  - Browser caches public ECDSA JWK, active orders, and component catalogue in **IndexedDB** (`idb`) and verifies scanned QR tokens locally via the **WebCrypto API** (`crypto.subtle.verify`) cross-checked against cached IndexedDB order records.
  - Offline dispatches and delivery confirmations queue in IndexedDB with unique `client_transaction_uuid` IDs, display a persistent pending-sync badge, and synchronize idempotently via `POST /api/sync/events` when connectivity returns.
- **13-Table PostgreSQL Schema + Alembic Migrations**:
  `roles`, `users`, `components`, `inventory`, `component_requests`, `orders`, `qr_tokens`, `dispatch_records`, `delivery_confirmations`, `inventory_transactions`, `offline_sync_logs`, `audit_logs`, `notifications`.

---

## Seeded Demo Credentials

| Role | Email | Password |
| :--- | :--- | :--- |
| Administrator | `admin@indus-inventory.com` | `Admin@1234` |
| Worker | `worker@indus-inventory.com` | `Worker@1234` |
| Client | `client@indus-inventory.com` | `Client@1234` |

*(Additional worker `worker2@indus-inventory.com` / `Worker@1234` and client `client2@indus-inventory.com` / `Client@1234` are also seeded along with 16 Indus Tool Room spare parts.)*

---

## Running Locally (Windows / No Docker Required)

### 1. Start Local PostgreSQL, Migrate & Seed

From `backend/`:

```powershell
# Start local PostgreSQL 16 on 127.0.0.1:5432 and create inventory_db / inventory_test_db
.\.venv\Scripts\python.exe scripts\local_pg.py start

# Apply Alembic migrations & seed roles, users, and spare parts
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe -m app.seed
```

### 2. Run Backend API (`http://127.0.0.1:8000`)

```powershell
cd backend
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000 --reload
```

### 3. Run Frontend PWA (`http://localhost:5173`)

```powershell
cd frontend
npm install
npm run dev
```

Or deploy all services via Docker Compose:

```bash
docker compose up --build
```

---

## Verification Commands

```powershell
# Backend static checks & PostgreSQL end-to-end integration tests
cd backend
.\.venv\Scripts\ruff.exe check app scripts tests
.\.venv\Scripts\mypy.exe app tests
.\.venv\Scripts\python.exe scripts\local_pg.py run -- .\.venv\Scripts\pytest.exe -v

# Frontend TypeScript, ESLint, WebCrypto offline tests, and production PWA build
cd frontend
npm run typecheck
npm run lint
npm run test
npm run build
```
