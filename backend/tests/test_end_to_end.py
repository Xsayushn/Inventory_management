"""Comprehensive end-to-end integration tests backed by live PostgreSQL."""

from __future__ import annotations

import io
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import openpyxl
import pandas as pd
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.security import verify_signed_qr_token
from app.models import AuditLog, Component, Inventory, OfflineSyncLog
from tests.conftest import login_headers


def test_rbac_user_status_and_manual_stock_audit(client: TestClient, db_session: Session) -> None:
    """Verify strict RBAC enforcement, account deactivation block, and mandatory audit reasons."""
    client_h = login_headers(client, "client@indus-inventory.com", "Client@1234")
    worker_h = login_headers(client, "worker@indus-inventory.com", "Worker@1234")
    admin_h = login_headers(client, "admin@indus-inventory.com", "Admin@1234")

    # Fetch public ECDSA verification JWK
    pk_resp = client.get("/api/auth/public-key")
    assert pk_resp.status_code == 200
    assert pk_resp.json()["jwk"]["crv"] == "P-256"

    # Client and worker blocked from admin endpoints
    assert (
        client.post(
            "/api/components",
            json={"component_code": "X-1", "name": "Unauth", "initial_stock": 5},
            headers=client_h,
        ).status_code
        == 403
    )
    assert client.get("/api/users", headers=worker_h).status_code == 403
    assert client.get("/api/audit-logs", headers=worker_h).status_code == 403

    # Manual stock increase/decrease works for admin and prevents negative stock
    comp = db_session.scalar(select(Component).where(Component.component_code == "IND-5400561"))
    assert comp is not None
    adj_up = client.post(
        f"/api/components/{comp.id}/adjust-stock",
        json={"delta": 6, "reason": "Quarterly physical cycle count recount surplus"},
        headers=admin_h,
    )
    assert adj_up.status_code == 200
    assert adj_up.json()["available_stock"] == 20

    # Negative stock prevention
    adj_neg = client.post(
        f"/api/components/{comp.id}/adjust-stock",
        json={"delta": -999, "reason": "Erroneous deduction should fail"},
        headers=admin_h,
    )
    assert adj_neg.status_code == 409

    # Audit log recorded manual adjustment with identity and reason
    audit_resp = client.get("/api/audit-logs?action=MANUAL_STOCK_ADJUST", headers=admin_h)
    assert audit_resp.status_code == 200
    assert any(
        "Quarterly physical cycle count recount surplus" in (row["reason"] or "")
        for row in audit_resp.json()
    )

    # Admin deactivates client2; client2 immediately gets 403 on authenticated routes
    client2_h = login_headers(client, "client2@indus-inventory.com", "Client@1234")
    users = client.get("/api/users?role=client", headers=admin_h).json()
    c2 = next(u for u in users if u["email"] == "client2@indus-inventory.com")
    deact = client.patch(
        f"/api/users/{c2['id']}/status",
        json={"is_active": False, "reason": "Shift completed"},
        headers=admin_h,
    )
    assert deact.status_code == 200
    assert deact.json()["is_active"] is False
    assert client.get("/api/auth/me", headers=client2_h).status_code == 403


