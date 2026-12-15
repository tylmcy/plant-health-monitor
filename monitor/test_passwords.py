from django.test import override_settings

"""注册和改密的 API 边界，包含直接提交及已有密码兼容性。"""

from django.contrib.auth.models import User
from django.test import TestCase


@override_settings(RATE_LIMIT_ENABLED=False)
class PasswordBoundaryTests(TestCase):
    def test_registration_length_boundaries(self):
        for length in (7, 8, 12, 13):
            with self.subTest(length=length):
                # 字母和数字组合用于单独核对长度边界。
                value = "Aa" + "x" * (length - 2)
                name = f"plant-{length}"
                response = self.client.post(
                    "/api/account/register", {"name": name, "password": value}
                )
                valid = 8 <= length <= 12
                self.assertEqual(response.status_code, 200 if valid else 400)
                self.assertEqual(User.objects.filter(username=name).exists(), valid)
                self.client.logout()

    def test_password_change_length_boundaries(self):
        for length in (7, 8, 12, 13):
            with self.subTest(length=length):
                original = "Original-garden!"
                user = User.objects.create_user(f"owner-{length}", password=original)
                self.client.force_login(user)
                value = "Aa" + "y" * (length - 2)
                response = self.client.post(
                    "/api/account/profile", {"old": original, "password": value}
                )
                valid = 8 <= length <= 12
                self.assertEqual(response.status_code, 200 if valid else 400)
                user.refresh_from_db()
                self.assertTrue(user.check_password(value if valid else original))

    def test_legacy_password_still_authenticates(self):
        value = "a-long-legacy-password-" * 4
        User.objects.create_user("legacy", password=value)
        response = self.client.post(
            "/api/account/login", {"name": "legacy", "password": value}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            self.client.get("/api/session").json()["user"]["name"], "legacy"
        )

    def test_format_only(self):
        """常见、全字母及与用户名一致的密码允许；空白、符号与纯数字拒绝。"""
        for name, value, valid in (
            ("password", "password", True),
            ("abcdefgh", "abcdefgh", True),
            ("digits", "12345678", False),
            ("symbol", "pass-wd1", False),
            ("space", "pass wd1", False),
            ("emoji", "garden12🍃", False),
        ):
            with self.subTest(value=value):
                result = self.client.post(
                    "/api/account/register", {"name": name, "password": value}
                )
                self.assertEqual(result.status_code, 200 if valid else 400)

    def test_shared_name_and_password(self):
        """即使名字和密码均相同，两次注册及再次登录仍指向不同的档案拥有者。"""
        endpoint = "/api/account/"
        credentials = {"name": "小叶", "password": "password"}
        accounts = []
        for _ in range(2):
            self.assertEqual(
                self.client.post(endpoint + "register", credentials).status_code, 200
            )
            data = self.client.get("/api/session").json()["user"]
            self.assertEqual(data["name"], "小叶")
            accounts.append((data["login_name"], self.client.session["_auth_user_id"]))
            self.client.post(endpoint + "logout")
        self.assertNotEqual(accounts[0][0], accounts[1][0])
        self.assertNotEqual(accounts[0][1], accounts[1][1])
        for handle, pk in accounts:
            self.assertEqual(
                self.client.post(
                    endpoint + "login", {**credentials, "name": handle}
                ).status_code,
                200,
            )
            self.assertEqual(self.client.session["_auth_user_id"], pk)
            self.client.post(endpoint + "logout")
