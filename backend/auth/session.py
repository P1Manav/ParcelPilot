"""
Mocked session middleware.
Reads X-Session-Role and X-Session-Account headers.
In production this would be replaced by real JWT validation.
"""
from fastapi import Header, HTTPException
from backend.models.schemas import SessionContext, UserRole
import uuid


async def get_session(
    x_session_role: str = Header(default="customer"),
    x_session_account: str = Header(default=""),
    x_session_user: str = Header(default=""),
    x_session_id: str = Header(default=""),
) -> SessionContext:
    """
    Parse mocked session from request headers.
    
    For customer role, account_id is mandatory — we reject requests
    where a customer has no account_id scoped to avoid accidental
    cross-account access.
    """
    try:
        role = UserRole(x_session_role.lower())
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid role '{x_session_role}'. Must be one of: customer, ops_agent, ops_admin",
        )

    account_id = x_session_account or None

    if role == UserRole.CUSTOMER and not account_id:
        raise HTTPException(
            status_code=400,
            detail="Customer sessions must include X-Session-Account header",
        )

    session_id = x_session_id or str(uuid.uuid4())

    return SessionContext(
        role=role,
        account_id=account_id,
        user_id=x_session_user or f"{role}-user",
        session_id=session_id,
    )


def require_ops(session: SessionContext, min_role: UserRole = UserRole.OPS_AGENT) -> None:
    """Raise 403 if session role is not at least the required level."""
    role_order = [UserRole.CUSTOMER, UserRole.OPS_AGENT, UserRole.OPS_ADMIN]
    if role_order.index(session.role) < role_order.index(min_role):
        raise HTTPException(
            status_code=403,
            detail=f"Access denied. Requires role: {min_role.value}",
        )
