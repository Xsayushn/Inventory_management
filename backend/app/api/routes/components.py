"""Component master catalogue, manual stock adjustments, and movement ledger routes."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_client_ip, get_current_user, require_roles
from app.core.database import get_db
from app.models import Component, ComponentRequest, Inventory, InventoryTransaction, User
from app.schemas.inventory import (
    ComponentCreateRequest,
    ComponentOut,
    ComponentUpdateRequest,
    InventoryTransactionOut,
    ManualStockAdjustRequest,
)
from app.services.audit_service import (
    apply_stock_movement,
    check_and_emit_low_stock_alerts,
    record_audit_log,
)

router = APIRouter(tags=["Components & Inventory"])


def component_to_out(comp: Component) -> ComponentOut:
    """Serialize Component + Inventory into unified API schema."""
    inv = comp.inventory
    total_stock = inv.total_stock if inv is not None else 0
    available_stock = inv.available_stock if inv is not None else 0
    reserved_stock = inv.reserved_stock if inv is not None else 0
    last_updated = inv.last_updated_at if inv is not None else comp.updated_at
    display_name = comp.name if len(comp.name.strip()) >= 2 else comp.component_code

    return ComponentOut(
        id=comp.id,
        component_code=comp.component_code,
        part_number=comp.part_number,
        sap_part_code=comp.sap_part_code,
        new_part_code=comp.new_part_code,
        name=display_name,
        category=comp.category,
        machine_line=comp.machine_line,
        description=comp.description,
        unit_of_measurement=comp.unit_of_measurement,
        storage_location=comp.storage_location,
        supplier_details=comp.supplier_details,
        minimum_stock_threshold=comp.minimum_stock_threshold,
        is_active=comp.is_active,
        total_stock=total_stock,
        available_stock=available_stock,
        reserved_stock=reserved_stock,
        is_low_stock=available_stock <= comp.minimum_stock_threshold,
        last_updated_at=last_updated,
        created_at=comp.created_at,
        updated_at=comp.updated_at,
    )


@router.get("/components/categories", response_model=list[str])
def list_categories(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[str]:
    """Return sorted distinct component categories for filtering."""
    rows = db.scalars(
        select(Component.category)
        .where(Component.is_active.is_(True))
        .distinct()
        .order_by(Component.category.asc())
    ).all()
    return list(rows)


@router.get("/components", response_model=list[ComponentOut])
def list_components(
    search: str | None = Query(default=None),
    category: str | None = Query(default=None),
    low_stock_only: bool = Query(default=False),
    include_inactive: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ComponentOut]:
    """List catalog components and current inventory levels with filters."""
    stmt = select(Component).join(Inventory, Component.id == Inventory.component_id)
    if not include_inactive or current_user.role.name == "client":
        stmt = stmt.where(Component.is_active.is_(True))
    if category:
        stmt = stmt.where(Component.category == category)
    if low_stock_only:
        stmt = stmt.where(Inventory.available_stock <= Component.minimum_stock_threshold)
    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Component.component_code.ilike(term),
                Component.name.ilike(term),
                Component.part_number.ilike(term),
                Component.sap_part_code.ilike(term),
                Component.machine_line.ilike(term),
                Component.storage_location.ilike(term),
            )
        )

    components = db.scalars(stmt.order_by(Component.id.asc())).all()
    return [component_to_out(c) for c in components]


@router.get("/components/{component_id}", response_model=ComponentOut)
def get_component(
    component_id: int,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ComponentOut:
    """Fetch single component details and live stock."""
    comp = db.scalar(select(Component).where(Component.id == component_id))
    if comp is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Component not found.")
    return component_to_out(comp)


@router.post("/components", response_model=ComponentOut, status_code=status.HTTP_201_CREATED)
def create_component(
    payload: ComponentCreateRequest,
    request: Request,
    admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> ComponentOut:
    """Create a new component record with initial stock and ledger entry."""
    code = payload.component_code.strip()
    if db.scalar(select(Component).where(Component.component_code == code)) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Component code '{code}' already exists.",
        )

    comp = Component(
        component_code=code,
        part_number=payload.part_number,
        sap_part_code=payload.sap_part_code,
        new_part_code=payload.new_part_code,
        name=payload.name.strip(),
        category=payload.category.strip(),
        machine_line=payload.machine_line,
        description=payload.description,
        unit_of_measurement=payload.unit_of_measurement.strip(),
        storage_location=payload.storage_location,
        supplier_details=payload.supplier_details,
        minimum_stock_threshold=payload.minimum_stock_threshold,
        is_active=True,
        created_by=admin_user.id,
    )
    db.add(comp)
    db.flush()

    inv = Inventory(
        component_id=comp.id,
        total_stock=0,
        available_stock=0,
        reserved_stock=0,
    )
    db.add(inv)
    db.flush()

    if payload.initial_stock > 0:
        apply_stock_movement(
            db,
            component=comp,
            inventory=inv,
            actor=admin_user,
            transaction_type="OPENING_BALANCE",
            available_delta=payload.initial_stock,
            reserved_delta=0,
            reference_id=comp.component_code,
            reason=payload.reason,
        )
    check_and_emit_low_stock_alerts(db, component=comp, inventory=inv)

    record_audit_log(
        db,
        actor=admin_user,
        action="COMPONENT_CREATE",
        entity_type="component",
        entity_id=comp.id,
        reason=payload.reason,
        details={
            "component_code": comp.component_code,
            "initial_stock": payload.initial_stock,
            "minimum_stock_threshold": comp.minimum_stock_threshold,
        },
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(comp)
    return component_to_out(comp)


@router.put("/components/{component_id}", response_model=ComponentOut)
def update_component(
    component_id: int,
    payload: ComponentUpdateRequest,
    request: Request,
    admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> ComponentOut:
    """Update component metadata, storage location, or minimum stock threshold."""
    comp = db.scalar(select(Component).where(Component.id == component_id))
    if comp is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Component not found.")

    changes = payload.model_dump(exclude_unset=True)
    for field, value in changes.items():
        setattr(comp, field, value)

    db.flush()
    if comp.inventory is not None:
        check_and_emit_low_stock_alerts(db, component=comp, inventory=comp.inventory)

    record_audit_log(
        db,
        actor=admin_user,
        action="COMPONENT_UPDATE",
        entity_type="component",
        entity_id=comp.id,
        reason="Updated component catalog metadata / stock threshold",
        details=changes,
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(comp)
    return component_to_out(comp)


@router.delete("/components/{component_id}")
def delete_component(
    component_id: int,
    request: Request,
    admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Delete an unused component or deactivate one with existing transaction history."""
    comp = db.scalar(select(Component).where(Component.id == component_id))
    if comp is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Component not found.")

    if comp.inventory and comp.inventory.reserved_stock > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot delete component while stock is reserved for pending orders.",
        )

    req_count = db.scalar(
        select(func.count(ComponentRequest.id)).where(
            ComponentRequest.component_id == comp.id
        )
    )
    tx_count = db.scalar(
        select(func.count(InventoryTransaction.id)).where(
            InventoryTransaction.component_id == comp.id
        )
    )

    if (req_count or 0) > 0 or (tx_count or 0) > 0:
        comp.is_active = False
        record_audit_log(
            db,
            actor=admin_user,
            action="COMPONENT_DEACTIVATE",
            entity_type="component",
            entity_id=comp.id,
            reason="Deactivated component with historical requests or stock transactions",
            details={"component_code": comp.component_code},
            ip_address=get_client_ip(request),
        )
        db.commit()
        return {
            "detail": (
                f"Component {comp.component_code} deactivated "
                "(historical transactions preserved)."
            ),
            "deleted": False,
            "is_active": False,
        }

    code = comp.component_code
    db.delete(comp)
    record_audit_log(
        db,
        actor=admin_user,
        action="COMPONENT_DELETE",
        entity_type="component",
        entity_id=component_id,
        reason="Deleted unused component record",
        details={"component_code": code},
        ip_address=get_client_ip(request),
    )
    db.commit()
    return {"detail": f"Component {code} permanently deleted.", "deleted": True}