def test_multi_request_insufficient_stock_and_full_qr_lifecycle(
    client: TestClient, db_session: Session
) -> None:
    """Test multi-request reservation, insufficient stock block, unique QRs, tamper & duplicates."""
    client1_h = login_headers(client, "client@indus-inventory.com", "Client@1234")
    client2_h = login_headers(client, "client2@indus-inventory.com", "Client@1234")
    worker_h = login_headers(client, "worker@indus-inventory.com", "Worker@1234")

    # IND-3610101090241 starts with total_stock = 8, available_stock = 8
    comp = db_session.scalar(
        select(Component).where(Component.component_code == "IND-3610101090241")
    )
    assert comp is not None

    # Client 1 requests 5 units; Client 2 requests 5 units (sum=10 > 8)
    r1 = client.post(
        "/api/requests",
        json={
            "component_id": comp.id,
            "requested_quantity": 5,
            "purpose": "Finpress mc101 punch replacement",
            "project_name": "Line-1 Overhaul",
        },
        headers=client1_h,
    )
    assert r1.status_code == 201
    req1_id = r1.json()["id"]

    r2 = client.post(
        "/api/requests",
        json={
            "component_id": comp.id,
            "requested_quantity": 5,
            "purpose": "Spare punch kit standby",
        },
        headers=client2_h,
    )
    assert r2.status_code == 201
    req2_id = r2.json()["id"]

    # Client isolation: client1 only sees their own request
    c1_reqs = client.get("/api/requests", headers=client1_h).json()
    assert all(req["client_id"] == r1.json()["client_id"] for req in c1_reqs)

    # Client cannot approve a request
    unauth_approve = client.post(
        f"/api/requests/{req1_id}/approve", json={}, headers=client1_h
    )
    assert unauth_approve.status_code == 403

    # Approve req1 (qty=5): succeeds, available becomes 3, reserved becomes 5
    a1 = client.post(f"/api/requests/{req1_id}/approve", json={}, headers=worker_h)
    assert a1.status_code == 200
    ord1 = a1.json()
    assert ord1["order_status"] == "APPROVED"
    assert ord1["dispatch_status"] == "PENDING"
    assert ord1["confirmation_status"] == "PENDING"
    qr1_token = ord1["active_qr_token"]["signed_token"]

    # Verify inventory balance after reservation
    comp_after_r1 = client.get(f"/api/components/{comp.id}", headers=worker_h).json()
    assert comp_after_r1["available_stock"] == 3
    assert comp_after_r1["reserved_stock"] == 5
    assert comp_after_r1["total_stock"] == 8

    # Full approval of req2 (qty=5) MUST fail because only 3 available
    a2_fail = client.post(f"/api/requests/{req2_id}/approve", json={}, headers=worker_h)
    assert a2_fail.status_code == 409
    assert "Insufficient available stock" in a2_fail.json()["detail"]

    # Partial approval of req2 (qty=3) succeeds and produces a DIFFERENT QR token
    a2_ok = client.post(
        f"/api/requests/{req2_id}/approve",
        json={"approved_quantity": 3, "notes": "Partial issue"},
        headers=worker_h,
    )
    assert a2_ok.status_code == 200
    ord2 = a2_ok.json()
    qr2_token = ord2["active_qr_token"]["signed_token"]
    assert qr1_token != qr2_token
    assert verify_signed_qr_token(qr1_token)["tid"] != verify_signed_qr_token(qr2_token)["tid"]

    # PNG and SVG QR endpoints work cleanly
    png_resp = client.get(f"/api/orders/{ord1['id']}/qr", headers=worker_h)
    assert png_resp.headers["content-type"] == "image/png"
    svg_resp = client.get(f"/api/orders/{ord1['id']}/qr?format=svg", headers=worker_h)
    assert "image/svg+xml" in svg_resp.headers["content-type"]

    # Tampered QR fails cryptographic verification
    parts = qr1_token.split(".")
    tampered_char = "A" if parts[2][0] != "A" else "B"
    tampered_qr = f"{parts[0]}.{parts[1]}.{tampered_char}{parts[2][1:]}"
    verify_tampered = client.post(
        "/api/qr/verify", json={"qr_token": tampered_qr}, headers=client1_h
    )
    assert verify_tampered.status_code == 200
    assert verify_tampered.json()["valid"] is False

    # Cannot confirm delivery BEFORE dispatch
    premature_confirm = client.post(
        f"/api/orders/{ord1['id']}/confirm-delivery",
        json={"qr_token": qr1_token, "device_transaction_id": str(uuid.uuid4())},
        headers=client1_h,
    )
    assert premature_confirm.status_code == 409

    # Wrong client (client2) cannot confirm client1's QR
    verify_other = client.post("/api/qr/verify", json={"qr_token": qr1_token}, headers=client2_h)
    assert verify_other.json()["valid"] is False

    # Worker dispatches ord1 (qty=5)
    disp = client.post(
        f"/api/orders/{ord1['id']}/dispatch",
        json={"qr_token": qr1_token, "notes": "Handed over at bay window"},
        headers=worker_h,
    )
    assert disp.status_code == 200
    assert disp.json()["order_status"] == "DISPATCHED"
    assert disp.json()["dispatch_status"] == "DISPATCHED"
    assert disp.json()["confirmation_status"] == "PENDING"

    # Duplicate dispatch blocked
    disp_dup = client.post(
        f"/api/orders/{ord1['id']}/dispatch",
        json={"qr_token": qr1_token},
        headers=worker_h,
    )
    assert disp_dup.status_code == 409

    # Total stock reduced from 8 -> 3 (with 3 still reserved for ord2)
    comp_after_disp = client.get(f"/api/components/{comp.id}", headers=worker_h).json()
    assert comp_after_disp["total_stock"] == 3
    assert comp_after_disp["reserved_stock"] == 3
    assert comp_after_disp["available_stock"] == 0

    # Client 2 unauthorized confirmation check even after dispatch
    assert (
        client.post(
            f"/api/orders/{ord1['id']}/confirm-delivery",
            json={"qr_token": qr1_token, "device_transaction_id": str(uuid.uuid4())},
            headers=client2_h,
        ).status_code
        == 403
    )

    # Client 1 confirms receipt -> COMPLETED
    conf = client.post(
        f"/api/orders/{ord1['id']}/confirm-delivery",
        json={
            "qr_token": qr1_token,
            "device_transaction_id": str(uuid.uuid4()),
            "notes": "Received intact",
        },
        headers=client1_h,
    )
    assert conf.status_code == 200
    assert conf.json()["order_status"] == "COMPLETED"
    assert conf.json()["confirmation_status"] == "CONFIRMED"

    # Duplicate confirmation attempt (second scan with different transaction UUID) MUST fail
    dup_conf = client.post(
        f"/api/orders/{ord1['id']}/confirm-delivery",
        json={"qr_token": qr1_token, "device_transaction_id": str(uuid.uuid4())},
        headers=client1_h,
    )
    assert dup_conf.status_code == 409

    # Cancellation of approved order ord2 restores reserved_stock=3 back to available_stock=3
    cancel = client.post(
        f"/api/orders/{ord2['id']}/cancel",
        json={"reason": "Client shift postponed"},
        headers=worker_h,
    )
    assert cancel.status_code == 200
    assert cancel.json()["order_status"] == "CANCELLED"
    comp_final = client.get(f"/api/components/{comp.id}", headers=worker_h).json()
    assert comp_final["available_stock"] == 3
    assert comp_final["reserved_stock"] == 0
    assert comp_final["total_stock"] == 3


