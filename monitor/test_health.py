"""就绪探针故障必须返回非成功状态。"""

from unittest.mock import patch

from django.db import DatabaseError
from django.test import TestCase, override_settings


@override_settings(RATE_LIMIT_ENABLED=False)
class HealthTests(TestCase):
    def test_database_failure(self):
        self.assertEqual(self.client.get("/health/ready").status_code, 200)
        with patch(
            "django.db.backends.utils.CursorWrapper.execute", side_effect=DatabaseError
        ):
            self.assertEqual(self.client.get("/health/ready").status_code, 503)
