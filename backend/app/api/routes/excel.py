"""Administrator Excel import preview/confirm and report export routes."""

from __future__ import annotations

import io

import pandas as pd
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.api.deps import get_client_ip, require_roles
from app.core.database import get_db
from app.models import User
from app.schemas.inventory import (
    ExcelImportConfirmRequest,
    ExcelImportConfirmResponse,
    ExcelImportMode,
    ExcelImportPreviewResponse,
)
from app.services.excel_service import (
    commit_excel_import,
    export_inventory_workbook,
    export_transactions_workbook,
    preview_excel_import,
)

router = APIRouter(prefix="/excel", tags=["Excel Integration"])


@router.post("/import/preview", response_model=ExcelImportPreviewResponse)
def preview_excel_upload(
    file: UploadFile = File(...),
    import_mode: ExcelImportMode = Form(default="upsert_merge"),
    _admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> ExcelImportPreviewResponse:
    """Validate uploaded Excel file and preview inserts, updates, duplicates, and invalid rows."""
    filename = file.filename or "uploaded_inventory.xlsx"
    if not filename.lower().endswith((".xlsx", ".xlsm", ".xls")):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported file extension. Please upload an .xlsx Excel file.",
        )

    # Keep the OpenPyXL/Pandas parsing work in FastAPI's sync worker pool so it
    # cannot block the event loop and make Render's /api/health check time out.
    content = file.file.read()
    if not content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded Excel file is empty.",
        )
    return preview_excel_import(
        db,
        filename=filename,
        file_bytes=content,
        import_mode=import_mode,
    )


@router.post("/import/confirm", response_model=ExcelImportConfirmResponse)
def confirm_excel_upload(
    payload: ExcelImportConfirmRequest,
    request: Request,
    admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> ExcelImportConfirmResponse:
    """Commit confirmed Excel inventory updates transactionally with audit logs."""
    return commit_excel_import(
        db,
        payload=payload,
        admin_user=admin_user,
        ip_address=get_client_ip(request),
    )


@router.get("/export/inventory")
def download_inventory_excel(
    _admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> Response:
    """Export current inventory catalogue & balances as XLSX."""
    data = export_inventory_workbook(db)
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="indus_inventory_export.xlsx"'},
    )


@router.get("/export/transactions")
def download_transactions_excel(
    _admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> Response:
    """Export full stock movement & transaction history as XLSX."""
    data = export_transactions_workbook(db)
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="indus_transactions_export.xlsx"'},
    )


@router.get("/template")
def download_excel_template(
    _admin: User = Depends(require_roles("admin")),
) -> Response:
    """Download a clean sample Excel template compatible with the importer."""
    sample_df = pd.DataFrame(
        [
            {
                "component_code": "IND-SAMPLE-001",
                "name": "Sample Precision Pierce Punch",
                "category": "Finpress Tooling",
                "machine_line": "mc 101 - Tridan Finpress",
                "part_number": "SP-1001",
                "sap_part_code": "5499999",
                "new_part_code": "3710000099999",
                "unit_of_measurement": "PCS",
                "total_stock": 25,
                "minimum_stock_threshold": 5,
                "storage_location": "W1-R6-E-Box-1",
                "supplier_details": "GST China",
            }
        ]
    )
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        sample_df.to_excel(writer, index=False, sheet_name="InventoryTemplate")
    return Response(
        content=buf.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="inventory_import_template.xlsx"'},
    )