def test_offline_sync_dispatch_delivery_and_duplicate_idempotency(
    client: TestClient, db_session: Session
) -> None:
    """Test offline queued dispatch & delivery sync plus idempotent duplicate replay."""
    client_h = login_headers(client, "client@indus-inventory.com", "Client@1234")
    worker_h = login_headers(client, "worker@indus-inventory.com", "Worker@1234")

    comp = db_session.scalar(select(Component).where(Component.component_code == "IND-5400561"))
    assert comp is not None

    req_id = client.post(
        "/api/requests",
        json={
            "component_id": comp.id,
            "requested_quantity": 4,
            "purpose": "Offline sync verification",
        },
        headers=client_h,
    ).json()["id"]
    order = client.post(f"/api/requests/{req_id}/approve", json={}, headers=worker_h).json()
    qr_token = order["active_qr_token"]["signed_token"]

    dispatch_uuid = str(uuid.uuid4())
    confirm_uuid = str(uuid.uuid4())
    now_iso = datetime.now(timezone.utc).isoformat()

    # Worker syncs offline DISPATCH event
    sync1 = client.post(
        "/api/sync/events",
        json={
            "events": [
                {
                    "client_transaction_uuid": dispatch_uuid,
                    "event_type": "DISPATCH",
                    "qr_token": qr_token,
                    "quantity": 4,
                    "device_id": "tablet-toolroom-01",
                    "client_timestamp": now_iso,
                }
            ]
        },
        headers=worker_h,
    )
    assert sync1.status_code == 200
    assert sync1.json()["applied_count"] == 1
    assert sync1.json()["results"][0]["order_status"] == "DISPATCHED"

    # Re-sending the SAME dispatch UUID -> DUPLICATE_IGNORED (stock must stay 10, not 6!)
    sync1_retry = client.post(
        "/api/sync/events",
        json={
            "events": [
                {
                    "client_transaction_uuid": dispatch_uuid,
                    "event_type": "DISPATCH",
                    "qr_token": qr_token,
                    "quantity": 4,
                    "device_id": "tablet-toolroom-01",
                    "client_timestamp": now_iso,
                }
            ]
        },
        headers=worker_h,
    )
    assert sync1_retry.status_code == 200
    assert sync1_retry.json()["duplicate_count"] == 1
    comp_check = client.get(f"/api/components/{comp.id}", headers=worker_h).json()
    assert comp_check["total_stock"] == 10

    # Client syncs offline DELIVERY_CONFIRM event + an invalid tampered event in same batch
    sync2 = client.post(
        "/api/sync/events",
        json={
            "events": [
                {
                    "client_transaction_uuid": confirm_uuid,
                    "event_type": "DELIVERY_CONFIRM",
                    "qr_token": qr_token,
                    "quantity": 4,
                    "device_id": "phone-floor-09",
                    "client_timestamp": now_iso,
                },
                {
                    "client_transaction_uuid": str(uuid.uuid4()),
                    "event_type": "DELIVERY_CONFIRM",
                    "qr_token": "tampered.invalid.qrstring",
                    "device_id": "phone-floor-09",
                    "client_timestamp": now_iso,
                },
            ]
        },
        headers=client_h,
    )
    assert sync2.status_code == 200
    assert sync2.json()["applied_count"] == 1
    assert sync2.json()["rejected_count"] == 1

    # Conflicting offline confirmation with NEW UUID on already completed order -> CONFLICT
    conflict_sync = client.post(
        "/api/sync/events",
        json={
            "events": [
                {
                    "client_transaction_uuid": str(uuid.uuid4()),
                    "event_type": "DELIVERY_CONFIRM",
                    "qr_token": qr_token,
                    "device_id": "phone-floor-10",
                    "client_timestamp": now_iso,
                }
            ]
        },
        headers=client_h,
    )
    assert conflict_sync.status_code == 200
    assert conflict_sync.json()["conflict_count"] == 1

    sync_logs = db_session.scalars(select(OfflineSyncLog)).all()
    assert len(sync_logs) == 4


