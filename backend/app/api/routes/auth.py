"""Authentication, public QR verification key, and admin user management endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_client_ip, get_current_user, require_roles
from app.core.database import get_db
from app.core.security import (
    create_access_token,
    get_qr_signing_keys,
    hash_password,
    utcnow,
    verify_password,
)
from app.models import Role, User
from app.schemas.auth import (
    AdminCreateUserRequest,
    LoginRequest,
    RegisterClientRequest,
    TokenResponse,
    UserOut,
    UserStatusUpdateRequest,
)
from app.services.audit_service import record_audit_log

router = APIRouter(tags=["Authentication & Users"])


def _user_to_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        full_name=user.full_name,
        email=user.email,
        role=user.role.name,
        employee_code=user.employee_code,
        department=user.department,
        is_active=user.is_active,
        last_login_at=user.last_login_at,
        created_at=user.created_at,
    )


@router.post("/auth/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register_client(
    payload: RegisterClientRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """Register a new client user account and issue a JWT token."""
    normalized_email = payload.email.strip().lower()
    if db.scalar(select(User).where(User.email == normalized_email)) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email address already exists.",
        )
    if payload.employee_code:
        emp_code = payload.employee_code.strip()
        if db.scalar(select(User).where(User.employee_code == emp_code)) is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This employee/badge code is already registered.",
            )
    else:
        emp_code = None

    client_role = db.scalar(select(Role).where(Role.name == "client"))
    if client_role is None:
        client_role = Role(name="client", description="Client requester role")
        db.add(client_role)
        db.flush()

    user = User(
        role_id=client_role.id,
        full_name=payload.full_name.strip(),
        email=normalized_email,
        employee_code=emp_code,
        department=payload.department.strip() if payload.department else None,
        password_hash=hash_password(payload.password),
        is_active=True,
        last_login_at=utcnow(),
    )
    db.add(user)
    db.flush()

    record_audit_log(
        db,
        actor=None,
        action="CLIENT_REGISTER",
        entity_type="user",
        entity_id=user.id,
        reason="Self-service client account registration",
        details={"email": user.email},
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(user)

    token = create_access_token(user_id=user.id, email=user.email, role=user.role.name)
    return TokenResponse(access_token=token, user=_user_to_out(user))


@router.post("/auth/login", response_model=TokenResponse)
def login(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """Authenticate credentials and issue an RBAC-scoped JWT token."""
    normalized_email = payload.email.strip().lower()
    user = db.scalar(select(User).where(User.email == normalized_email))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is deactivated. Please contact an administrator.",
        )

    user.last_login_at = utcnow()
    record_audit_log(
        db,
        actor=user,
        action="USER_LOGIN",
        entity_type="user",
        entity_id=user.id,
        reason="Successful user authentication",
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(user)

    token = create_access_token(user_id=user.id, email=user.email, role=user.role.name)
    return TokenResponse(access_token=token, user=_user_to_out(user))


@router.get("/auth/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user)) -> UserOut:
    """Return currently authenticated user profile."""
    return _user_to_out(current_user)


@router.get("/auth/public-key")
def get_qr_public_jwk() -> dict[str, object]:
    """Return public ECDSA P-256 JWK for offline browser verification of signed QR tokens."""
    keys = get_qr_signing_keys()
    return {"algorithm": "ES256", "kid": keys.kid, "jwk": keys.public_jwk}


@router.get("/users", response_model=list[UserOut])
def list_users(
    role: str | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    search: str | None = Query(default=None),
    _admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> list[UserOut]:
    """List user accounts for administrative management."""
    stmt = select(User).join(Role)
    if role:
        stmt = stmt.where(Role.name == role)
    if is_active is not None:
        stmt = stmt.where(User.is_active == is_active)
    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                User.full_name.ilike(term),
                User.email.ilike(term),
                User.employee_code.ilike(term),
                User.department.ilike(term),
            )
        )
    users = db.scalars(stmt.order_by(User.id.asc())).all()
    return [_user_to_out(u) for u in users]


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def admin_create_user(
    payload: AdminCreateUserRequest,
    request: Request,
    admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> UserOut:
    """Create a client, worker, or admin account."""
    normalized_email = payload.email.strip().lower()
    if db.scalar(select(User).where(User.email == normalized_email)) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email address is already in use.",
        )

    role = db.scalar(select(Role).where(Role.name == payload.role))
    if role is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown role '{payload.role}'.",
        )

    user = User(
        role_id=role.id,
        full_name=payload.full_name.strip(),
        email=normalized_email,
        employee_code=payload.employee_code.strip() if payload.employee_code else None,
        department=payload.department.strip() if payload.department else None,
        password_hash=hash_password(payload.password),
        is_active=True,
    )
    db.add(user)
    db.flush()

    record_audit_log(
        db,
        actor=admin_user,
        action="USER_CREATE",
        entity_type="user",
        entity_id=user.id,
        reason=f"Administrator created {payload.role} user account",
        details={"email": user.email, "role": payload.role},
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(user)
    return _user_to_out(user)


@router.patch("/users/{user_id}/status", response_model=UserOut)
def update_user_status(
    user_id: int,
    payload: UserStatusUpdateRequest,
    request: Request,
    admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> UserOut:
    """Activate or deactivate a client or worker account with audit logging."""
    if user_id == admin_user.id and not payload.is_active:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You cannot deactivate your own active administrator session.",
        )

    target = db.scalar(select(User).where(User.id == user_id))
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    previous_status = target.is_active
    target.is_active = payload.is_active

    record_audit_log(
        db,
        actor=admin_user,
        action="USER_STATUS_CHANGE",
        entity_type="user",
        entity_id=target.id,
        reason=payload.reason,
        details={"previous_is_active": previous_status, "new_is_active": payload.is_active},
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(target)
    return _user_to_out(target)