@router.post("/components/{component_id}/adjust-stock", response_model=ComponentOut)
def adjust_stock_manually(
    component_id: int,
    payload: ManualStockAdjustRequest,
    request: Request,
    admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> ComponentOut:
    """Manually increase or decrease available stock with mandatory reason and audit trail."""
    comp = db.scalar(select(Component).where(Component.id == component_id))
    if comp is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Component not found.")

    inv = db.scalar(
        select(Inventory)
        .where(Inventory.component_id == component_id)
        .with_for_update(of=Inventory)
    )
    if inv is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Inventory record not found."
        )

    tx_type = "MANUAL_ADJUSTMENT_IN" if payload.delta > 0 else "MANUAL_ADJUSTMENT_OUT"
    tx = apply_stock_movement(
        db,
        component=comp,
        inventory=inv,
        actor=admin_user,
        transaction_type=tx_type,
        available_delta=payload.delta,
        reserved_delta=0,
        reference_id=comp.component_code,
        reason=payload.reason,
    )

    record_audit_log(
        db,
        actor=admin_user,
        action="MANUAL_STOCK_ADJUST",
        entity_type="inventory",
        entity_id=comp.id,
        reason=payload.reason,
        details={
            "component_code": comp.component_code,
            "delta": payload.delta,
            "total_before": tx.total_before,
            "total_after": tx.total_after,
            "available_before": tx.available_before,
            "available_after": tx.available_after,
        },
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(comp)
    return component_to_out(comp)


@router.get("/inventory/transactions", response_model=list[InventoryTransactionOut])
def list_inventory_transactions(
    component_id: int | None = Query(default=None),
    transaction_type: str | None = Query(default=None),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
    _user: User = Depends(require_roles("worker", "admin")),
    db: Session = Depends(get_db),
) -> list[InventoryTransactionOut]:
    """Query historical inventory ledger movements with component, type, and date filters."""
    stmt = select(InventoryTransaction)
    if component_id is not None:
        stmt = stmt.where(InventoryTransaction.component_id == component_id)
    if transaction_type:
        stmt = stmt.where(InventoryTransaction.transaction_type == transaction_type)
    if date_from:
        stmt = stmt.where(InventoryTransaction.created_at >= date_from)
    if date_to:
        stmt = stmt.where(InventoryTransaction.created_at <= date_to)

    rows = db.scalars(
        stmt.order_by(InventoryTransaction.created_at.desc(), InventoryTransaction.id.desc()).limit(
            limit
        )
    ).all()

    return [
        InventoryTransactionOut(
            id=tx.id,
            component_id=tx.component_id,
            component_code=tx.component.component_code,
            component_name=tx.component.name,
            order_id=tx.order_id,
            order_number=tx.order.order_number if tx.order else None,
            performed_by=tx.performed_by,
            performed_by_name=tx.actor.full_name,
            transaction_type=tx.transaction_type,
            quantity_delta=tx.quantity_delta,
            available_delta=tx.available_delta,
            reserved_delta=tx.reserved_delta,
            total_before=tx.total_before,
            total_after=tx.total_after,
            available_before=tx.available_before,
            available_after=tx.available_after,
            reserved_before=tx.reserved_before,
            reserved_after=tx.reserved_after,
            reason=tx.reason,
            reference_id=tx.reference_id,
            created_at=tx.created_at,
        )
        for tx in rows
    ]
