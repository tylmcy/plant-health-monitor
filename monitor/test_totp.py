"""管理员 TOTP 绑定、验证、恢复码与入口边界。"""

from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings
from django_otp.plugins.otp_totp.models import TOTPDevice

from .models import RecoveryCode
from .testhelpers import totp_code


@override_settings(RATE_LIMIT_ENABLED=False)
class TotpTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("admin", password="Garden123")
        self.owner = User.objects.create_user("owner", password="Garden123")
        self.client = Client()

    def login(self, name="admin", password="Garden123"):
        return self.client.post(
            "/api/account/login", {"name": name, "password": password}
        )

    def test_first_bind_requires_code_and_issues_recovery_codes(self):
        """密码通过不发会话；验证器绑定后一次性显示并只存哈希恢复码。"""
        self.assertEqual(self.client.get("/api/session").json()["user"], None)
        response = self.login()
        self.assertEqual(response.status_code, 200)
        info = response.json()["totp"]
        self.assertEqual(info["stage"], "setup")
        self.assertTrue(info["secret"])
        self.assertTrue(info["uri"].startswith("otpauth://totp/"))
        self.assertTrue(info["qr"].startswith("data:image/png;base64,"))
        self.assertEqual(self.client.get("/api/session").json()["user"], None)
        self.assertEqual(self.client.get("/api/management/shots").status_code, 401)
        device = TOTPDevice.objects.get(user=self.admin, confirmed=False)
        wrong = "000000" if totp_code(device) != "000000" else "111111"
        self.assertEqual(
            self.client.post("/api/account/totp", {"code": wrong}).status_code, 400
        )
        response = self.client.post("/api/account/totp", {"code": totp_code(device)})
        self.assertEqual(response.status_code, 200)
        codes = response.json()["recovery_codes"]
        self.assertEqual(len(codes), 10)
        device.refresh_from_db()
        self.assertTrue(device.confirmed)
        self.assertEqual(RecoveryCode.objects.filter(user=self.admin).count(), 10)
        for code in codes:
            normalized = code.replace("-", "")
            self.assertFalse(
                RecoveryCode.objects.filter(
                    user=self.admin, code_hash=normalized
                ).exists()
            )
        self.assertEqual(self.client.get("/api/session").json()["user"]["staff"], True)
        self.assertEqual(self.client.get("/api/management/shots").status_code, 200)

    def test_recovery_code_is_one_time(self):
        """恢复码去掉连字符/大小写仍可使用，使用一次后立即失效。"""
        response = self.login()
        device = TOTPDevice.objects.get(user=self.admin, confirmed=False)
        response = self.client.post("/api/account/totp", {"code": totp_code(device)})
        codes = response.json()["recovery_codes"]
        self.client.post("/api/account/logout")
        response = self.login()
        self.assertEqual(response.json()["totp"]["stage"], "verify")
        response = self.client.post(
            "/api/account/totp", {"code": codes[0].replace("-", "").lower()}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get("/api/session").json()["user"]["staff"], True)
        self.assertEqual(RecoveryCode.objects.filter(user=self.admin, used=True).count(), 1)
        self.client.post("/api/account/logout")
        self.login()
        self.assertEqual(
            self.client.post("/api/account/totp", {"code": codes[0]}).status_code, 400
        )

    def test_totp_rejects_wrong_and_replayed_code(self):
        """错误验证码不登录；同一验证码不能在后续挑战中重放。"""
        device = TOTPDevice.objects.create(
            user=self.admin, name="默认验证器", confirmed=True
        )
        response = self.login()
        self.assertEqual(response.json()["totp"]["stage"], "verify")
        code = totp_code(device)
        wrong = "000000" if code != "000000" else "111111"
        self.assertEqual(
            self.client.post("/api/account/totp", {"code": wrong}).status_code, 400
        )
        self.assertEqual(self.client.get("/api/session").json()["user"], None)
        self.assertEqual(
            self.client.post("/api/account/totp", {"code": code}).status_code, 200
        )
        self.client.post("/api/account/logout")
        self.login()
        self.assertEqual(
            self.client.post("/api/account/totp", {"code": code}).status_code, 400
        )

    def test_five_failures_end_challenge(self):
        """连续错误达到上限后，当前挑战作废，需要重新输入密码。"""
        TOTPDevice.objects.create(user=self.admin, name="默认验证器", confirmed=True)
        self.login()
        for _ in range(5):
            self.assertEqual(
                self.client.post("/api/account/totp", {"code": "000000"}).status_code,
                400,
            )
        self.assertEqual(
            self.client.post("/api/account/totp", {"code": "000000"}).status_code, 400
        )
        self.assertEqual(self.client.get("/api/session").json()["user"], None)

    def test_unbound_staff_cannot_reach_management_or_admin(self):
        """有 staff 会话但没有 TOTP 标记时，管理 API、统计和后台均拒绝。"""
        self.client.force_login(self.admin)
        self.assertIsNone(self.client.get("/api/session").json()["user"])
        self.assertEqual(self.client.get("/api/management/shots").status_code, 403)
        self.assertEqual(self.client.get("/api/stats").status_code, 403)
        response = self.client.get("/admin/")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, "/")

    def test_normal_user_login_and_access_boundary(self):
        """普通账号不触发 TOTP，也不能访问管理 API 和统计。"""
        response = self.login("owner", "Garden123")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("totp", response.json())
        self.assertEqual(self.client.get("/api/session").json()["user"]["staff"], False)
        self.assertEqual(self.client.get("/api/stats").status_code, 403)
        self.assertEqual(self.client.get("/api/management/shots").status_code, 403)

    def test_disabled_admin_session_stops_working(self):
        """管理员被停用后，已建立的验证会话也立即失效。"""
        device = TOTPDevice.objects.create(
            user=self.admin, name="默认验证器", confirmed=True
        )
        self.login()
        self.assertEqual(
            self.client.post("/api/account/totp", {"code": totp_code(device)}).status_code,
            200,
        )
        self.admin.is_active = False
        self.admin.save(update_fields=["is_active"])
        self.assertEqual(self.client.get("/api/plants").status_code, 401)
        self.assertIsNone(self.client.get("/api/session").json()["user"])