def test_concurrent_approvals_preserve_stock_invariant(
    client: TestClient, test_engine: object, db_session: Session
) -> None:
    """Verify PostgreSQL row locking prevents double-reservation under concurrent approvals."""
    from sqlalchemy.engine import Engine

    assert isinstance(test_engine, Engine)
    admin_h = login_headers(client, "admin@indus-inventory.com", "Admin@1234")
    client_h = login_headers(client, "client@indus-inventory.com", "Client@1234")

    # Create fresh test component with exact stock = 5
    comp_resp = client.post(
        "/api/components",
        json={
            "component_code": "CONC-500",
            "name": "Concurrency Lock Sensor",
            "category": "Test",
            "initial_stock": 5,
            "minimum_stock_threshold": 1,
        },
        headers=admin_h,
    )
    assert comp_resp.status_code == 201
    comp_id = comp_resp.json()["id"]

    # Create 4 pending requests of qty=3 each (total demanded = 12 vs available = 5)
    req_ids = [
        client.post(
            "/api/requests",
            json={"component_id": comp_id, "requested_quantity": 3, "purpose": f"Concurrent {i}"},
            headers=client_h,
        ).json()["id"]
        for i in range(4)
    ]

    SessionFactory = sessionmaker(
        autocommit=False, autoflush=False, bind=test_engine, class_=Session
    )

    from app.models import User
    from app.schemas.order import ApproveRequestPayload
    from app.services.order_service import approve_request_and_issue_qr

    worker = db_session.scalar(select(User).where(User.email == "worker@indus-inventory.com"))
    assert worker is not None
    worker_id = worker.id

    def attempt_approve(rid: int) -> str:
        with SessionFactory() as thread_db:
            w = thread_db.scalar(select(User).where(User.id == worker_id))
            assert w is not None
            try:
                approve_request_and_issue_qr(
                    thread_db,
                    request_id=rid,
                    worker=w,
                    payload=ApproveRequestPayload(),
                )
                return "OK"
            except Exception as exc:
                thread_db.rollback()
                return f"ERR:{exc}"

    with ThreadPoolExecutor(max_workers=4) as pool:
        outcomes = list(pool.map(attempt_approve, req_ids))

    ok_count = sum(1 for o in outcomes if o == "OK")
    assert ok_count == 1

    inv = db_session.scalar(select(Inventory).where(Inventory.component_id == comp_id))
    assert inv is not None
    db_session.refresh(inv)
    assert inv.available_stock == 2
    assert inv.reserved_stock == 3
    assert inv.total_stock == 5


