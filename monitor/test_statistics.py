from django.test import override_settings

"""核对平台统计的自然日边界、跨账号权限和分页计数。"""

from datetime import date, datetime, timedelta

from django.contrib.auth.models import Permission, User
from django.test import TestCase
from django.utils import timezone

from .models import Alert, Observation, Plant
from .testhelpers import staff_session


@override_settings(RATE_LIMIT_ENABLED=False)
class StatisticsTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user("platform", is_staff=True)
        self.staff.user_permissions.add(
            *Permission.objects.filter(codename__in=["view_plant", "view_user"])
        )
        staff_session(self.client, self.staff)
        self.day = date(2026, 10, 1)

    def test_midnight_and_event_permissions(self):
        """只读统计角色可看总数，授权后仅返回区间内首次触发的事件。"""
        midnight = timezone.make_aware(datetime(2026, 10, 1))
        for minute in (-1, 0, 1439, 1440):
            plant = Plant.objects.create(
                owner=self.staff, name=str(minute), due=self.day
            )
            shot = Observation.objects.create(
                plant=plant,
                taken=midnight + timedelta(minutes=minute),
                level="关注",
                score=70,
            )
            Alert.objects.create(plant=plant, start=shot, last=shot)
        query = {"start": self.day, "end": self.day}
        self.assertEqual(self.client.get("/api/stats", query).json()["events"], 2)
        query["detail"] = "events"
        self.assertEqual(self.client.get("/api/stats", query).status_code, 403)
        self.staff.user_permissions.add(Permission.objects.get(codename="view_alert"))
        data = self.client.get("/api/stats", query).json()
        self.assertEqual([r["plant__name"] for r in data["rows"]], ["1439", "0"])
        self.assertEqual(data["plants"], 4)
        self.assertEqual(
            self.client.get("/api/stats", {**query, "start": "2026-10-02"}).status_code,
            400,
        )

    def test_level_pages_and_rebaseline(self):
        """稳定分页避免同名植物重复；重设基线后归入待评估。"""
        Plant.objects.bulk_create(
            [Plant(owner=self.staff, name="绿萝", due=self.day) for _ in range(21)]
        )
        plant = Plant.objects.first()
        now = timezone.now()
        base = Observation.objects.create(
            plant=plant, taken=now - timedelta(days=2), is_base=True
        )
        Observation.objects.create(
            plant=plant,
            taken=now - timedelta(days=1),
            baseline=base,
            level="严重",
            score=45,
        )
        query = {"detail": "plants", "level": "严重"}
        self.assertEqual(
            self.client.get("/api/stats", query).json()["rows"][0]["id"], plant.pk
        )
        Observation.objects.create(plant=plant, taken=now, is_base=True)
        query["level"] = "待评估"
        first = self.client.get("/api/stats", query).json()
        second = self.client.get("/api/stats", {**query, "page": 2}).json()
        self.assertEqual(first["levels"], {"待评估": 21})
        self.assertEqual(len(first["rows"]), 20)
        self.assertEqual(len(second["rows"]), 1)
        self.assertNotIn(second["rows"][0]["id"], [row["id"] for row in first["rows"]])
