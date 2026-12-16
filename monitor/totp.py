"""管理员 TOTP 挑战、恢复码与后台入口保护。"""

from __future__ import annotations

import base64
import io
import re
import secrets
import time

import qrcode
from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.auth import login
from django.db import transaction
from django.http import HttpResponseRedirect
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.utils.http import urlencode
from django_otp.plugins.otp_totp.models import TOTPDevice

from .audit import attach_audit, record_audit
from .models import RecoveryCode

CHALLENGE_KEY = "totp_challenge"
CHALLENGE_TTL = 300
CHALLENGE_ATTEMPTS = 5
RECOVERY_CODE_COUNT = 10
_TOTP = re.compile(r"\d{6}")
_HYPHENS = re.compile(r"[\s-]+")


def _hash_code(code):
    return salted_hmac("totp-recovery", code).hexdigest()


def _normalize(value):
    return _HYPHENS.sub("", value or "").upper()


def _clear(req):
    req.session.pop(CHALLENGE_KEY, None)


def _challenge(req):
    challenge = req.session.get(CHALLENGE_KEY)
    if not isinstance(challenge, dict):
        return None
    if int(challenge.get("expires", 0)) < int(time.time()):
        _clear(req)
        return None
    device = TOTPDevice.objects.filter(
        pk=challenge.get("device"), user_id=challenge.get("user")
    ).first()
    if device is None:
        _clear(req)
        return None
    return challenge, device


def _qr(uri):
    image = qrcode.make(uri)
    stream = io.BytesIO()
    image.save(stream, format="PNG")
    return "data:image/png;base64," + base64.b64encode(stream.getvalue()).decode()


def _audit(user, message):
    LogEntry.objects.log_actions(user.pk, [user], CHANGE, change_message=message)


def start_challenge(req, user):
    """密码通过后签发 TOTP 挑战，不在此阶段建立已认证会话。"""
    if not user.is_staff:
        return None
    _clear(req)
    device = TOTPDevice.objects.filter(user=user, confirmed=True).order_by("pk").first()
    stage = "verify"
    if device is None:
        device = (
            TOTPDevice.objects.filter(user=user, confirmed=False)
            .order_by("pk")
            .first()
        )
        if device is None:
            device = TOTPDevice.objects.create(
                user=user, name="默认验证器", confirmed=False
            )
        stage = "setup"
    req.session[CHALLENGE_KEY] = {
        "device": device.pk,
        "user": user.pk,
        "stage": stage,
        "expires": int(time.time()) + CHALLENGE_TTL,
        "attempts": 0,
    }
    info = {"stage": stage, "account": user.get_username()}
    if stage == "setup":
        secret = base64.b32encode(device.bin_key).decode("ascii").rstrip("=")
        uri = device.config_url
        info.update(secret=secret, uri=uri, qr=_qr(uri))
    return {"totp": info}


def _issue_recovery_codes(user):
    codes = []
    while len(codes) < RECOVERY_CODE_COUNT:
        raw = secrets.token_hex(8).upper()
        code_hash = _hash_code(raw)
        if RecoveryCode.objects.filter(code_hash=code_hash).exists():
            continue
        RecoveryCode.objects.create(user=user, code_hash=code_hash)
        codes.append("-".join(raw[i : i + 4] for i in range(0, len(raw), 4)))
    return codes


def _finish(req, user, method):
    _clear(req)
    login(req, user)
    req.session["otp_verified"] = True
    record_audit(
        "login_success",
        actor=user,
        target=user,
        request=req,
        detail={"method": method},
    )


def _fail(req, message, user=None):
    challenge = req.session.get(CHALLENGE_KEY)
    if isinstance(challenge, dict):
        attempts = int(challenge.get("attempts", 0)) + 1
        if attempts >= CHALLENGE_ATTEMPTS:
            _clear(req)
            message = "验证失败次数过多，请重新输入密码登录。"
        else:
            challenge["attempts"] = attempts
            req.session[CHALLENGE_KEY] = challenge
    error = ValueError(message)
    if user is not None:
        attach_audit(
            error,
            "totp_failure",
            actor=user,
            target=user,
            result="failure",
            detail={"reason": message},
        )
    raise error


@transaction.atomic
def verify_challenge(req, raw):
    """验证 TOTP 或一次性恢复码；成功后返回首次绑定时的恢复码明文。"""
    found = _challenge(req)
    if found is None:
        raise ValueError("验证已过期，请重新输入密码登录。")
    challenge, device = found
    user = device.user
    if not user.is_active or not user.is_staff:
        _clear(req)
        raise ValueError("该账号当前不可登录管理入口。")
    text = (raw or "").strip()
    if not text:
        raise ValueError("请输入验证码或恢复码。")

    if challenge.get("stage") == "setup":
        if not _TOTP.fullmatch(text):
            raise ValueError("请输入验证器显示的 6 位验证码。")
        if not device.verify_token(text):
            _fail(req, "验证码不正确。", user=user)
        with transaction.atomic():
            device.confirmed = True
            device.save(update_fields=["confirmed"])
            codes = _issue_recovery_codes(user)
            record_audit("totp_bind", actor=user, target=user, request=req)
            _audit(user, "管理员二次验证绑定。")
        _finish(req, user, "totp")
        return codes

    if _TOTP.fullmatch(text):
        if not device.verify_token(text):
            _fail(req, "验证码或恢复码不正确。", user=user)
        record_audit("totp_login", actor=user, target=user, request=req)
        _audit(user, "管理员二次验证登录。")
        _finish(req, user, "totp")
        return []

    normalized = _normalize(text)
    updated = RecoveryCode.objects.filter(
        user=user, code_hash=_hash_code(normalized), used=False
    ).update(used=True, used_at=timezone.now())
    if not updated:
        _fail(req, "验证码或恢复码不正确。", user=user)
    record_audit("totp_recovery", actor=user, target=user, request=req)
    _audit(user, "管理员二次验证使用恢复码。")
    _finish(req, user, "recovery")
    return []


def is_verified(req):
    return bool(req.user.is_authenticated and req.user.is_staff and req.session.get("otp_verified"))


class AdminOTPMiddleware:
    """拦住已登录但尚未通过 TOTP 的管理员直接访问 Django 后台。"""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path_info
        if (
            path.startswith("/admin/")
            and not path.startswith("/admin/login/")
            and request.user.is_authenticated
            and request.user.is_staff
            and not request.session.get("otp_verified")
        ):
            target = "/"
            if request.get_full_path() != "/admin/":
                target = "/?" + urlencode({"next": request.get_full_path()})
            return HttpResponseRedirect(target)
        return self.get_response(request)