def test_excel_import_validation_duplicate_preview_commit_and_export(
    client: TestClient, db_session: Session
) -> None:
    """Test Excel validation, duplicates, preview-before-commit, exports, and real workbook."""
    admin_h = login_headers(client, "admin@indus-inventory.com", "Admin@1234")

    df = pd.DataFrame(
        [
            {
                "component_code": "IND-NEW-901",
                "name": "Hydraulic Valve Cartridge",
                "category": "Hydraulics",
                "total_stock": 25,
                "minimum_stock_threshold": 5,
                "storage_location": "W2-R1",
            },
            {
                "component_code": "IND-5400561",
                "name": "Pierce Bushing",
                "category": "Finpress Tooling",
                "total_stock": 40,
                "minimum_stock_threshold": 3,
                "storage_location": "W1 -R6-E-Box No-1",
            },
            {
                "component_code": "IND-NEW-901",
                "name": "Duplicate Valve Entry",
                "category": "Hydraulics",
                "total_stock": 10,
                "minimum_stock_threshold": 2,
                "storage_location": "W2-R1",
            },
            {
                "component_code": "IND-BAD-NEG",
                "name": "Negative Stock Row",
                "category": "Hydraulics",
                "total_stock": -4,
                "minimum_stock_threshold": 2,
                "storage_location": "W2-R1",
            },
            {
                "component_code": "IND-BAD-TXT",
                "name": "Corrupt Text Stock",
                "category": "Hydraulics",
                "total_stock": "#VALUE!",
                "minimum_stock_threshold": 2,
                "storage_location": "W2-R1",
            },
        ]
    )
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="ImportSheet")

    preview_resp = client.post(
        "/api/excel/import/preview",
        data={"import_mode": "upsert_merge"},
        files={
            "file": (
                "stock_batch.xlsx",
                buf.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
        headers=admin_h,
    )
    assert preview_resp.status_code == 200
    preview = preview_resp.json()
    assert preview["valid_insert_count"] == 1
    assert preview["valid_update_count"] == 1
    assert preview["duplicate_count"] == 1
    assert preview["invalid_count"] == 2

    # Ensure preview did NOT modify DB yet
    not_inserted = db_session.scalar(
        select(Component).where(Component.component_code == "IND-NEW-901")
    )
    assert not_inserted is None

    # Confirm valid preview rows
    confirm_resp = client.post(
        "/api/excel/import/confirm",
        json={
            "filename": preview["filename"],
            "import_mode": "upsert_merge",
            "reason": "Annual physical toolroom Excel reconciliation",
            "rows": preview["rows"],
        },
        headers=admin_h,
    )
    assert confirm_resp.status_code == 200
    assert confirm_resp.json()["inserted_count"] == 1
    assert confirm_resp.json()["updated_count"] == 1
    assert confirm_resp.json()["skipped_count"] == 3

    inserted_comp = db_session.scalar(
        select(Component).where(Component.component_code == "IND-NEW-901")
    )
    assert inserted_comp is not None
    assert inserted_comp.inventory.available_stock == 25

    updated_comp = db_session.scalar(
        select(Component).where(Component.component_code == "IND-5400561")
    )
    assert updated_comp is not None
    db_session.refresh(updated_comp.inventory)
    assert updated_comp.inventory.available_stock == 40

    # Export Excel workbooks and validate XLSX structure
    inv_export = client.get("/api/excel/export/inventory", headers=admin_h)
    assert inv_export.status_code == 200
    wb_inv = openpyxl.load_workbook(io.BytesIO(inv_export.content))
    assert "Inventory" in wb_inv.sheetnames

    tx_export = client.get("/api/excel/export/transactions", headers=admin_h)
    assert tx_export.status_code == 200
    wb_tx = openpyxl.load_workbook(io.BytesIO(tx_export.content))
    assert "Inventory_Transactions" in wb_tx.sheetnames

    # If the user's real Indus workbook artifact exists, verify preview parses it cleanly
    real_xlsx = Path(
        r"C:/Users/ayush/.gemini/antigravity/brain/"
        r"3bf347c3-12a2-4731-89b6-2cc8be6cad0c/.user_uploaded/"
        r"media_1796298213599_291d4a97.xlsx"
    )
    if real_xlsx.exists():
        real_prev = client.post(
            "/api/excel/import/preview",
            data={"import_mode": "upsert_merge"},
            files={
                "file": (
                    real_xlsx.name,
                    real_xlsx.read_bytes(),
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
            headers=admin_h,
        )
        assert real_prev.status_code == 200
        assert real_prev.json()["detected_format"] == "indus_toolroom_ledger"
        assert real_prev.json()["total_rows_scanned"] > 50

    assert db_session.scalar(
        select(AuditLog).where(AuditLog.action == "EXCEL_IMPORT_COMMIT")
    ) is not None
