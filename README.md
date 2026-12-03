# IndusQR Track — QR-Based Component Inventory & Delivery Tracking System

Enterprise Progressive Web App (PWA) for digitising industrial component requests, worker approvals, cryptographically signed QR code issuance, dispatch tracking, offline QR receipt confirmation, Excel inventory reconciliation, and full auditability backed by **PostgreSQL**.

---

## Key Capabilities

- **Three Strict RBAC Roles (`client`, `worker`, `admin`)**:
  - **Client**: Register/login, browse component catalogue & real-time stock, submit component requests (`PENDING`), track request/order status in real time, scan the worker's QR code (online or offline) at handover, confirm receipt (`COMPLETED`), view transaction history.
  - **Worker**: Review incoming requests with stock warnings, approve or reject requests (atomic reservation preventing over-allocation), generate and display unique ES256-signed QR codes per order (PNG/SVG download & printable slip), view stock & low-stock alerts. Workers do not scan QR codes.
  - **Administrator**: KPI analytics dashboard & category distribution, add/edit/delete components, configure minimum stock thresholds, manual stock adjustments with mandatory audit reason, Excel import (Validated Preview -> Duplicate/Invalid flagging -> Confirm) and Excel export (inventory & transaction history), user account activation/deactivation, multi-filter order monitoring, stock ledger, immutable audit logs, and offline sync logs.
- **Offline-First PWA & Cryptographic QR Verification**:
  - QR tokens use **ECDSA P-256 (`ES256`) JWS signatures** bound to unique `token_uuid`, `nonce`, `order_id`, `component_code`, and `approved_quantity`.
  - Browser caches public ECDSA JWK, active orders, and component catalogue in **IndexedDB** (`idb`) and verifies scanned QR tokens locally via the **WebCrypto API** (`crypto.subtle.verify`) cross-checked against cached IndexedDB order records.
  - Offline client handover confirmations queue in IndexedDB with unique `client_transaction_uuid` IDs, display a pending-sync status, and synchronize idempotently via `POST /api/sync/events` when connectivity returns. Inventory is deducted exactly once when the server applies the confirmation.
- **13-Table PostgreSQL Schema + Alembic Migrations**:
  `roles`, `users`, `components`, `inventory`, `component_requests`, `orders`, `qr_tokens`, `dispatch_records`, `delivery_confirmations`, `inventory_transactions`, `offline_sync_logs`, `audit_logs`, `notifications`.

---

## Seeded Demo Credentials (Local Development Only)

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

For a local demo only, Docker Compose starts the database, API, and frontend and seeds demo accounts:

```bash
docker compose up --build
```

## Production Deployment with Docker Compose

Production uses a separate Compose file. It requires explicit database and JWT secrets, does not publish PostgreSQL or the API on host ports, creates no demo accounts or sample inventory, and persists the QR signing key separately from the database.

### 1. Prepare secrets and the initial administrator

Copy `.env.production.example` to `.env.production`. Set the database password and JWT secret to separate random values; for example, generate each with `openssl rand -hex 32`. Keep the file private and do not commit it. The example leaves secrets blank, and Compose refuses to start until they are set.

Set a unique initial administrator email, name, and password of 16 to 72 UTF-8 bytes. The bootstrap command creates this account only when no administrator exists. After the first successful startup, remove `BOOTSTRAP_ADMIN_PASSWORD` from `.env.production` and store the administrator credential in your password manager. The backend will not change or recreate that account on later restarts.

### 2. Start the production stack

```bash
docker compose --env-file .env.production -f docker-compose.prod.yml up --build -d
```

The frontend listens on `127.0.0.1:8080` by default. Put it behind a TLS reverse proxy, and forward HTTPS traffic to that loopback address. PWA camera and offline features require a secure HTTPS origin. Keep the database and backend on the private Compose network. Configure `CORS_ORIGINS` only if a separate browser origin must call the API directly; same-origin traffic through the frontend proxy does not need CORS.

### 3. Back up persistent deployment data

Back up both the PostgreSQL volume and the `qr_signing_keys` volume. The signing key must be restored with the database: replacing it makes already-issued QR tokens unverifiable. Store backups outside the host and test restores before relying on them. The production Compose startup applies Alembic migrations before launching the API; review and back up the database before application upgrades.

The production setup starts with an empty inventory catalogue. Sign in as the bootstrapped administrator to import the real inventory workbook or add components. The seeded demo credentials above are for local development only.

## Deploying on Render

The repository includes a Render Blueprint in `render.yaml`. It deploys the React app as a static site and the API as a Docker web service in Frankfurt. Render's static site is served through its global CDN. Frankfurt is the closest Render service region to Dubai; this is a geographic estimate, so measure latency from the client's network if it matters.

### 1. Create the PostgreSQL database

For a no-time-limit free database, create a Neon Free project in Frankfurt. Its current free allowance is 1 GB of storage and 100 compute-hours per month; the database suspends compute after five minutes idle and resumes on connection. Keep within the current quotas and make regular exports. [Neon pricing and limits](https://neon.com/pricing)

Copy Neon's connection string into Render as `DATABASE_URL` and retain Neon's `sslmode=require` query parameter. The backend adapts the standard Postgres URL scheme to its installed psycopg driver.

Do not use Render's Free PostgreSQL for long-lived inventory: Render currently expires free databases after 30 days. Render's free API service also sleeps after 15 minutes without traffic, and its filesystem is temporary. [Render free service limits](https://render.com/docs/free)

### 2. Create a stable QR signing key

Render's free web service has no persistent disk, so set `QR_SIGNING_PRIVATE_KEY_PEM` as a secret environment variable. Generate a P-256 private key locally, paste the PEM value into the Render Blueprint prompt, and keep an encrypted backup. Do not regenerate the key after orders have been issued; changing it makes existing QR codes unverifiable.

For example, from a secure folder outside the repository, with OpenSSL:

```bash
openssl genpkey -algorithm EC -pkeyopt ec_paramgen_curve:P-256 -out qr_ec_private.pem
```

### 3. Deploy the Blueprint

Push this repository to a Git provider connected to Render, choose **New > Blueprint**, and select the repository. The Blueprint asks for the Neon database URL and the initial admin details. Render generates `JWT_SECRET_KEY` automatically. After the first successful deploy, remove `BOOTSTRAP_ADMIN_PASSWORD` from the API service environment.

The Blueprint connects the static site's generated URL to the API's CORS allowlist and builds the frontend with the API service URL. The PWA uses HTTPS from Render. First requests can take about a minute while the free API service wakes; keep local IndexedDB/offline queues in mind when doing inventory work.

This free setup is suitable for a demo or pilot, not dependable operational inventory: the API can sleep, Neon can hit free quotas, and the free plans do not provide production guarantees. Export the database regularly and verify the backup can be restored.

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
