"""账号数据导出与删除：归属、清理、会话失效、重复请求与审计。"""

import hashlib
import json

from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings
from django_otp.plugins.otp_totp.models import TOTPDevice

from .models import (
    AccountAvatar,
    MailPreference,
    Photo,
    RecoveryCode,
    RegistrationName,
)
from .test_authorization import make_plant


@override_settings(RATE_LIMIT_ENABLED=False)
class AccountDataTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("owner", password="Owner1234")
        self.other = User.objects.create_user("other", password="Other1234")
        self.client = Client()
        self.client.force_login(self.owner)
        self.plant, _, self.shot, _, _ = make_plant(self.owner, offset=0)
        self.other_plant, _, self.other_shot, _, _ = make_plant(
            self.other, "另一株", offset=10
        )

    def test_export_contains_only_own_data_and_image_manifest(self):
        response = self.client.get("/api/account/export")
        self.assertEqual(response.status_code, 200)
        self.assertIn("attachment", response["Content-Disposition"])
        payload = json.loads(response.content)

        self.assertEqual(payload["account"]["login_name"], "owner")
        self.assertNotIn("password", payload["account"])
        self.assertEqual([p["id"] for p in payload["plants"]], [self.plant.pk])
        self.assertNotIn(self.other_plant.pk, [p["id"] for p in payload["plants"]])
        self.assertEqual(
            {o["plant_id"] for o in payload["observations"]}, {self.plant.pk}
        )
        self.assertEqual(
            {c["plant_id"] for c in payload["alerts"]}, {self.plant.pk}
        )
        self.assertEqual({c["plant_id"] for c in payload["actions"]}, {self.plant.pk})
        self.assertEqual({c["plant_id"] for c in payload["notices"]}, {self.plant.pk})
        self.assertEqual(
            [(r["shot_id"], r["score"]) for r in payload["reports"]],
            [(self.shot.pk, 72)],
        )
        self.assertEqual(len(payload["images"]), 4)
        self.assertEqual(
            {image["shot_id"] for image in payload["images"]},
            {self.shot.pk, self.plant.shots.get(is_base=True).pk},
        )
        original = next(
            image
            for image in payload["images"]
            if image["shot_id"] == self.shot.pk and image["kind"] == "original"
        )
        self.assertEqual(original["sha256"], hashlib.sha256(b"shot-original").hexdigest())
        self.assertEqual(original["bytes"], len(b"shot-original"))
        self.assertEqual(original["url"], f"/api/images/{self.shot.pk}/original")
        self.assertNotIn(self.other_shot.pk, {i["shot_id"] for i in payload["images"]})

        from .models import AuditEvent

        event = AuditEvent.objects.get(action="data_export")
        self.assertEqual(event.actor, self.owner)
        self.assertEqual(event.target_label, "owner")
        self.assertEqual(event.source_ip, "127.0.0.1")
        self.assertEqual(event.detail["plants"], 1)

    def test_cross_account_export_is_404_and_anonymous_is_401(self):
        response = self.client.get(f"/api/account/export?user={self.other.pk}")
        self.assertEqual(response.status_code, 404)
        self.assertNotIn(self.other_plant.name.encode(), response.content)
        self.assertEqual(
            self.client.get(f"/api/account/export?user={self.owner.pk}").status_code,
            200,
        )
        self.assertEqual(Client().get("/api/account/export").status_code, 401)

    def test_delete_requires_password_and_confirmation(self):
        response = self.client.post(
            "/api/account/delete",
            {"password": "Owner1234", "confirm": "删除"},
        )
        self.assertEqual(response.status_code, 400)
        self.assertTrue(User.objects.filter(pk=self.owner.pk).exists())
        response = self.client.post(
            "/api/account/delete",
            {"password": "wrong", "confirm": "删除账号"},
        )
        self.assertEqual(response.status_code, 400)
        self.assertTrue(User.objects.filter(pk=self.owner.pk).exists())
        self.assertEqual(
            self.client.post("/api/account/delete", {"confirm": "删除账号"}).status_code,
            400,
        )

        from .models import AuditEvent

        events = AuditEvent.objects.filter(action="account_delete", result="failure")
        self.assertEqual(events.count(), 3)
        self.assertEqual(
            {event.detail["reason"] for event in events},
            {"confirmation", "invalid_password", "missing_password"},
        )
        self.assertTrue(all(event.actor_id == self.owner.pk for event in events))

    def test_delete_removes_account_data_and_keeps_minimal_audit(self):
        AccountAvatar.objects.create(user=self.owner, image=b"avatar")
        MailPreference.objects.create(user=self.owner, email="owner@example.com")
        RegistrationName.objects.create(user=self.owner, name=" gardener ")
        RecoveryCode.objects.create(user=self.owner, code_hash="hash-1")
        TOTPDevice.objects.create(user=self.owner, name="验证器", confirmed=True)
        from .models import AuditEvent

        owner_pk = self.owner.pk
        response = self.client.post(
            "/api/account/delete",
            {"password": "Owner1234", "confirm": "删除账号"},
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertFalse(User.objects.filter(pk=owner_pk).exists())
        self.assertFalse(
            AccountAvatar.objects.filter(user_id=owner_pk).exists()
        )
        self.assertFalse(
            MailPreference.objects.filter(user_id=owner_pk).exists()
        )
        self.assertFalse(
            RegistrationName.objects.filter(user_id=owner_pk).exists()
        )
        self.assertFalse(RecoveryCode.objects.filter(user_id=owner_pk).exists())
        self.assertFalse(TOTPDevice.objects.filter(user_id=owner_pk).exists())
        self.assertFalse(self.plant.shots.exists())
        self.assertFalse(self.plant.alerts.exists())
        self.assertFalse(self.plant.actions.exists())
        self.assertFalse(self.plant.notices.exists())
        self.assertFalse(Photo.objects.filter(shot__plant=self.plant).exists())
        self.assertTrue(self.other_plant.shots.exists())

        event = AuditEvent.objects.get(action="account_delete", result="success")
        self.assertIsNone(event.actor_id)
        self.assertEqual(event.actor_label, "owner")
        self.assertEqual(event.target_type, "user")
        self.assertEqual(event.target_id, str(owner_pk))
        self.assertEqual(event.target_label, "owner")
        self.assertEqual(
            set(event.detail),
            {"plants", "observations", "images", "alerts", "actions", "notices"},
        )
        self.assertNotIn("password", event.detail)
        self.assertNotIn("email", event.detail)

        self.assertIsNone(self.client.get("/api/session").json()["user"])
        self.assertEqual(self.client.get("/api/account/export").status_code, 401)
        self.assertEqual(
            self.client.post(
                "/api/account/delete",
                {"password": "Owner1234", "confirm": "删除账号"},
            ).status_code,
            401,
        )
        self.assertEqual(
            self.client.post(
                "/api/account/login",
                {"name": "owner", "password": "Owner1234"},
            ).status_code,
            400,
        )
        self.assertEqual(
            AuditEvent.objects.filter(action="account_delete", result="success").count(),
            1,
        )
