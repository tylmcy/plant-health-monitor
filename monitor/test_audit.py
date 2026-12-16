"""只追加审计事件的完整性、权限、脱敏和保留期。"""

import json
from datetime import timedelta
from io import StringIO

from django.contrib.auth.models import Group, Permission, User
from django.core.management import call_command
from django.db import connection
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django_otp.plugins.otp_totp.models import TOTPDevice

from .audit import record_audit
from .models import AuditEvent
from .testhelpers import staff_session, totp_code
from .tests import photograph


@override_settings(RATE_LIMIT_ENABLED=False)
class AuditTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            "gardener", password="Garden123", email="gardener@example.com"
        )
        self.admin = User.objects.create_superuser("root", password="Garden123")
        self.client = Client()

    def test_login_events_include_source_and_failure_survives_rollback(self):
        failed = self.client.post(
            "/api/account/login", {"name": "gardener", "password": "wrong"}
        )
        self.assertEqual(failed.status_code, 400)
        failure = AuditEvent.objects.get(action="login_failure")
        self.assertEqual(failure.actor_id, None)
        self.assertEqual(failure.target_label, "gardener")
        self.assertEqual(failure.source_ip, "127.0.0.1")
        self.assertEqual(failure.result, "failure")
        self.assertEqual(failure.detail["reason"], "invalid_credentials")

        response = self.client.post(
            "/api/account/login", {"name": "gardener", "password": "Garden123"}
        )
        self.assertEqual(response.status_code, 200)
        success = AuditEvent.objects.get(action="login_success")
        self.assertEqual(success.actor, self.owner)
        self.assertEqual(success.target_label, "gardener")
        self.assertEqual(success.source_ip, "127.0.0.1")
        self.assertEqual(success.result, "success")

    def test_totp_bind_login_failure_and_recovery_are_audited(self):
        response = self.client.post(
            "/api/account/login", {"name": "root", "password": "Garden123"}
        )
        self.assertEqual(response.status_code, 200)
        device = TOTPDevice.objects.get(user=self.admin, confirmed=False)
        self.assertEqual(response.json()["totp"]["stage"], "setup")
        response = self.client.post(
            "/api/account/totp", {"code": totp_code(device)}
        )
        self.assertEqual(response.status_code, 200)
        codes = response.json()["recovery_codes"]
        self.assertTrue(
            AuditEvent.objects.filter(
                action="totp_bind", actor=self.admin, target_label="root"
            ).exists()
        )
        self.assertTrue(
            AuditEvent.objects.filter(action="login_success", actor=self.admin).exists()
        )
        self.client.post("/api/account/logout")
        self.client.post("/api/account/login", {"name": "root", "password": "Garden123"})
        # 模拟进入下一个时间步，避免把绑定阶段已经用过的验证码当作重放。
        device.refresh_from_db()
        device.last_t = -1
        device.save(update_fields=["last_t"])
        wrong = "000000" if totp_code(device) != "000000" else "111111"
        self.assertEqual(
            self.client.post("/api/account/totp", {"code": wrong}).status_code, 400
        )
        failure = AuditEvent.objects.get(action="totp_failure")
        self.assertEqual(failure.actor, self.admin)
        self.assertEqual(failure.result, "failure")
        self.assertEqual(
            self.client.post(
                "/api/account/totp", {"code": totp_code(device)}
            ).status_code,
            200,
        )
        self.assertTrue(
            AuditEvent.objects.filter(action="totp_login", actor=self.admin).exists()
        )
        self.client.post("/api/account/logout")
        self.client.post("/api/account/login", {"name": "root", "password": "Garden123"})
        response = self.client.post(
            "/api/account/totp", {"code": codes[0]}
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(
            AuditEvent.objects.filter(
                action="totp_recovery", actor=self.admin
            ).exists()
        )

    def test_role_change_has_before_after_and_source(self):
        member = User.objects.create_user("member", password="Garden123")
        group = Group.objects.create(name="operator")
        staff_session(self.client, self.admin)
        state = self.client.get(
            f"/api/management/users/{member.pk}/access"
        ).json()["state"]
        response = self.client.post(
            f"/api/management/users/{member.pk}/access",
            {
                "previous": json.dumps(state),
                "staff": "1",
                "active": "1",
                "groups": [str(group.pk)],
            },
        )
        self.assertEqual(response.status_code, 200, response.content)
        event = AuditEvent.objects.get(action="role_change")
        self.assertEqual(event.actor, self.admin)
        self.assertEqual(event.target_label, "member")
        self.assertEqual(event.source_ip, "127.0.0.1")
        self.assertIn(group.pk, event.detail["after"]["groups"])
        self.assertNotIn(group.pk, event.detail["before"]["groups"])

    def test_image_removal_is_audited(self):
        self.client.force_login(self.owner)
        day = timezone.now() - timedelta(days=14)
        response = self.client.post(
            "/api/plants",
            {"name": "绿萝", "taken": day.isoformat(), "image": photograph()},
        )
        self.assertEqual(response.status_code, 200, response.content)
        plant_id = response.json()["id"]
        response = self.client.post(
            f"/api/plants/{plant_id}/observations",
            {
                "taken": (day + timedelta(days=2)).isoformat(),
                "image": photograph(),
            },
        )
        self.assertEqual(response.status_code, 200, response.content)
        shot_id = response.json()["id"]
        reviewer = User.objects.create_user(
            "reviewer", password="Garden123", is_staff=True
        )
        for codename in ("view_observation", "delete_observation"):
            reviewer.user_permissions.add(
                Permission.objects.get(codename=codename)
            )
        staff_session(self.client, reviewer)
        response = self.client.post(
            f"/api/management/shots/{shot_id}/review", {"reason": "拍错植株"}
        )
        self.assertEqual(response.status_code, 200, response.content)
        event = AuditEvent.objects.get(action="image_removal")
        self.assertEqual(event.actor, reviewer)
        self.assertEqual(event.target_type, "observation")
        self.assertEqual(event.target_id, str(shot_id))
        self.assertEqual(event.source_ip, "127.0.0.1")
        self.assertEqual(event.detail["reason"], "拍错植株")
        self.assertFalse(event.detail["is_base"])

    def test_admin_read_requires_permission_and_masks_detail(self):
        event = AuditEvent.objects.create(
            actor=self.admin,
            actor_label="root",
            action="login_success",
            detail={
                "password": "Secret123",
                "token": "tok-value",
                "recovery": "RECOVERY",
                "image": "data:image/png;base64,AAAA",
                "note": "可查看",
            },
        )
        viewer = User.objects.create_user("viewer", password="Garden123", is_staff=True)
        viewer.user_permissions.add(
            Permission.objects.get(codename="view_auditevent")
        )
        staff_session(self.client, viewer)
        AuditEvent.objects.create(action="logout", actor_label="someone")
        changelist = self.client.get(reverse("admin:monitor_auditevent_changelist"))
        self.assertEqual(changelist.status_code, 200)
        self.assertContains(changelist, "登录成功")
        self.assertNotContains(changelist, "Secret123")
        filtered = self.client.get(
            reverse("admin:monitor_auditevent_changelist"), {"action": "login_success"}
        )
        self.assertEqual(filtered.status_code, 200)
        self.assertEqual(len(filtered.context["cl"].result_list), 1)
        self.assertEqual(filtered.context["cl"].result_list[0].action, "login_success")
        detail = self.client.get(
            reverse("admin:monitor_auditevent_change", args=[event.pk])
        )
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, "***")
        for secret in ("Secret123", "tok-value", "RECOVERY", "AAAA"):
            self.assertNotContains(detail, secret)
        self.assertContains(detail, "可查看")

        plain = User.objects.create_user("plain", password="Garden123", is_staff=True)
        staff_session(self.client, plain)
        self.assertEqual(
            self.client.get(reverse("admin:monitor_auditevent_changelist")).status_code,
            403,
        )
        self.client.force_login(self.owner)
        self.assertEqual(
            self.client.get(reverse("admin:monitor_auditevent_changelist")).status_code,
            302,
        )

    def test_events_are_append_only_and_retention_keeps_recent(self):
        event = record_audit("login_success", actor=self.owner, target=self.owner)
        with self.assertRaises(TypeError):
            event.action = "logout"
            event.save()
        with self.assertRaises(TypeError):
            event.delete()
        with self.assertRaises(TypeError):
            AuditEvent.objects.filter(pk=event.pk).update(result="failure")
        with self.assertRaises(TypeError):
            AuditEvent.objects.filter(pk=event.pk).delete()

        old = AuditEvent.objects.create(action="login_success", actor_label="old")
        with connection.cursor() as cursor:
            cursor.execute(
                "UPDATE monitor_auditevent SET created_at=%s WHERE id=%s",
                [timezone.now().replace(tzinfo=None) - timedelta(days=181), old.pk],
            )
        call_command("purge_audit", "--days=180", stdout=StringIO())
        self.assertFalse(AuditEvent.objects.filter(pk=old.pk).exists())
        self.assertTrue(AuditEvent.objects.filter(pk=event.pk).exists())

    def test_deleting_account_keeps_minimal_actor_snapshot(self):
        temporary = User.objects.create_user("temporary", password="Garden123")
        event = record_audit("login_success", actor=temporary, target=temporary)
        temporary.delete()
        event.refresh_from_db()
        self.assertIsNone(event.actor)
        self.assertEqual(event.actor_label, "temporary")
        self.assertEqual(event.target_label, "temporary")
