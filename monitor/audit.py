"""只追加审计事件的写入、脱敏与失败事务补偿。"""

from __future__ import annotations

import logging

from .models import AuditEvent
from .ratelimit import client_ip

logger = logging.getLogger(__name__)

_SENSITIVE_PARTS = (
    "password",
    "passwd",
    "secret",
    "token",
    "code",
    "recovery",
    "image",
    "photo",
    "content",
    "digest",
    "original",
    "overlay",
)


def _mask(value, key="", depth=0):
    """递归遮蔽敏感键并限制详情体积，避免把凭据或影像写进审计。"""
    if key and any(part in str(key).lower() for part in _SENSITIVE_PARTS):
        return "***"
    if depth > 4:
        return "***"
    if isinstance(value, dict):
        return {str(k): _mask(v, str(k), depth + 1) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_mask(item, key, depth + 1) for item in list(value)[:50]]
    if isinstance(value, str):
        if value.startswith("data:image"):
            return "***"
        return value[:500]
    return value


def sanitize_detail(detail):
    if not isinstance(detail, dict):
        return {"value": _mask(detail)}
    return _mask(detail)


def _target_parts(target):
    if target is None:
        return "", "", ""
    label = ""
    get_username = getattr(target, "get_username", None)
    if callable(get_username):
        label = get_username()
    if not label:
        label = getattr(target, "name", "") or getattr(target, "title", "")
    if not label and getattr(target, "pk", None):
        label = f"{target._meta.verbose_name} #{target.pk}"
    return target._meta.model_name, str(target.pk), str(label)[:200]


def record_audit(
    action,
    *,
    actor=None,
    target=None,
    target_type="",
    target_id="",
    target_label="",
    result=AuditEvent.Result.SUCCESS,
    request=None,
    source_ip="",
    detail=None,
):
    """写入一条审计事件；调用方在业务事务内调用时会随业务一起提交。"""
    if target is not None:
        default_type, default_id, default_label = _target_parts(target)
        target_type = target_type or default_type
        target_id = target_id or default_id
        target_label = target_label or default_label
    if not source_ip and request is not None:
        source_ip = client_ip(request)
    actor_id = getattr(actor, "pk", None) if actor is not None else None
    actor_label = actor.get_username() if actor_id else "anonymous"
    return AuditEvent.objects.create(
        actor_id=actor_id,
        actor_label=actor_label[:150],
        action=str(action),
        target_type=target_type[:40],
        target_id=str(target_id)[:128],
        target_label=(target_label or "")[:200],
        source_ip=(source_ip or "")[:64],
        result=str(result),
        detail=sanitize_detail(detail or {}),
    )


def attach_audit(exc, action, **kwargs):
    """把失败事件挂到异常上，等事务回滚后再由端点写入，避免被一起回滚。"""
    exc.audit_event = {"action": action, **kwargs}
    return exc


def record_pending(request, exc):
    pending = getattr(exc, "audit_event", None)
    if not pending:
        return
    try:
        record_audit(request=request, **pending)
    except Exception:  # pragma: no cover - 审计失败不能掩盖原始业务错误
        logger.exception("审计事件写入失败")
