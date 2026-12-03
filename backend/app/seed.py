"""Database seed script creating default roles, demo users, and Indus spare parts."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.core.security import hash_password
from app.models import (
    AuditLog,
    Component,
    Inventory,
    InventoryTransaction,
    Notification,
    Role,
    User,
)

ROLE_DEFINITIONS: list[tuple[str, str]] = [
    ("client", "Requests components from inventory and scans QR codes to confirm receipt."),
    ("worker", "Reviews client requests, reserves stock, and displays signed handover QR codes."),
    ("admin", "Full administrative control over stock, Excel imports/exports, users, and audits."),
]

DEMO_USERS: list[dict[str, str]] = [
    {
        "role": "admin",
        "full_name": "Rajesh Kulkarni",
        "email": "admin@indus-inventory.com",
        "password": "Admin@1234",
        "employee_code": "ADMIN-001",
        "department": "Tool Room Administration",
    },
    {
        "role": "worker",
        "full_name": "Suresh Nair",
        "email": "worker@indus-inventory.com",
        "password": "Worker@1234",
        "employee_code": "WRK-101",
        "department": "Main Tool Room & Dispatch",
    },
    {
        "role": "worker",
        "full_name": "Vikram Patil",
        "email": "worker2@indus-inventory.com",
        "password": "Worker@1234",
        "employee_code": "WRK-102",
        "department": "Finpress Bay Dispatch",
    },
    {
        "role": "client",
        "full_name": "Anand Verma",
        "email": "client@indus-inventory.com",
        "password": "Client@1234",
        "employee_code": "CLT-201",
        "department": "Finpress Production Line mc101",
    },
    {
        "role": "client",
        "full_name": "Meera Deshmukh",
        "email": "client2@indus-inventory.com",
        "password": "Client@1234",
        "employee_code": "CLT-202",
        "department": "Expander & Brazing Bay",
    },
]

SEED_COMPONENTS: list[dict[str, str | int | None]] = [
    {
        "component_code": "IND-3610101090241",
        "part_number": "Indus # 3255",
        "sap_part_code": None,
        "new_part_code": "3610101090241, 3710000067189",
        "name": "Pierce Punch (new)",
        "category": "Finpress Tooling",
        "machine_line": "mc 101 - Tridan Finpress",
        "description": "Precision piercing punch for Tridan Finpress mc 101 stage",
        "unit_of_measurement": "PCS",
        "storage_location": "W1 -R6-E-Box No-1",
        "supplier_details": "GST China, Hi Tech, China",
        "minimum_stock_threshold": 6,
        "stock": 8,
    },
    {
        "component_code": "IND-5400561",
        "part_number": "3257 (Indus), FB12914 (Tridan)",
        "sap_part_code": "5400561",
        "new_part_code": "3710000067525",
        "name": "Pierce Bushing",
        "category": "Finpress Tooling",
        "machine_line": "mc 101 - Tridan Finpress",
        "description": "Guide bushing for Tridan Finpress die set",
        "unit_of_measurement": "PCS",
        "storage_location": "W1 -R6-E-Box No-1",
        "supplier_details": "GST China, Hi Tech, China",
        "minimum_stock_threshold": 2,
        "stock": 14,
    },
    {
        "component_code": "IND-5400443",
        "part_number": "HC-31P",
        "sap_part_code": "5400443",
        "new_part_code": "3740000065619",
        "name": "Fotek counter HC-31P, 110VAC",
        "category": "Electrical & Sensors",
        "machine_line": "mc 101 - Tridan Finpress",
        "description": "Digital stroke counter module 110VAC",
        "unit_of_measurement": "PCS",
        "storage_location": "Cupboard-2 Electrical Box",
        "supplier_details": "Gao",
        "minimum_stock_threshold": 5,
        "stock": 3,
    },
    {
        "component_code": "IND-5401848",
        "part_number": "Model - P-510",
        "sap_part_code": "5401848",
        "new_part_code": None,
        "name": "Pneumatic Lubricant Oil, Model - P-510",
        "category": "Lubricants & Consumables",
        "machine_line": "mc 101 - Tridan Finpress",
        "description": "Pneumatic FRL airline lubricating oil",
        "unit_of_measurement": "LTR",
        "storage_location": "Ground Floor store",
        "supplier_details": "AL Mahboob",
        "minimum_stock_threshold": 5,
        "stock": 20,
    },
    {
        "component_code": "IND-3740000065817",
        "part_number": "TM-1704",
        "sap_part_code": None,
        "new_part_code": "3740000065817",
        "name": "Micro Limit Switch, 15A/ 250VAC",
        "category": "Electrical & Sensors",
        "machine_line": "mc 102 - Hidaka Finpress",
        "description": "Safety limit switch 15A 250VAC for Hidaka press",
        "unit_of_measurement": "PCS",
        "storage_location": "W1-R7-E- Box NO1",
        "supplier_details": "Gao",
        "minimum_stock_threshold": 2,
        "stock": 6,
    },
    {
        "component_code": "IND-5400500",
        "part_number": "MC202-L00",
        "sap_part_code": "5400500",
        "new_part_code": "3710000065419",
        "name": 'Oil Mixing unit with 1/2"NPT/BSP ports',
        "category": "Pneumatics & Hydraulics",
        "machine_line": "mc 102 - Hidaka Finpress",
        "description": "Oil mist mixing manifold assembly",
        "unit_of_measurement": "PCS",
        "storage_location": "W1-R7-E- Box",
        "supplier_details": "Indus Approved Vendor",
        "minimum_stock_threshold": 3,
        "stock": 8,
    },
    {
        "component_code": "IND-5400703",
        "part_number": "C-104",
        "sap_part_code": "5400703",
        "new_part_code": "3720000066546",
        "name": "V- Belt C-104 of main motor",
        "category": "Transmission & Belts",
        "machine_line": "mc 102 - Hidaka Finpress",
        "description": "Main drive C-section V-belt",
        "unit_of_measurement": "PCS",
        "storage_location": "W1-20-C Belt Box",
        "supplier_details": "Suntechno",
        "minimum_stock_threshold": 4,
        "stock": 3,
    },
    {
        "component_code": "IND-5400753",
        "part_number": "#3291a",
        "sap_part_code": "5400753",
        "new_part_code": "3720413465012",
        "name": "Pierce Punch (New) #3291a",
        "category": "Finpress Tooling",
        "machine_line": "mc 102 - Hidaka Finpress",
        "description": "Hidaka Finpress piercing punch",
        "unit_of_measurement": "PCS",
        "storage_location": "W1-R7-E- Box NO1",
        "supplier_details": "GST China",
        "minimum_stock_threshold": 4,
        "stock": 12,
    },
    {
        "component_code": "IND-5400315",
        "part_number": "6.20mm / 7.2mm tube",
        "sap_part_code": "5400315",
        "new_part_code": None,
        "name": "Mandrel 6.20 mm thickness (7.2 mm tube)",
        "category": "Tube Bending Tooling",
        "machine_line": "OMS Hair Pin Bender",
        "description": "Internal bending mandrel for 7.2 mm copper/aluminium tube",
        "unit_of_measurement": "PCS",
        "storage_location": "W1-R4-D-BOX No-1",
        "supplier_details": "OMS",
        "minimum_stock_threshold": 4,
        "stock": 30,
    },
    {
        "component_code": "IND-5400960",
        "part_number": "M3",
        "sap_part_code": "5400960",
        "new_part_code": "3710000065606",
        "name": "Bullet screw M3",
        "category": "Fasteners & Bullets",
        "machine_line": "Vertical Expander Bullet",
        "description": "High-tensile M3 bullet screw for expander rods",
        "unit_of_measurement": "PCS",
        "storage_location": "G6, Rack No 02 (B) Box No 2",
        "supplier_details": "JDM",
        "minimum_stock_threshold": 100,
        "stock": 1312,
    },
    {
        "component_code": "IND-5400510",
        "part_number": "M4",
        "sap_part_code": "5400510",
        "new_part_code": "3710000065084",
        "name": "Bullet screw M4",
        "category": "Fasteners & Bullets",
        "machine_line": "Vertical Expander Bullet",
        "description": "High-tensile M4 bullet screw for expander rods",
        "unit_of_measurement": "PCS",
        "storage_location": "G6, Rack No 02 (H) Box No 2",
        "supplier_details": "JDM",
        "minimum_stock_threshold": 50,
        "stock": 751,
    },
    {
        "component_code": "IND-5400530",
        "part_number": "OXH1110401-02001",
        "sap_part_code": "5400530",
        "new_part_code": "3710000067097",
        "name": 'Pierce Punch (New) 3/8"',
        "category": "Finpress Tooling",
        "machine_line": "mc 106 - Burr Oak Finpress",
        "description": '3/8" Pierce Punch for Burr Oak Finpress',
        "unit_of_measurement": "PCS",
        "storage_location": "W1-R8-E- Box No.4",
        "supplier_details": "Micro research",
        "minimum_stock_threshold": 5,
        "stock": 9,
    },
    {
        "component_code": "IND-5401657",
        "part_number": "A-Station 5.0mm",
        "sap_part_code": "5401657",
        "new_part_code": "3620000000455",
        "name": "5.0mm Round Punch standard, A station",
        "category": "Sheet Metal Punching",
        "machine_line": "mc 124 - Amada Turret Punch",
        "description": "Amada turret A-station 5.0mm round punch",
        "unit_of_measurement": "PCS",
        "storage_location": "W1-R20-F-Wooden Box",
        "supplier_details": "Saraswati tool",
        "minimum_stock_threshold": 3,
        "stock": 0,
    },
    {
        "component_code": "IND-5400656",
        "part_number": "E51-319V",
        "sap_part_code": "5400656",
        "new_part_code": "3720000066094",
        "name": "Weh coupler Seal (white)(viton) E51-319V",
        "category": "Seals & Couplers",
        "machine_line": "Leak Testing Couplers",
        "description": "White Viton replacement seal for WEH test coupler",
        "unit_of_measurement": "PCS",
        "storage_location": "G-6 CUPBOARD NO-2",
        "supplier_details": "Sun Techno",
        "minimum_stock_threshold": 50,
        "stock": 1216,
    },
    {
        "component_code": "IND-5401015",
        "part_number": "S 30 x 30mm",
        "sap_part_code": "5401015",
        "new_part_code": "3740000066687",
        "name": "Aluminum Extrusion section S 30 x 30mm",
        "category": "Structural Profiles",
        "machine_line": "Aluminium Extrusion Table",
        "description": "30x30mm anodized aluminium T-slot extrusion beam",
        "unit_of_measurement": "MTR",
        "storage_location": "M5 Ground Store",
        "supplier_details": "Gulf Extrusions",
        "minimum_stock_threshold": 10,
        "stock": 32,
    },
    {
        "component_code": "IND-FA14725",
        "part_number": "FA14725",
        "sap_part_code": None,
        "new_part_code": None,
        "name": "Insert Bushing FA14725",
        "category": "Finpress Tooling",
        "machine_line": "mc 101 - Tridan Finpress",
        "description": "Tridan die insert bushing FA14725",
        "unit_of_measurement": "PCS",
        "storage_location": "W1 -R6-E-Box No-1",
        "supplier_details": "GST China, Hi Tech, China",
        "minimum_stock_threshold": 6,
        "stock": 3,
    },
]


def seed_database(db: Session) -> dict[str, int]:
    """Seed base roles, demo users, and initial spare parts catalogue idempotently."""
    roles_created = 0
    role_map: dict[str, Role] = {}
    for role_name, desc in ROLE_DEFINITIONS:
        role = db.scalar(select(Role).where(Role.name == role_name))
        if role is None:
            role = Role(name=role_name, description=desc)
            db.add(role)
            db.flush()
            roles_created += 1
        role_map[role_name] = role

    users_created = 0
    user_map: dict[str, User] = {}
    for udata in DEMO_USERS:
        user = db.scalar(select(User).where(User.email == udata["email"]))
        if user is None:
            user = User(
                role_id=role_map[udata["role"]].id,
                full_name=udata["full_name"],
                email=udata["email"],
                employee_code=udata["employee_code"],
                department=udata["department"],
                password_hash=hash_password(udata["password"]),
                is_active=True,
            )
            db.add(user)
            db.flush()
            users_created += 1
        user_map[udata["email"]] = user

    admin_user = user_map["admin@indus-inventory.com"]
    components_created = 0

    for item in SEED_COMPONENTS:
        code = str(item["component_code"])
        existing = db.scalar(select(Component).where(Component.component_code == code))
        if existing is not None:
            continue

        initial_stock = int(item["stock"] or 0)
        threshold = int(item["minimum_stock_threshold"] or 0)

        comp = Component(
            component_code=code,
            part_number=str(item["part_number"]) if item["part_number"] is not None else None,
            sap_part_code=str(item["sap_part_code"]) if item["sap_part_code"] is not None else None,
            new_part_code=str(item["new_part_code"]) if item["new_part_code"] is not None else None,
            name=str(item["name"]),
            category=str(item["category"]),
            machine_line=str(item["machine_line"]) if item["machine_line"] is not None else None,
            description=str(item["description"]) if item["description"] is not None else None,
            unit_of_measurement=str(item["unit_of_measurement"]),
            storage_location=(
                str(item["storage_location"]) if item["storage_location"] is not None else None
            ),
            supplier_details=(
                str(item["supplier_details"]) if item["supplier_details"] is not None else None
            ),
            minimum_stock_threshold=threshold,
            is_active=True,
            created_by=admin_user.id,
        )
        db.add(comp)
        db.flush()

        inv = Inventory(
            component_id=comp.id,
            total_stock=initial_stock,
            available_stock=initial_stock,
            reserved_stock=0,
        )
        db.add(inv)
        db.flush()

        tx = InventoryTransaction(
            component_id=comp.id,
            order_id=None,
            performed_by=admin_user.id,
            transaction_type="OPENING_BALANCE",
            quantity_delta=initial_stock,
            available_delta=initial_stock,
            reserved_delta=0,
            total_before=0,
            total_after=initial_stock,
            available_before=0,
            available_after=initial_stock,
            reserved_before=0,
            reserved_after=0,
            reason="Initial seeded spare parts stock from Indus Tool Room baseline",
            reference_id=f"SEED-{code}",
        )
        db.add(tx)

        if initial_stock <= threshold:
            for target_role in ("admin", "worker"):
                db.add(
                    Notification(
                        user_id=None,
                        target_role=target_role,
                        notification_type="LOW_STOCK_ALERT",
                        title=f"Low Stock Alert: {comp.name}",
                        message=(
                            f"{comp.component_code} has {initial_stock} "
                            f"{comp.unit_of_measurement} available (threshold: {threshold})."
                        ),
                        related_entity_type="component",
                        related_entity_id=comp.id,
                    )
                )

        components_created += 1

    if components_created > 0 or users_created > 0:
        db.add(
            AuditLog(
                actor_user_id=admin_user.id,
                actor_email=admin_user.email,
                actor_role="admin",
                action="SYSTEM_SEED",
                entity_type="system",
                entity_id="seed",
                reason="Initial database bootstrap with roles, demo users, and Indus spare parts",
                details_json=(
                    f'{{"roles_created": {roles_created}, '
                    f'"users_created": {users_created}, '
                    f'"components_created": {components_created}}}'
                ),
            )
        )

    db.commit()
    return {
        "roles_created": roles_created,
        "users_created": users_created,
        "components_created": components_created,
    }


def main() -> None:
    """CLI entrypoint for seeding PostgreSQL."""
    with SessionLocal() as db:
        summary = seed_database(db)
        print(f"Seed complete: {summary}")


if __name__ == "__main__":
    main()
