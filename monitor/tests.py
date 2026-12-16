from django.test import override_settings

"""使用隔离数据库及可控像素输入验证主流程，实拍准确性需独立标注样本。"""

from datetime import timedelta
from io import BytesIO
from itertools import pairwise
from unittest.mock import patch

from django.contrib.auth.models import Permission, User
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import Client, TestCase
from django.utils import timezone
from PIL import Image, ImageDraw

from .testhelpers import staff_session
from .models import Notice, Observation, Plant
from .services import classify, score_level
from .vision import evaluate, preview_score


def photograph(yellow=0, dark=False, brown=0):
    """已知区域的合成叶冠用于覆盖像素分割、暗图和时序回归。"""
    im = Image.new("RGB", (280, 240), "black" if dark else "#d7d4cf")
    if not dark:
        draw = ImageDraw.Draw(im)
        for y in range(4):
            for x in range(5):
                index = y * 5 + x
                color = (
                    "#e8cf36"
                    if index < yellow
                    else "#ad652c"
                    if index < yellow + brown
                    else "#287840"
                )
                draw.ellipse(
                    (36 + x * 42, 35 + y * 42, 75 + x * 42, 84 + y * 42), fill=color
                )
    buf = BytesIO()
    im.save(buf, format="PNG")
    return SimpleUploadedFile("plant.png", buf.getvalue(), "image/png")


@override_settings(RATE_LIMIT_ENABLED=False)
class AccountEntryTests(TestCase):
    def test_first_visit_registration_and_return_login(self):
        """模拟首次访问、注册、退出、输错密码及再次登录，检查 CSRF 轮换。"""
        client = Client(enforce_csrf_checks=True)

        def submit(op, data):
            return client.post(
                f"/api/account/{op}",
                data,
                HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
            )

        self.assertTrue(client.get("/api/session").json()["needs_first_account"])
        credentials = {"name": "养护员", "password": "orchid0357"}
        self.assertEqual(submit("login", credentials).status_code, 400)
        self.assertEqual(submit("register", credentials).status_code, 200)
        self.assertEqual(client.get("/api/session").json()["user"]["name"], "养护员")
        self.assertEqual(submit("logout", {}).status_code, 200)
        self.assertFalse(client.get("/api/session").json()["needs_first_account"])
        self.assertEqual(
            submit("login", {**credentials, "password": "wrong"}).status_code, 400
        )
        self.assertEqual(submit("login", credentials).status_code, 200)
        self.assertEqual(client.get("/api/plants").status_code, 200)


