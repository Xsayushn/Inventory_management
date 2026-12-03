"""Initialize production roles and create the first administrator exactly once."""

from __future__ import annotations

import json
import os

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import select

from app.core.database import SessionLocal
from app.core.security import hash_password
from app.models import AuditLog, Role, User
from app.seed import ROLE_DEFINITIONS


def bootstrap_production() -> str:
    """Ensure roles exist and provision an initial admin only for an empty admin roster."""
    with SessionLocal() as db:
        role_map: dict[str, Role] = {}
        for role_name, description in ROLE_DEFINITIONS:
            role = db.scalar(select(Role).where(Role.name == role_name))
            if role is None:
                role = Role(name=role_name, description=description)
                db.add(role)
                db.flush()
            role_map[role_name] = role

        admin_role = role_map["admin"]
        existing_admin = db.scalar(select(User.id).where(User.role_id == admin_role.id).limit(1))
        if existing_admin is not None:
            db.commit()
            return "Production bootstrap complete; administrator already exists."

        email = os.getenv("BOOTSTRAP_ADMIN_EMAIL", "").strip().lower()
        password = os.getenv("BOOTSTRAP_ADMIN_PASSWORD", "")
        full_name = os.getenv("BOOTSTRAP_ADMIN_NAME", "").strip()
        employee_code = os.getenv("BOOTSTRAP_ADMIN_EMPLOYEE_CODE", "").strip() or None

        if not email or not password or not full_name:
            raise RuntimeError(
                "No administrator exists. Set BOOTSTRAP_ADMIN_EMAIL, "
                "BOOTSTRAP_ADMIN_PASSWORD, and BOOTSTRAP_ADMIN_NAME for first startup."
            )
        try:
            TypeAdapter(EmailStr).validate_python(email)
        except ValidationError as exc:
            raise RuntimeError("BOOTSTRAP_ADMIN_EMAIL must be a valid email address.") from exc
        if len(full_name) < 2 or len(full_name) > 120:
            raise RuntimeError("BOOTSTRAP_ADMIN_NAME must be between 2 and 120 characters.")
        if len(password.encode("utf-8")) < 16 or len(password.encode("utf-8")) > 72:
            raise RuntimeError(
                "BOOTSTRAP_ADMIN_PASSWORD must be between 16 and 72 UTF-8 bytes long."
            )
        if len(employee_code or "") > 64:
            raise RuntimeError("BOOTSTRAP_ADMIN_EMPLOYEE_CODE must be at most 64 characters.")

        if db.scalar(select(User.id).where(User.email == email)) is not None:
            raise RuntimeError("BOOTSTRAP_ADMIN_EMAIL is already assigned to a non-admin account.")
        if employee_code and db.scalar(
            select(User.id).where(User.employee_code == employee_code)
        ) is not None:
            raise RuntimeError(
                "BOOTSTRAP_ADMIN_EMPLOYEE_CODE is already assigned to another account."
            )

        admin = User(
            role_id=admin_role.id,
            full_name=full_name,
            email=email,
            employee_code=employee_code,
            password_hash=hash_password(password),
            is_active=True,
            last_login_at=None,
        )
        db.add(admin)
        db.flush()
        db.add(
            AuditLog(
                actor_user_id=None,
                actor_email=email,
                actor_role="admin",
                action="SYSTEM_BOOTSTRAP_ADMIN",
                entity_type="user",
                entity_id=str(admin.id),
                reason="Created the first administrator during production bootstrap.",
                details_json=json.dumps({"email": email}),
            )
        )
        db.commit()
        return "Production bootstrap complete; initial administrator created."


def main() -> None:
    print(bootstrap_production())


if __name__ == "__main__":
    main()
