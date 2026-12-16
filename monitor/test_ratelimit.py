"""使用隔离共享库验证真实入口的频率与角色限制。"""

import os
from concurrent.futures import ProcessPoolExecutor
from unittest.mock import patch

import redis

from django.contrib.auth.models import Permission, User
from django.test import SimpleTestCase, TestCase, override_settings
from django_otp.plugins.otp_totp.models import TOTPDevice

from .ratelimit import RateLimitUnavailable, client_ip, consume

REDIS_TEST_URL = os.getenv("GARDEN_TEST_REDIS_URL", "redis://127.0.0.1:6379/15")


class BucketTests(SimpleTestCase):
    def setUp(self):
        self.redis = redis.Redis.from_url(REDIS_TEST_URL, decode_responses=True)
        self.redis.flushdb()
        self.addCleanup(self.redis.close)

    def test_refill_and_atomic_multibucket(self):
        self.assertEqual(consume(REDIS_TEST_URL, [("a", 1, 10)], 100), 0)
        self.assertEqual(
            consume(REDIS_TEST_URL, [("b", 1, 10), ("a", 1, 10)], 100), 10
        )
        self.assertEqual(consume(REDIS_TEST_URL, [("b", 1, 10)], 100), 0)
        self.assertEqual(consume(REDIS_TEST_URL, [("a", 1, 10)], 109), 1)
        self.assertEqual(consume(REDIS_TEST_URL, [("a", 1, 10)], 110), 0)

    def test_shared_processes(self):
        with ProcessPoolExecutor(max_workers=2) as pool:
            waits = list(
                pool.map(
                    consume,
                    [REDIS_TEST_URL] * 10,
                    [[("shared", 5, 300)]] * 10,
                    [1000] * 10,
                )
            )
        self.assertEqual(waits.count(0), 5)


