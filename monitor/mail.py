"""邮箱验证、可选投递与站内消息独立，关闭邮件不影响监测。"""

import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.core.mail import send_mail
from django.core.validators import validate_email
from django.db import transaction
from django.utils import timezone

from .models import MailPreference


@transaction.atomic
def configure(user, operation, code):
    """验证码限时、限次并与当前邮箱绑定，邮箱变更自动失效。"""
    pref, _ = MailPreference.objects.get_or_create(user=user)
    if operation == "disable":
        pref.delete()
        return "邮件已关闭。"
    validate_email(user.email)
    if operation == "request":
        if not settings.EMAIL_HOST:
            raise ValueError("尚未配置 SMTP，可以继续使用站内提醒。")
        if pref.issued and timezone.now() - pref.issued < timedelta(minutes=2):
            raise ValueError("验证邮件已发出，请稍后再试。")
        otp = f"{secrets.randbelow(1000000):06d}"
        pref.email = user.email
        pref.verified = False
        pref.code = make_password(otp)
        pref.issued = timezone.now()
        pref.attempts = 0
        try:
            send_mail(
                "植序 · 验证邮箱", f"验证码为 {otp}，十分钟内有效。", None, [user.email]
            )
        except (OSError, RuntimeError) as exc:
            raise ValueError("验证邮件发送失败，请检查邮件配置。") from exc
        pref.save()
        return "验证码已发送，有效期十分钟。"
    if not (
        operation == "confirm"
        and pref.email == user.email
        and pref.code
        and pref.issued
        and timezone.now() - pref.issued < timedelta(minutes=10)
        and pref.attempts < 5
    ):
        raise ValueError("请重新获取验证码。")
    pref.attempts += 1
    pref.verified = check_password(code, pref.code)
    if pref.verified:
        pref.code = ""
        pref.issued = timezone.now()
    pref.save()
    return "邮件提醒已启用。" if pref.verified else "验证码有误。"
