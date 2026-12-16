"""越权矩阵：按资源与 HTTP 方法验证归属，管理员仍需显式权限。"""

from datetime import timedelta

from django.contrib.auth.models import Permission, User
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from .models import Action, Alert, Notice, Observation, Photo, Plant
from .testhelpers import staff_session


def make_plant(owner, name="薄荷", offset=0):
    start = timezone.now() + timedelta(minutes=offset)
    plant = Plant.objects.create(
        owner=owner, name=name, due=timezone.localdate(), interval=7
    )
    base = Observation.objects.create(
        plant=plant,
        taken=start,
        is_base=True,
        digest=f"base-{plant.pk}",
        metrics={"yellow": 5, "brown": 1, "cover": 50},
    )
    shot = Observation.objects.create(
        plant=plant,
        taken=start + timedelta(minutes=1),
        baseline=base,
        digest=f"shot-{plant.pk}",
        score=72,
        level="关注",
        trend="观测不足",
        metrics={"yellow": 7, "brown": 2, "cover": 48},
        deductions={"yellow": 1, "brown": 1, "cover": 1},
    )
    Photo.objects.create(shot=base, original=b"base-original", mime="image/jpeg", overlay=b"base-overlay")
    Photo.objects.create(shot=shot, original=b"shot-original", mime="image/jpeg", overlay=b"shot-overlay")
    alert = Alert.objects.create(plant=plant, start=shot, last=shot)
    action = Action.objects.create(plant=plant, shot=shot, note="施肥")
    Notice.objects.create(plant=plant, key=f"test-{plant.pk}", text="提醒")
    return plant, base, shot, alert, action


