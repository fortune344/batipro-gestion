from decimal import Decimal
import uuid
from datetime import date, datetime
from gestion.models import AuditLog


def _serialize(val):
    if val is None or isinstance(val, (bool, int, str)):
        return val
    if isinstance(val, Decimal):
        return str(val)
    if isinstance(val, (uuid.UUID,)):
        return str(val)
    if isinstance(val, (datetime, date)):
        return val.isoformat()
    if isinstance(val, dict):
        return {str(k): _serialize(v) for k, v in val.items()}
    if isinstance(val, (list, tuple)):
        return [_serialize(v) for v in val]
    return str(val)


def get_client_ip(request) -> str | None:
    if request is None:
        return None
    xff = request.META.get("HTTP_X_FORWARDED_FOR")
    if xff:
        return xff.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


def log_audit(
    user,
    action: str,
    entity_type: str,
    entity_id,
    old_values: dict | None = None,
    new_values: dict | None = None,
    ip_address: str | None = None,
) -> AuditLog:
    role_str = user.role_code if user and getattr(user, "role_id", None) else "SYSTEM"
    return AuditLog.objects.create(
        user=user if user and getattr(user, "pk", None) else None,
        user_role=role_str,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id),
        old_values=_serialize(old_values) if old_values is not None else None,
        new_values=_serialize(new_values) if new_values is not None else None,
        ip_address=ip_address,
    )
