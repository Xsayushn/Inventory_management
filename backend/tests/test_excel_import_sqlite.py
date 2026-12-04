"""SQLite regression coverage for Excel imports that do not need PostgreSQL."""

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.api.routes.components import component_to_out
from app.core.database import Base
from app.models import Component, InventoryTransaction, Notification, Role, User
from app.schemas.inventory import ExcelImportConfirmRequest, ExcelImportRowPreview
from app.services.excel_service import commit_excel_import


def test_excel_import_creates_inventory_and_stock_ledger() -> None:
    """New component imports initialize inventory before applying stock movement."""
    engine = create_engine("sqlite+pysqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)

    try:
        with Session(engine, autoflush=False) as db:
            admin_role = Role(name="admin")
            db.add(admin_role)
            db.flush()
            admin = User(
                role_id=admin_role.id,
                full_name="Test Admin",
                email="admin@example.test",
                password_hash="not-used",
            )
            db.add(admin)
            db.commit()

            response = commit_excel_import(
                db,
                payload=ExcelImportConfirmRequest(
                    filename="stock.xlsx",
                    import_mode="upsert_merge",
                    notify_clients=False,
                    rows=[
                        ExcelImportRowPreview(
                            row_number=2,
                            sheet_name="Sheet1",
                            component_code="TEST-001",
                            name="Test component " + ("x" * 200),
                            category="General",
                            incoming_stock=1,
                            minimum_stock_threshold=5,
                            action="INSERT",
                        )
                    ],
                ),
                admin_user=admin,
            )

            component = db.scalar(select(Component).where(Component.component_code == "TEST-001"))
            transactions = db.scalars(select(InventoryTransaction)).all()

            assert response.inserted_count == 1
            assert component is not None and component.inventory is not None
            assert component.inventory.available_stock == 1
            assert component.inventory.version == 2
            assert len(transactions) == 1
            assert transactions[0].quantity_delta == 1
            notifications = db.scalars(select(Notification)).all()
            assert len(notifications) == 2
            assert all(len(notification.title) <= 160 for notification in notifications)

            component.name = "f"
            db.commit()
            assert component_to_out(component).name == component.component_code
    finally:
        engine.dispose()