@override_settings(RATE_LIMIT_ENABLED=False)
class AuthorizationMatrixTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("owner", password="Owner1234")
        self.other = User.objects.create_user("other", password="Other1234")
        self.stranger = User.objects.create_user("stranger", password="Stranger1234")
        self.owner_client = Client()
        self.other_client = Client()
        self.stranger_client = Client()
        self.owner_client.force_login(self.owner)
        self.other_client.force_login(self.other)
        self.stranger_client.force_login(self.stranger)
        self.plant, self.base, self.shot, self.alert, self.action = make_plant(
            self.owner, offset=0
        )
        self.other_plant, _, self.other_shot, self.other_alert, _ = make_plant(
            self.other, "另一株", offset=10
        )

    def assert_other_denied(self):
        client = self.other_client
        plant = self.plant
        shot = self.shot
        alert = self.alert
        base_url = f"/api/plants/{plant.pk}"
        requests = [
            ("get", base_url),
            ("post", base_url, {"name": "偷改", "interval": 7}),
            ("delete", base_url),
            ("get", base_url + "/trend"),
            ("post", base_url + "/observations", {"taken": timezone.now().isoformat()}),
            ("post", base_url + "/care/log", {"routine": "浇水", "taken": timezone.now().isoformat()}),
            ("post", base_url + "/care/reminder", {"until": timezone.localdate().isoformat()}),
            ("get", f"/api/images/{shot.pk}/original"),
            ("get", f"/api/images/{shot.pk}/overlay"),
            ("post", f"/api/alerts/{alert.pk}/actions", {"note": "越权处置"}),
        ]
        for method, url, *data in requests:
            kwargs = {"data": data[0]} if data else {}
            response = getattr(client, method)(url, **kwargs)
            self.assertEqual(response.status_code, 404, f"{method.upper()} {url}")
        self.assertFalse(Plant.objects.filter(pk=plant.pk, name="偷改").exists())
        self.assertTrue(Action.objects.filter(pk=self.action.pk, note="施肥").exists())
        self.assertFalse(Action.objects.filter(note="越权处置").exists())

        # 列表、聚合、收件箱也只看自己的数据，不因前端隐藏而放行。
        self.assertEqual(client.get("/api/plants").json()["plants"][0]["id"], self.other_plant.pk)
        self.assertEqual(client.get("/api/inbox").json()["messages"][0]["plant_id"], self.other_plant.pk)
        self.assertEqual(client.get("/api/stats").status_code, 403)

    def test_other_user_is_denied_on_every_existing_resource(self):
        self.assert_other_denied()
        self.owner_client.post("/api/alerts/%d/actions" % self.alert.pk, {"note": "正常处置"})
        self.assertEqual(self.owner_client.get(f"/api/images/{self.shot.pk}/original").content, b"shot-original")

    def test_method_not_allowed_cannot_bypass_owner_filter(self):
        client = self.other_client
        plant = self.plant
        shot = self.shot
        base_url = f"/api/plants/{plant.pk}"
        cases = [
            ("patch", base_url, 405),
            ("put", base_url, 405),
            ("patch", base_url + "/trend", 405),
            ("get", base_url + "/observations", 405),
            ("delete", base_url + "/observations", 405),
            ("patch", f"/api/images/{shot.pk}/original", 405),
            ("delete", f"/api/images/{shot.pk}/original", 405),
            ("patch", f"/api/alerts/{self.alert.pk}/actions", 405),
            ("get", f"/api/alerts/{self.alert.pk}/actions", 405),
        ]
        for method, url, status in cases:
            response = getattr(client, method)(url, data={})
            self.assertEqual(response.status_code, status, f"{method.upper()} {url}")

    def test_deleted_resources_return_404(self):
        url = f"/api/plants/{self.plant.pk}"
        self.assertEqual(self.owner_client.delete(url).status_code, 200)
        for path in (
            url,
            url + "/trend",
            f"/api/images/{self.shot.pk}/original",
            f"/api/alerts/{self.alert.pk}/actions",
        ):
            method = "post" if path.endswith("/actions") else "get"
            response = getattr(self.owner_client, method)(path, data={})
            self.assertEqual(response.status_code, 404, path)

        standalone = Observation.objects.create(
            plant=self.other_plant,
            taken=timezone.now() + timedelta(minutes=30),
            digest="standalone",
            score=80,
            metrics={"yellow": 5, "brown": 1, "cover": 50},
        )
        Photo.objects.create(shot=standalone, original=b"x", mime="image/jpeg", overlay=b"x")
        self.other_client.force_login(self.other)
        self.assertEqual(
            self.other_client.get(f"/api/images/{standalone.pk}/original").status_code, 200
        )
        Observation.objects.filter(pk=standalone.pk).delete()
        self.assertEqual(
            self.other_client.get(f"/api/images/{standalone.pk}/original").status_code, 404
        )
        self.assertEqual(
            self.other_client.get("/api/plants/%d/trend" % self.other_plant.pk).status_code, 200
        )

    def test_enumerated_ids_are_404_for_non_owner(self):
        for plant in Plant.objects.all():
            for pk in range(1, plant.pk + 2):
                for path in (f"/api/plants/{pk}", f"/api/plants/{pk}/trend"):
                    self.assertEqual(self.stranger_client.get(path).status_code, 404, path)
        for shot in Observation.objects.all():
            for pk in range(1, shot.pk + 2):
                self.assertEqual(
                    self.stranger_client.get(f"/api/images/{pk}/original").status_code,
                    404,
                )
        for alert in Alert.objects.all():
            for pk in range(1, alert.pk + 2):
                self.assertEqual(
                    self.stranger_client.post(f"/api/alerts/{pk}/actions", {"note": "枚举"}).status_code,
                    404,
                )

    def test_management_and_statistics_require_explicit_permission(self):
        staff = User.objects.create_user("staff", is_staff=True, password="Staff1234")
        staff_client = Client()
        staff_session(staff_client, staff)
        self.assertEqual(
            staff_client.post(
                f"/api/management/shots/{self.shot.pk}/review",
                {"reason": "越权审核"},
            ).status_code,
            403,
        )
        self.assertEqual(staff_client.get("/api/stats").status_code, 403)
        self.assertEqual(staff_client.get("/api/management/shots").status_code, 403)
        self.assertEqual(
            staff_client.get(f"/api/images/{self.shot.pk}/original").status_code, 404
        )

        staff.user_permissions.add(
            *Permission.objects.filter(
                codename__in=("view_observation", "delete_observation")
            )
        )
        staff = User.objects.get(pk=staff.pk)
        staff_client.force_login(staff)
        staff_session(staff_client, staff)
        self.assertEqual(
            staff_client.get(f"/api/images/{self.shot.pk}/original").content,
            b"shot-original",
        )
        self.assertEqual(staff_client.get("/api/management/shots").status_code, 200)
        self.assertEqual(
            staff_client.post(
                f"/api/management/shots/{self.shot.pk}/review",
                {"reason": "授权审核"},
            ).status_code,
            200,
        )
        self.assertFalse(Observation.objects.filter(pk=self.shot.pk).exists())

    def test_report_and_export_boundaries(self):
        # 当前单次报告随植物详情返回；非所有者无法读取详情。
        self.assertEqual(
            self.owner_client.get(f"/api/plants/{self.plant.pk}").status_code, 200
        )
        self.assertEqual(
            self.other_client.get(f"/api/plants/{self.plant.pk}").status_code, 404
        )
        # 独立报告和导出接口尚未落地（2.5/4.1），当前不应存在可越权的入口。
        self.assertEqual(
            self.owner_client.get(f"/api/plants/{self.plant.pk}/report").status_code, 404
        )
        self.assertEqual(
            self.other_client.get(f"/api/plants/{self.plant.pk}/report").status_code, 404
        )
        # 导出接口按当前登录账号读取，不能通过参数读取别人的数据。
        self.assertEqual(self.owner_client.post("/api/account/export").status_code, 405)
        self.assertEqual(self.owner_client.get("/api/account/export").status_code, 200)
        self.assertEqual(
            self.other_client.get(
                f"/api/account/export?user={self.owner.pk}"
            ).status_code,
            404,
        )