@override_settings(RATE_LIMIT_ENABLED=False)
class MonitorTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("gardener", password="secret-for-tests")
        self.client.force_login(self.owner)
        self.day = timezone.now() - timedelta(days=14)
        result = self.client.post(
            "/api/plants",
            {"name": "绿萝", "taken": self.day.isoformat(), "image": photograph()},
        )
        self.assertEqual(result.status_code, 200, result.content)
        self.id = result.json()["id"]
        self.url = f"/api/plants/{self.id}"

    def upload(self, day, yellow=0, dark=False, base=False):
        result = self.client.post(
            self.url + "/observations",
            {
                "taken": (self.day + timedelta(days=day)).isoformat(),
                "image": photograph(yellow, dark),
                "base": "1" if base else "0",
            },
        )
        self.assertEqual(result.status_code, 200, result.content)
        return result.json()

    def test_routine_care_permissions_and_reminders(self):
        """验证暂停、恢复与跨账号隔离，并保留预警任务。"""
        today = timezone.localdate()
        care = self.url + "/care/"
        log = {"routine": "浇水", "taken": timezone.now().isoformat()}
        self.assertEqual(self.client.post(care + "log", log).status_code, 200)
        self.assertEqual(
            self.client.post(care + "reminder", {"until": today}).status_code, 200
        )
        call_command("remind")
        self.assertFalse(Notice.objects.filter(key__startswith="due-").exists())
        self.assertIsNone(self.client.get("/api/plants").json()["plants"][0]["task"])
        self.upload(2, 5)
        self.assertEqual(
            self.client.get("/api/plants").json()["plants"][0]["task"], "review"
        )
        own = self.client.get(self.url).json()
        self.assertEqual(own["routine_care"][0]["routine"], "浇水")
        self.assertFalse(own["actions"])
        self.client.force_login(User.objects.create_user("foreign-owner"))
        self.assertEqual(self.client.post(care + "log", log).status_code, 404)
        self.assertEqual(self.client.post(care + "reminder").status_code, 404)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.post(care + "reminder").status_code, 200)
        call_command("remind")
        self.assertTrue(Notice.objects.filter(key__startswith="due-").exists())

    def test_avatar_isolation(self):
        """头像接口只处理本人的文件，格式失败时保留原头像。"""
        self.assertEqual(
            self.client.post("/api/avatar", {"avatar": photograph()}).status_code, 200
        )
        original = self.client.get("/api/avatar")
        self.assertEqual(original["Content-Type"], "image/webp")
        invalid = SimpleUploadedFile("bad.png", b"bad image", "image/png")
        self.assertEqual(
            self.client.post("/api/avatar", {"avatar": invalid}).status_code, 400
        )
        self.assertEqual(self.client.get("/api/avatar").content, original.content)
        other = User.objects.create_user("another-gardener")
        self.client.force_login(other)
        self.assertEqual(self.client.get("/api/avatar").status_code, 404)
        self.client.delete("/api/avatar")
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get("/api/avatar").content, original.content)

    def test_reference_score_is_auxiliary(self):
        """平滑值只作为曲线参考，API 只暴露一个持久化评分。"""
        base = {"yellow": 7, "brown": 2, "cover": 55}
        scores = [
            preview_score(base, {**base, "cover": 55 - drop})
            for drop in (0, 5, 24, 25, 26, 55)
        ]
        cover = [20 - row["deductions"]["cover"] for row in scores]
        self.assertEqual(scores[0]["score"], 95)
        self.assertTrue(all(0 < newer < older < 20 for older, newer in pairwise(cover)))
        shot = self.upload(1)
        result = self.client.get(self.url).json()
        self.assertEqual(result["plant"]["score"], shot["score"])
        self.assertNotIn("analysis_score", result["plant"])
        self.assertNotIn("score_preview", result)
        latest = result["shots"][-1]
        self.assertEqual(latest["score"], shot["score"])
        self.assertEqual(latest["reference"]["score"], 95)
        self.assertNotIn("analysis", latest)

    def test_single_score_and_alert_are_consistent(self):
        """详情、趋势、预警与通知引用同一评分和等级。"""
        shot = self.upload(1, 5)
        result = self.client.get(self.url).json()
        own = next(s for s in result["shots"] if s["id"] == shot["id"])
        self.assertEqual(result["plant"]["score"], shot["score"])
        self.assertEqual(result["plant"]["level"], own["level"])
        self.assertEqual(own["score"], shot["score"])
        self.assertEqual(own["score_level"], score_level(shot["score"]))
        points = self.client.get(self.url + "/trend").json()["points"]
        self.assertEqual(
            next(p["score"] for p in points if p["id"] == shot["id"]), shot["score"]
        )
        alert = Plant.objects.get().alerts.get()
        self.assertEqual(alert.last_id, shot["id"])
        self.assertEqual(alert.last.level, own["level"])
        notice = Notice.objects.get(key=f"risk-{shot['id']}")
        self.assertIn(f"{shot['score']:g}", notice.text)
        self.assertIn(own["level"], notice.text)
        self.assertIn("reference", own)

    def test_rebuild_scores_command(self):
        """存量观测可由管理命令重算，预演不写入。"""
        shot = self.upload(1, 4)
        Observation.objects.filter(pk=shot["id"]).update(
            score=1, level="严重", trend="持续下降"
        )
        call_command("rebuild_scores", "--dry-run")
        self.assertEqual(Observation.objects.get(pk=shot["id"]).score, 1)
        call_command("rebuild_scores")
        fixed = Observation.objects.get(pk=shot["id"])
        self.assertEqual(fixed.score, shot["score"])
        self.assertEqual(
            fixed.level, self.client.get(self.url).json()["plant"]["level"]
        )

    def test_quality_and_score(self):
        shot = self.upload(1)
        self.assertEqual(shot["score"], 100)
        low = self.upload(2, 4)
        self.assertLess(low["score"], 80)
        self.assertEqual(low["score"], round(100 - sum(low["deductions"].values()), 2))
        dark = self.upload(3, dark=True)
        self.assertIsNone(dark["score"])
        self.assertTrue(dark["reason"])
        self.assertEqual(
            self.client.get(self.url).json()["plant"]["score"], low["score"]
        )
        self.assertEqual(len(self.client.get(self.url + "/trend").json()["points"]), 2)
        self.assertEqual(
            self.client.get(f"/api/images/{shot['id']}/overlay").status_code, 200
        )

    def test_retry_late_upload_rebaseline_and_delete(self):
        shot = self.upload(6, 4)
        self.assertEqual(shot["id"], self.upload(6, 4)["id"])
        self.upload(2, 3)
        self.assertEqual(Notice.objects.count(), 1)
        base = self.upload(4, 1, base=True)
        later = Observation.objects.get(pk=shot["id"])
        self.assertEqual(later.baseline_id, base["id"])
        self.upload(7, base=True)
        self.assertIsNone(self.client.get(self.url).json()["plant"]["score"])
        self.assertEqual(self.client.delete(self.url).status_code, 200)
        self.assertFalse(Observation.objects.exists())

    def test_treatment_and_recovery(self):
        self.upload(1, 5)
        self.upload(2, 5)
        event = Plant.objects.get().alerts.get()
        res = self.client.post(
            f"/api/alerts/{event.pk}/actions", {"note": "已核对叶面，准备复测"}
        )
        self.assertEqual(res.status_code, 200)
        self.upload(3)
        self.upload(4)
        event.refresh_from_db()
        self.assertTrue(event.ended)
        self.assertEqual(Notice.objects.count(), 1)

    def test_isolation_and_csrf(self):
        base = Observation.objects.get()
        other = User.objects.create_user("other")
        self.client.force_login(other)
        self.assertEqual(self.client.get("/api/plants").json()["plants"], [])
        for url in (self.url, self.url + "/trend", f"/api/images/{base.id}/original"):
            self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.get("/api/stats").status_code, 403)
        client = Client(enforce_csrf_checks=True)
        client.force_login(other)
        self.assertEqual(
            client.post("/api/account/profile", {"display": "x"}).status_code, 403
        )

    def test_reminders_and_admin(self):
        call_command("remind")
        call_command("remind")
        self.assertEqual(Notice.objects.count(), 1)
        self.owner.is_superuser = self.owner.is_staff = True
        self.owner.save()
        staff_session(self.client, self.owner)
        self.assertEqual(self.client.get("/api/stats").json()["plants"], 1)
        shot = self.upload(2, 5)
        event = Plant.objects.get().alerts.get()
        self.client.post(f"/api/alerts/{event.pk}/actions", {"note": "核对盆栽位置"})
        later = self.upload(3)
        queue = "/admin/monitor/observation/"
        data = {"action": "remove_invalid", "_selected_action": [str(shot["id"])]}
        self.assertContains(self.client.post(queue, data), "核对待撤除影像")
        self.assertContains(
            self.client.post(queue, {**data, "confirm": "1", "reason": "  "}),
            "errorlist",
        )
        base = Observation.objects.get(is_base=True)
        confirmed = {**data, "confirm": "1", "reason": "拍错植株"}
        self.client.post(
            queue, {**confirmed, "_selected_action": [shot["id"], base.pk]}
        )
        self.assertEqual(Plant.objects.get().alerts.count(), 1)
        self.assertEqual(self.client.post(queue, confirmed).status_code, 302)
        self.assertEqual(
            self.client.get(self.url + "/trend").json()["points"][0]["id"], later["id"]
        )
        self.assertEqual(Plant.objects.get().alerts.count(), 0)
        self.assertEqual(self.client.get("/api/stats").json()["recent"], 0)
        action = self.client.get(self.url).json()["actions"][0]
        self.assertEqual(action["note"], "核对盆栽位置")
        self.assertIsNone(action["shot_id"])
        self.assertContains(self.client.get(queue + "reviews/"), "事件数 1 → 0")
        self.assertFalse(Notice.objects.filter(key=f"risk-{shot['id']}").exists())
        self.client.post(queue, confirmed)
        self.assertContains(self.client.get(queue + "reviews/"), "拍错植株", count=1)

    def test_review_permissions(self):
        """普通账号与只读管理员都无法通过构造表单撤除影像。"""
        shot = self.upload(2, 5)
        url = "/admin/monitor/observation/"
        data = {
            "action": "remove_invalid",
            "_selected_action": [shot["id"]],
            "confirm": "1",
            "reason": "测试",
        }
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertEqual(self.client.get(url + "reviews/").status_code, 302)
        self.owner.is_staff = True
        self.owner.save()
        staff_session(self.client, self.owner)
        self.assertEqual(self.client.get(url + "reviews/").status_code, 403)
        self.owner.user_permissions.add(
            Permission.objects.get(codename="view_observation")
        )
        self.assertEqual(self.client.get(url + "reviews/").status_code, 200)
        self.assertNotContains(self.client.get(url), "审核撤除选中影像")
        self.client.post(url, data)
        self.assertTrue(Observation.objects.filter(pk=shot["id"]).exists())

    def test_rules(self):
        self.assertEqual(
            evaluate(
                {"yellow": 5, "brown": 0, "cover": 30},
                {"yellow": 15, "brown": 0, "cover": 30},
            )[1],
            80,
        )

        def values(scores):
            return {
                (self.day + timedelta(days=i * 2)).date(): [s]
                for i, s in enumerate(scores)
            }

        self.assertEqual(classify(values([95, 89, 83]), 83), ("关注", "持续下降"))
        self.assertEqual(classify(values([35, 45, 55]), 55), ("严重", "近期回升"))
        self.assertEqual(classify(values([90, 90, 90]), 90), ("正常", "近期波动平稳"))

    @override_settings(
        EMAIL_HOST="local.test",
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    )
    def test_optional_email(self):
        self.client.post("/api/account/profile", {"email": "user@example.org"})
        with patch("monitor.mail.secrets.randbelow", return_value=123456):
            self.client.post("/api/account/mail", {"operation": "request"})
        self.assertEqual(len(mail.outbox), 1)
        self.client.post(
            "/api/account/mail", {"operation": "confirm", "code": "123456"}
        )
        call_command("remind")
        call_command("remind")
        self.assertEqual(len(mail.outbox), 2)
