"""测试专用的管理会话与 TOTP 辅助。"""

from django_otp.oath import TOTP


def staff_session(client, user):
    """force_login 后补齐 TOTP 会话标记，用于不测登录流程的管理用例。"""
    client.force_login(user)
    session = client.session
    session["otp_verified"] = True
    session.save()


def totp_code(device):
    return f"{TOTP(device.bin_key, device.step, device.t0, device.digits, device.drift).token():06d}"
