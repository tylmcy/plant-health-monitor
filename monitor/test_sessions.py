"""验证登录 Cookie 属性和会话在轮换、注销、改密后的失效行为。"""

from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings


@override_settings(RATE_LIMIT_ENABLED=False)
class SessionHardeningTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("session-user", password="Garden123")

    def login(self, client=None):
        current = client or self.client
        response = current.post(
            "/api/account/login",
            {"name": "session-user", "password": "Garden123"},
        )
        self.assertEqual(response.status_code, 200)
        return response

    @override_settings(SESSION_COOKIE_SECURE=True)
    def test_session_cookie_attributes(self):
        response = self.login()
        cookie = response.cookies["sessionid"]
        self.assertTrue(cookie["httponly"])
        self.assertTrue(cookie["secure"])
        self.assertEqual(cookie["samesite"].lower(), "lax")

    def test_login_rotates_session_key(self):
        self.login()
        first = self.client.cookies["sessionid"].value
        self.login()
        second = self.client.cookies["sessionid"].value
        self.assertNotEqual(first, second)
        stale = Client()
        stale.cookies["sessionid"] = first
        self.assertIsNone(stale.get("/api/session").json()["user"])

    def test_logout_invalidates_session(self):
        self.login()
        cookie = self.client.cookies["sessionid"].value
        self.assertEqual(self.client.post("/api/account/logout").status_code, 200)
        self.assertIsNone(self.client.get("/api/session").json()["user"])
        stale = Client()
        stale.cookies["sessionid"] = cookie
        self.assertIsNone(stale.get("/api/session").json()["user"])

    def test_password_change_invalidates_other_sessions(self):
        first = Client()
        second = Client()
        self.login(first)
        self.login(second)
        response = first.post(
            "/api/account/profile",
            {"old": "Garden123", "password": "Garden456"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIsNotNone(first.get("/api/session").json()["user"])
        self.assertIsNone(second.get("/api/session").json()["user"])
        self.assertEqual(second.get("/api/plants").status_code, 401)