class SecurityEntryTests(TestCase):
    def setUp(self):
        self.redis = redis.Redis.from_url(REDIS_TEST_URL, decode_responses=True)
        self.redis.flushdb()
        self.addCleanup(self.redis.close)
        config = override_settings(
            RATE_LIMIT_ENABLED=True,
            REDIS_URL=REDIS_TEST_URL,
            RATE_TRUSTED_PROXIES=[],
        )
        config.enable()
        self.addCleanup(config.disable)
        self.owner = User.objects.create_user("reader", password="Garden123")

    def test_login_attempts_spoofing_and_recovery(self):
        """更换伪造转发头不会获得新额度，冷却后正确密码可恢复。"""
        with patch("monitor.ratelimit.time.time", return_value=1000):
            for i in range(4):
                result = self.client.post(
                    "/api/account/login",
                    {"name": "reader", "password": "bad"},
                    HTTP_X_FORWARDED_FOR=f"192.0.2.{i}",
                )
                self.assertEqual(result.status_code, 400)
            result = self.client.post(
                "/api/account/login",
                {"name": "reader", "password": "bad"},
                HTTP_X_FORWARDED_FOR="192.0.2.4",
            )
            self.assertEqual(result.status_code, 429)
            self.assertEqual(result.headers["Retry-After"], "30")
            with patch("monitor.views.authenticate") as authenticate:
                result = self.client.post(
                    "/api/account/login", {"name": "reader", "password": "Garden123"}
                )
                self.assertEqual(result.status_code, 429)
                self.assertEqual(result.headers["Retry-After"], "30")
                authenticate.assert_not_called()
        with patch("monitor.ratelimit.time.time", return_value=1029):
            result = self.client.post(
                "/api/account/login", {"name": "reader", "password": "Garden123"}
            )
            self.assertEqual(result.status_code, 429)
            self.assertEqual(result.headers["Retry-After"], "1")
        with patch("monitor.ratelimit.time.time", return_value=1030):
            self.assertEqual(
                self.client.post(
                    "/api/account/login", {"name": "reader", "password": "Garden123"}
                ).status_code,
                200,
            )

    def test_totp_ip_bucket(self):
        """TOTP 接口独立按 IP 限额，达到上限后返回恢复时间。"""
        staff = User.objects.create_user(
            "totp-admin", password="Garden123", is_staff=True
        )
        TOTPDevice.objects.create(user=staff, name="默认验证器", confirmed=True)
        with patch("monitor.ratelimit.time.time", return_value=1000):
            result = self.client.post(
                "/api/account/login",
                {"name": "totp-admin", "password": "Garden123"},
            )
            self.assertEqual(result.status_code, 200)
            for _ in range(10):
                result = self.client.post("/api/account/totp", {"code": "000000"})
                self.assertEqual(result.status_code, 400)
            result = self.client.post("/api/account/totp", {"code": "000000"})
            self.assertEqual(result.status_code, 429)
            self.assertEqual(result.headers["Retry-After"], "30")

    def test_login_backoff_grows_to_fifteen_minutes(self):
        """失败退避从 30 秒逐级增长，最高 15 分钟。"""
        with patch("monitor.ratelimit.time.time", return_value=1000):
            for _ in range(4):
                self.assertEqual(
                    self.client.post(
                        "/api/account/login",
                        {"name": "reader", "password": "bad"},
                    ).status_code,
                    400,
                )
            self.assertEqual(
                self.client.post(
                    "/api/account/login",
                    {"name": "reader", "password": "bad"},
                ).headers["Retry-After"],
                "30",
            )
        for current, expected in (
            (1030, "60"),
            (1090, "120"),
            (1210, "240"),
            (1450, "480"),
            (1930, "900"),
        ):
            with patch("monitor.ratelimit.time.time", return_value=current):
                result = self.client.post(
                    "/api/account/login",
                    {"name": "reader", "password": "bad"},
                )
                self.assertEqual(result.status_code, 429)
                self.assertEqual(result.headers["Retry-After"], expected)

    def test_same_account_two_ips_and_account_bucket(self):
        """换 IP 可绕开单个组合锁，但账号慢速桶最终会阻止继续撞库。"""
        with patch("monitor.ratelimit.time.time", return_value=1000):
            for _ in range(4):
                result = self.client.post(
                    "/api/account/login",
                    {"name": "reader", "password": "bad"},
                    REMOTE_ADDR="192.0.2.10",
                )
                self.assertEqual(result.status_code, 400)
            result = self.client.post(
                "/api/account/login",
                {"name": "reader", "password": "bad"},
                REMOTE_ADDR="192.0.2.10",
            )
            self.assertEqual(result.status_code, 429)
            for _ in range(4):
                result = self.client.post(
                    "/api/account/login",
                    {"name": "reader", "password": "bad"},
                    REMOTE_ADDR="192.0.2.11",
                )
                self.assertEqual(result.status_code, 400)
            result = self.client.post(
                "/api/account/login",
                {"name": "reader", "password": "bad"},
                REMOTE_ADDR="192.0.2.11",
            )
            self.assertEqual(result.status_code, 429)
            with patch("monitor.views.authenticate") as authenticate:
                result = self.client.post(
                    "/api/account/login",
                    {"name": "reader", "password": "Garden123"},
                    REMOTE_ADDR="192.0.2.12",
                )
                self.assertEqual(result.status_code, 429)
                self.assertEqual(result.headers["Retry-After"], "360")
                authenticate.assert_not_called()
        with patch("monitor.ratelimit.time.time", return_value=1361):
            self.assertEqual(
                self.client.post(
                    "/api/account/login",
                    {"name": "reader", "password": "Garden123"},
                    REMOTE_ADDR="192.0.2.12",
                ).status_code,
                200,
            )

    def test_same_ip_different_accounts_are_independent(self):
        """同 IP 的另一个账号不共享组合锁，仍可正常登录。"""
        User.objects.create_user("other", password="Garden123")
        with patch("monitor.ratelimit.time.time", return_value=1000):
            for _ in range(4):
                self.assertEqual(
                    self.client.post(
                        "/api/account/login",
                        {"name": "reader", "password": "bad"},
                        REMOTE_ADDR="192.0.2.20",
                    ).status_code,
                    400,
                )
            self.assertEqual(
                self.client.post(
                    "/api/account/login",
                    {"name": "reader", "password": "bad"},
                    REMOTE_ADDR="192.0.2.20",
                ).status_code,
                429,
            )
            self.assertEqual(
                self.client.post(
                    "/api/account/login",
                    {"name": "other", "password": "Garden123"},
                    REMOTE_ADDR="192.0.2.20",
                ).status_code,
                200,
            )

    def test_success_clears_failure_and_buckets(self):
        """成功登录清零后，可重新获得完整的 5 次失败额度。"""
        with patch("monitor.ratelimit.time.time", return_value=1000):
            for _ in range(4):
                self.assertEqual(
                    self.client.post(
                        "/api/account/login",
                        {"name": "reader", "password": "bad"},
                    ).status_code,
                    400,
                )
            self.assertEqual(
                self.client.post(
                    "/api/account/login",
                    {"name": "reader", "password": "Garden123"},
                ).status_code,
                200,
            )
            self.assertEqual(self.client.post("/api/account/logout").status_code, 200)
            for _ in range(4):
                self.assertEqual(
                    self.client.post(
                        "/api/account/login",
                        {"name": "reader", "password": "bad"},
                    ).status_code,
                    400,
                )
            self.assertEqual(
                self.client.post(
                    "/api/account/login",
                    {"name": "reader", "password": "bad"},
                ).status_code,
                429,
            )

    def test_global_reads_and_independent_ips(self):
        with (
            override_settings(RATE_LIMIT_POLICIES={"global": (2, 60)}),
            patch("monitor.ratelimit.time.time", return_value=100),
        ):
            self.assertEqual(self.client.get("/api/session").status_code, 200)
            self.assertEqual(self.client.get("/missing").status_code, 404)
            self.assertEqual(self.client.get("/api/session").status_code, 429)
            self.assertEqual(
                self.client.get("/api/session", REMOTE_ADDR="192.0.2.2").status_code,
                200,
            )

    def test_trusted_proxy_and_ipv6(self):
        from django.test import RequestFactory

        request = RequestFactory().get(
            "/", REMOTE_ADDR="127.0.0.1", HTTP_X_FORWARDED_FOR="192.0.2.7, 2001:db8::1"
        )
        self.assertEqual(client_ip(request), "127.0.0.1")
        with override_settings(RATE_TRUSTED_PROXIES=["127.0.0.1/32"]):
            self.assertEqual(client_ip(request), "2001:db8::1")

    def test_store_failure_blocks_writes(self):
        with patch("monitor.ratelimit.consume", side_effect=RateLimitUnavailable):
            result = self.client.post("/api/account/login")
            self.assertEqual(result.status_code, 503)
            self.assertEqual(result.headers["Retry-After"], "5")
            self.assertEqual(self.client.get("/api/session").status_code, 200)

    def test_redis_unavailable_blocks_writes_and_recovers(self):
        with override_settings(REDIS_URL="redis://127.0.0.1:1/15"):
            result = self.client.post(
                "/api/account/login", {"name": "reader", "password": "Garden123"}
            )
            self.assertEqual(result.status_code, 503)
            self.assertEqual(result.headers["Retry-After"], "5")
            self.assertEqual(self.client.get("/api/session").status_code, 200)
        self.redis.flushdb()
        result = self.client.post(
            "/api/account/login", {"name": "reader", "password": "Garden123"}
        )
        self.assertEqual(result.status_code, 200)

    def test_role_forgery_and_disabled_session(self):
        self.client.force_login(self.owner)
        self.assertEqual(
            self.client.get("/api/management/users", HTTP_X_ROLE="admin").status_code,
            403,
        )
        self.owner.user_permissions.add(Permission.objects.get(codename="view_user"))
        self.assertEqual(self.client.get("/api/management/users").status_code, 403)
        self.owner.is_active = False
        self.owner.save()
        self.assertEqual(self.client.get("/api/plants").status_code, 401)

    def test_register_cannot_grant_staff(self):
        result = self.client.post(
            "/api/account/register",
            {
                "name": "new",
                "password": "Garden123",
                "is_staff": "true",
                "is_superuser": "true",
            },
        )
        self.assertEqual(result.status_code, 200)
        account = User.objects.get(username="new")
        self.assertFalse(account.is_staff or account.is_superuser)
