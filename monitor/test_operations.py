from django.test import override_settings

"""验证管理员目录、授权和影像写入的服务端边界。"""

import json

from django.contrib.admin.models import LogEntry
from django.contrib.auth.models import Group, Permission, User
from django.test import TestCase
from django.utils import timezone

from .models import Observation, Plant
from .testhelpers import staff_session


@override_settings(RATE_LIMIT_ENABLED=False)
class OperationsTests(TestCase):
    def setUp(self):
        self.root = User.objects.create_superuser("root", password="Root1234")
        self.owner = User.objects.create_user("household")
        self.staff = User.objects.create_user("reader", is_staff=True)
        self.plant = Plant.objects.create(
            owner=self.owner, name="绿萝", due=timezone.localdate()
        )
        self.shot = Observation.objects.create(
            plant=self.plant, is_base=True, taken=timezone.now()
        )
        self.access = f"/api/management/users/{self.owner.pk}/access"
        self.review = f"/api/management/shots/{self.shot.pk}/review"

    def test_catalog_and_moderation_boundaries(self):
        """授权仅开放对应的跨用户目录，基线与只读账号均不能执行撤除。"""
        staff_session(self.client, self.owner)
        for kind in ("users", "groups", "plants", "shots"):
            self.assertEqual(
                self.client.get("/api/management/" + kind).status_code, 403
            )
        self.staff.user_permissions.add(
            Permission.objects.get(codename="view_observation")
        )
        staff_session(self.client, self.staff)
        self.assertEqual(
            self.client.get("/api/management/shots", {"q": "household"}).json()[
                "total"
            ],
            1,
        )
        self.assertEqual(self.client.get("/api/management/plants").status_code, 403)
        self.assertEqual(
            self.client.post(self.review, {"reason": "测试"}).status_code, 403
        )
        staff_session(self.client, self.root)
        self.assertEqual(
            self.client.post(self.review, {"reason": "测试"}).status_code, 400
        )
        self.assertTrue(Observation.objects.filter(pk=self.shot.pk).exists())

    def test_role_assignment_and_conflict(self):
        """直接请求同样检查授权，旧快照不能覆盖其他管理员的修改。"""
        staff_session(self.client, self.staff)
        self.assertEqual(self.client.post(self.access).status_code, 403)
        staff_session(self.client, self.root)
        role = Group.objects.create(name="档案查阅")
        role.permissions.add(Permission.objects.get(codename="view_plant"))
        state = self.client.get(self.access).json()["state"]
        data = {
            "previous": json.dumps(state),
            "staff": "1",
            "active": "1",
            "groups": [role.pk],
        }
        self.assertEqual(self.client.post(self.access, data).status_code, 200)
        self.assertEqual(self.client.post(self.access, data).status_code, 409)
        self.assertTrue(
            LogEntry.objects.filter(change_message__startswith="账号授权调整").exists()
        )
        self.owner.refresh_from_db()
        staff_session(self.client, self.owner)
        self.assertEqual(
            self.client.get("/api/session").json()["user"]["catalogs"], ["plants"]
        )
        self.assertEqual(self.client.get("/api/management/plants").status_code, 200)

    def test_profile_editor_cannot_grant_privileges(self):
        """资料维护员仅可维护普通用户资料，不能接管管理员或自行增加权限。"""
        self.staff.user_permissions.add(Permission.objects.get(codename="change_user"))
        staff_session(self.client, self.staff)
        url = f"/admin/auth/user/{self.owner.pk}/change/"
        response = self.client.post(
            url,
            {
                "first_name": "新昵称",
                "last_name": "",
                "email": "",
                "is_superuser": "on",
                "is_staff": "on",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.owner.refresh_from_db()
        self.assertEqual(self.owner.first_name, "新昵称")
        self.assertFalse(self.owner.is_superuser or self.owner.is_staff)
        self.assertEqual(
            self.client.post(f"/admin/auth/user/{self.root.pk}/change/").status_code,
            403,
        )

    def test_archive_cleanup_requires_confirmation(self):
        """核对整株清理的级联范围及权限，仅在测试库中执行确认。"""
        staff_session(self.client, self.root)
        url = self.client.get("/api/management/plants").json()["rows"][0]["delete_url"]
        preview = self.client.get(url)
        self.assertEqual(preview.status_code, 200)
        self.assertFalse(preview.context["perms_lacking"])
        self.staff.user_permissions.add(Permission.objects.get(codename="delete_plant"))
        staff_session(self.client, self.staff)
        self.assertEqual(self.client.post(url, {"post": "yes"}).status_code, 403)
        staff_session(self.client, self.root)
        self.assertTrue(Observation.objects.filter(pk=self.shot.pk).exists())
        self.assertEqual(self.client.post(url, {"post": "yes"}).status_code, 302)
        self.assertFalse(Plant.objects.filter(pk=self.plant.pk).exists())
        self.assertFalse(Observation.objects.filter(pk=self.shot.pk).exists())
