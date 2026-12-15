"""通过浏览器普通入口验收 OpenSpec 账号场景，使用 Django 隔离测试数据库。"""

import json
import os
import subprocess
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from django.conf import settings
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import override_settings
from django_otp.plugins.otp_totp.models import TOTPDevice
from playwright.sync_api import expect, sync_playwright

from .testhelpers import staff_session, totp_code


@override_settings(DEBUG=True, RATE_LIMIT_ENABLED=False)
class AccountBrowserTests(StaticLiveServerTestCase):
    @classmethod
    def setUpClass(cls):
        # 现编译当前源码，防止旧 dist 使回归用例错误通过。
        dist = TemporaryDirectory(prefix="garden-test-ui-")
        cls.addClassCleanup(dist.cleanup)
        subprocess.run(
            ["npm", "run", "build", "--", "--outDir", dist.name],
            cwd=settings.BASE_DIR / "frontend",
            check=True,
        )
        templates = deepcopy(settings.TEMPLATES)
        templates[0]["DIRS"] = [dist.name]
        assets = override_settings(
            TEMPLATES=templates, STATICFILES_DIRS=[("app", dist.name)]
        )
        assets.enable()
        cls.addClassCleanup(assets.disable)
        super().setUpClass()

    def start_browser(self):
        # 每条用例结束时关闭浏览器与事件循环，再交给 Django 清理数据库。
        engine = sync_playwright().start()
        self.addCleanup(engine.stop)
        browser = engine.chromium.launch(
            channel=os.getenv("GARDEN_BROWSER_CHANNEL", "chrome")
        )
        self.addCleanup(browser.close)
        self.page = browser.new_page(viewport={"width": 390, "height": 844})
        self.addCleanup(self.page.close)
        self.page.goto(self.live_server_url)
        self.button = lambda name: self.page.get_by_role(
            "button", name=name, exact=True
        )
        self.name = self.page.locator("#auth-name")
        self.password = self.page.get_by_label("密码", exact=True)
        self.feedback = self.page.locator("#password-feedback")

    def test_responsive_navigation(self):
        """同一会话在桌面和手机宽度都能使用主导航，内容保持在视口内。"""
        self.start_browser()
        self.page.set_viewport_size({"width": 1440, "height": 900})
        self.button("注册账号").click()
        self.name.fill("界面回归")
        self.password.fill("garden08")
        self.button("注册并登录").click()
        nav = self.page.get_by_role("navigation", name="主导航")
        expect(nav.get_by_role("button", name="档案")).to_have_attribute(
            "aria-current", "page"
        )
        for width in (1440, 768, 390):
            self.page.set_viewport_size({"width": width, "height": 844})
            self.assertTrue(
                self.page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            )
            expect(nav.get_by_role("button", name="个人中心")).to_be_in_viewport()
            nav.get_by_role("button", name="个人中心").click()
            expect(self.page.get_by_role("heading", name="养护历史")).to_be_visible()
            nav.get_by_role("button", name="档案").click()
            expect(self.button("＋ 建立档案")).to_be_in_viewport()

    def test_admin_review_journey(self):
        """从后台列表核对原图、撤除触发观测，再从审核记录与平台统计复查。"""
        from datetime import timedelta

        from django.contrib.auth.models import User
        from django.utils import timezone

        from .tests import photograph

        operator = User.objects.create_superuser("reviewer", password="Review123")
        device = TOTPDevice.objects.create(user=operator, name="默认验证器", confirmed=True)
        owner = User.objects.create_user("grower")
        self.client.force_login(owner)
        day = timezone.now() - timedelta(days=5)
        plant = self.client.post(
            "/api/plants",
            {"name": "审核样株", "taken": day.isoformat(), "image": photograph()},
        ).json()
        self.client.post(
            f"/api/plants/{plant['id']}/observations",
            {"taken": (day + timedelta(days=1)).isoformat(), "image": photograph(5)},
        ).json()
        staff_session(self.client, operator)
        self.assertEqual(self.client.get("/api/stats").json()["levels"], {"关注": 1})
        self.start_browser()
        self.page.goto(self.live_server_url + "/admin/monitor/observation/")
        self.name.fill("reviewer")
        self.password.fill("Review123")
        self.page.get_by_role("button", name="登录").click()
        self.page.locator("#totp-code").fill(totp_code(device))
        self.button("验证").click()
        expect(self.page).to_have_url(self.live_server_url + "/admin/monitor/observation/")
        self.page.goto(self.live_server_url)
        expect(self.page.get_by_role("heading", name="管理工作台")).to_be_visible()
        expect(self.button("个人中心")).to_have_count(0)
        expect(self.page.get_by_role("heading", name="当前预警等级分布")).to_be_visible()
        self.button("权限管理").click()
        self.page.get_by_label("搜索", exact=True).fill("grower")
        self.button("查询").click()
        self.button("调整授权").click()
        expect(self.page.get_by_label("账号身份")).to_be_visible()
        self.button("保存授权").click()
        expect(self.page.get_by_text("账号授权已保存")).to_be_visible()
        self.button("统计").click()
        self.button("关注植物明细").click()
        expect(self.page.get_by_text("审核样株 · 档案", exact=False)).to_contain_text(
            "grower"
        )
        self.button("查看 1 次新发预警").click()
        expect(self.page.get_by_text("触发关注", exact=False)).to_be_visible()
        self.page.get_by_label("开始日期").fill("2020-01-01")
        self.page.get_by_label("结束日期").fill("2020-01-01")
        self.button("查询期间").click()
        self.button("查看 0 次新发预警").click()
        expect(self.page.get_by_text("没有符合条件的记录。")).to_be_visible()
        self.button("数据管理").click()
        self.page.get_by_label("搜索", exact=True).fill("审核样株")
        self.button("查询").click()
        self.page.get_by_role("link", name="查看详情").click()
        expect(self.page.get_by_role("heading", name="监测档案详情")).to_be_visible()
        self.page.get_by_role("link", name="返回监测档案列表", exact=False).click()
        self.button("查看影像").click()
        self.page.get_by_role("link", name="查看详情").first.click()
        expect(self.page.get_by_role("heading", name="监测影像详情")).to_be_visible()
        self.page.get_by_role("link", name="返回监测影像列表", exact=False).click()
        self.button("← 返回监测档案列表").click()
        expect(self.page.get_by_label("搜索", exact=True)).to_have_value("审核样株")
        self.button("查看影像").click()
        self.button("审核撤除").click()
        expect(self.page.get_by_role("dialog")).to_contain_text("审核样株")
        self.page.get_by_label("撤除原因").fill("取景误含另一株植物")
        self.page.get_by_role("button", name="确认撤除并重算").click()
        expect(self.page.get_by_text("影像已撤除，档案预警和审核记录已更新。")).to_be_visible()
        self.page.get_by_role("link", name="影像审核记录").click()
        expect(
            self.page.get_by_text("取景误含另一株植物", exact=False)
        ).to_contain_text("关注 → 待评估")
        self.page.goto(self.live_server_url)
        self.button("统计").click()
        self.button("待评估植物明细").click()
        expect(self.page.get_by_text("审核样株 · 档案", exact=False)).to_be_visible()
        self.button("查看 0 次新发预警").click()
        expect(self.page.get_by_text("没有符合条件的记录。")).to_be_visible()

    def test_workspace_detail_returns(self):
        """手机保留搜索和分页，桌面详情使用同一导航，保存后回到原目录。"""
        from django.contrib.auth.models import Group, User

        ops = User.objects.create_superuser("ops", password="Garden123")
        device = TOTPDevice.objects.create(user=ops, name="默认验证器", confirmed=True)
        Group.objects.bulk_create([Group(name=f"养护组{i:02d}") for i in range(16)])
        self.start_browser()
        self.name.fill("ops")
        self.password.fill("Garden123")
        self.button("登录").click()
        self.page.locator("#totp-code").fill(totp_code(device))
        self.button("验证").click()
        self.button("权限管理").click()
        self.page.get_by_role("link", name="账号资料").click()
        expect(self.page.get_by_role("heading", name="账号资料", exact=True)).to_be_visible()
        expect(self.button("权限管理")).to_have_attribute("aria-current", "page")
        self.page.get_by_role("link", name="返回用户账号列表", exact=False).click()
        self.button("角色与权限").click()
        self.page.get_by_label("搜索", exact=True).fill("养护组")
        self.button("查询").click()
        self.button("下一页").click()
        self.page.get_by_role("link", name="角色权限").click()
        expect(self.page.get_by_role("heading", name="角色权限")).to_be_visible()
        self.assertTrue(self.page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        self.page.set_viewport_size({"width":1280, "height":800})
        expect(self.button("管理工作台")).to_be_visible()
        self.page.locator("input[name=_save]").click()
        expect(self.page.get_by_label("搜索", exact=True)).to_have_value("养护组")
        expect(self.page.get_by_text("第 2 / 2 页")).to_be_visible()

    def test_login_entry_and_errors(self):
        """空库也显示登录，输入和服务端错误可直接看到。"""
        self.start_browser()
        expect(self.page.get_by_role("heading", name="账号登录")).to_be_visible()
        self.button("登录").click()
        expect(self.page.locator("#name-feedback")).to_have_text("请输入登录账号。")
        expect(self.feedback).to_have_text("请输入密码。")
        self.name.fill("观测员")
        self.password.fill("123")
        expect(self.feedback).to_contain_text("8 位")
        expect(self.feedback).to_contain_text("纯数字")
        self.button("登录").click()
        expect(self.page.get_by_role("alert")).to_contain_text("请先注册")
        self.button("注册账号").click()
        self.password.fill("orchid01")
        self.button("注册并登录").click()
        expect(self.page.get_by_role("heading", name="绿植档案")).to_be_visible()
        self.button("账号设置").click()
        self.button("退出登录").click()
        self.page.goto(self.live_server_url + "/admin/")
        self.name.fill("观测员")
        self.password.fill("wrong-password")
        self.button("登录").click()
        expect(self.page.get_by_role("alert")).to_contain_text("用户名或密码有误")
        expect(self.name).to_have_value("观测员")
        self.password.fill("orchid01")
        self.button("登录").click()
        expect(self.page.get_by_role("heading", name="绿植档案")).to_be_visible()

        expect(self.button("管理工作台")).to_have_count(0)
        self.assertEqual(self.page.request.get(self.live_server_url + "/api/stats").status, 403)

    def test_limited_staff_home(self):
        """只具后台身份的账号从首页登录后看到工作台，刷新保留角色。"""
        from django.contrib.auth.models import User

        limited = User.objects.create_user("limited", password="Garden123", is_staff=True)
        device = TOTPDevice.objects.create(user=limited, name="默认验证器", confirmed=False)
        self.start_browser()
        self.name.fill("limited")
        self.password.fill("Garden123")
        self.button("登录").click()
        expect(self.page.get_by_role("heading", name="绑定管理员验证器")).to_be_visible()
        self.page.locator("#totp-code").fill(totp_code(device))
        self.button("验证并绑定").click()
        expect(self.page.get_by_role("heading", name="保存一次性恢复码")).to_be_visible()
        expect(self.page.locator(".recovery-codes li")).to_have_count(10)
        self.button("我已保存，进入工作台").click()
        heading = self.page.get_by_role("heading", name="管理工作台")
        expect(heading).to_be_visible()
        self.page.reload()
        expect(heading).to_be_visible()
        expect(self.button("统计")).to_have_count(0)
        self.assertEqual(self.page.request.get(self.live_server_url + "/api/stats").status, 403)

    def test_registration_and_profile_feedback(self):
        """在实际页面验收最大值、粘贴完整输入、注册和改密按钮。"""
        self.start_browser()
        self.button("注册账号").click()
        self.name.fill("植株记录员")
        maximum = "Aa" * 6
        self.password.fill("plant!123")
        expect(self.feedback).to_contain_text("只能包含英文字母和数字")
        self.password.fill(maximum + "甲")
        expect(self.feedback).to_contain_text("最多允许 12 位")
        self.button("注册并登录").click()
        expect(self.password).to_have_value(maximum + "甲")
        self.password.fill(maximum)
        self.button("注册并登录").click()
        expect(self.page.get_by_role("heading", name="绿植档案")).to_be_visible()
        self.button("个人中心").click()
        expect(self.page.get_by_text("修改密码", exact=True)).to_have_count(0)
        self.button("账号设置").click()
        self.page.get_by_text("修改密码", exact=True).click()
        new = self.page.get_by_label("新密码", exact=True)
        new.fill("123")
        note = self.page.locator("#new-password-feedback")
        expect(note).to_contain_text("8 位")
        expect(note).to_contain_text("纯数字")
        new.fill(maximum + "乙")
        expect(note).to_contain_text("最多允许 12 位")
        self.page.get_by_label("原密码", exact=True).fill(maximum)
        self.button("保存资料").click()
        expect(new).to_have_value(maximum + "乙")
        new.fill("bamboo08")
        self.button("保存资料").click()
        expect(self.page.get_by_role("status")).to_have_text("已保存")
        self.button("退出登录").click()
        self.name.fill("植株记录员")
        self.password.fill("bamboo08")
        self.button("登录").click()
        expect(self.page.get_by_role("heading", name="绿植档案")).to_be_visible()

    def test_export_and_delete_account(self):
        """页面可下载本人数据，登录后经密码与确认文本删除账号。"""
        self.start_browser()
        self.button("注册账号").click()
        self.name.fill("数据导出员")
        self.password.fill("garden08")
        self.button("注册并登录").click()
        expect(self.page.get_by_role("heading", name="绿植档案")).to_be_visible()
        self.button("个人中心").click()
        self.button("账号设置").click()
        with self.page.expect_download() as download_info:
            self.button("导出账号数据").click()
        download = download_info.value
        payload = json.loads(Path(download.path()).read_text(encoding="utf-8"))
        self.assertEqual(payload["account"]["login_name"], "数据导出员")
        expect(self.page.get_by_role("status")).to_have_text("已导出账号数据。")

        self.page.locator("details summary").filter(has_text="删除账号").click()
        self.page.get_by_label("当前密码", exact=True).fill("garden08")
        self.page.get_by_label("输入“删除账号”确认", exact=True).fill("删除账号")
        self.button("永久删除账号").click()
        expect(self.page.get_by_role("heading", name="账号登录")).to_be_visible()
        self.assertEqual(self.page.request.get(self.live_server_url + "/api/account/export").status, 401)
        self.name.fill("数据导出员")
        self.password.fill("garden08")
        self.button("登录").click()
        expect(self.page.locator(".server-error")).to_be_visible()

    def test_same_name_registration(self):
        """浏览器可连续注册同名账号，展示专属登录账号并用于重新登录。"""
        self.start_browser()
        for _ in range(2):
            self.button("注册账号").click()
            self.name.fill("叶子")
            self.password.fill("password")
            self.button("注册并登录").click()
            expect(self.page.get_by_role("heading", name="绿植档案")).to_be_visible()
            if _ == 1:
                handle = self.page.get_by_role("note").locator("strong").inner_text()
                self.assertNotEqual(handle, "叶子")
            self.button("账号设置").click()
            self.button("退出登录").click()
        self.name.fill(handle)
        self.password.fill("password")
        self.button("登录").click()
        expect(self.page.get_by_role("note")).to_contain_text(handle)

    def test_change_and_remove_avatar(self):
        """头像应用于账号入口，刷新后保留，移除后回到文字头像。"""
        from .tests import photograph

        self.start_browser()
        self.button("注册账号").click()
        self.name.fill("养护观察员")
        self.password.fill("garden08")
        self.button("注册并登录").click()
        avatar = self.button("账号设置")
        avatar.click()
        picker = self.page.get_by_label("选择头像图片")
        for leaves in (0, 3):
            picker.set_input_files(
                {
                    "name": "plant.png",
                    "mimeType": "image/png",
                    "buffer": photograph(leaves).read(),
                }
            )
            self.button("保存头像").click()
            expect(self.page.get_by_role("status")).to_have_text("头像已保存")
            expect(avatar.locator("img")).to_be_visible()
            avatar.locator("img").evaluate("(image) => image.decode()")
        self.page.reload()
        avatar.click()
        expect(self.page.get_by_alt_text("当前头像")).to_be_visible()
        self.button("移除头像").click()
        expect(self.page.get_by_role("status")).to_have_text("头像已移除")
        expect(avatar.locator("img")).to_have_count(0)

    def test_capture_frame_confirmation(self):
        """重新选图时失效旧框，普通建档入口使用已确认的区域。"""
        self.start_browser()
        from .tests import photograph

        self.button("注册账号").click()
        self.name.fill("框选测试")
        self.password.fill("garden08")
        self.button("注册并登录").click()
        self.button("＋ 建立档案").click()
        self.page.get_by_label("植物名称").fill("测试盆栽")
        picker = self.page.locator("input[type=file]")
        photo = {
            "name": "crop.png",
            "mimeType": "image/png",
            "buffer": photograph().read(),
        }
        picker.set_input_files(photo)
        confirm = self.page.get_by_role("checkbox", name="使用当前取景框")
        expect(confirm).not_to_be_checked()
        self.button("保存").click()
        expect(self.page.get_by_role("dialog")).to_be_visible()
        img = self.page.get_by_alt_text("待分析照片")
        img.scroll_into_view_if_needed()
        bounds = img.bounding_box()
        x, y = bounds["x"], bounds["y"]
        self.page.mouse.move(x + bounds["width"] * 0.1, y + bounds["height"] * 0.1)
        self.page.mouse.down()
        self.page.mouse.move(x + bounds["width"] * 0.9, y + bounds["height"] * 0.9)
        self.page.mouse.up()
        expect(confirm).to_be_checked()
        picker.set_input_files({**photo, "name": "another.png"})
        expect(confirm).not_to_be_checked()
        confirm.check()
        self.button("保存").click()
        expect(self.page.get_by_role("heading", name="测试盆栽")).to_be_visible()

    def test_observation_comparison(self):
        """从真实接口准备同株历史，移动端切换时间并核对报告与基线边界。"""
        self.start_browser()
        from pathlib import Path

        from .tests import photograph

        self.button("注册账号").click()
        self.name.fill("影像对照")
        self.password.fill("garden08")
        self.button("注册并登录").click()
        expect(self.page.get_by_role("heading", name="绿植档案")).to_be_visible()
        csrf = next(
            c["value"] for c in self.page.context.cookies() if c["name"] == "csrftoken"
        )
        folder = os.getenv("GARDEN_COMPARISON_PHOTOS")
        url = self.live_server_url + "/api/plants"
        for i in range(5):
            # 可选实拍复跑沿用文件名观测日，同图复用专门检验基线版本切换。
            day = 1 if i in (0, 3) else 2
            photo = (
                (Path(folder) / f"10.{day}.jpg").read_bytes()
                if folder
                else photograph().read()
            )
            result = self.page.request.post(
                url,
                headers={"X-CSRFToken": csrf},
                multipart={
                    "name": "试验植株",
                    "taken": f"2025-10-0{day}T12:00:0{i}"
                    if i < 3
                    else f"2025-10-0{i}T12:00:00",
                    "base": "1" if i == 3 else "0",
                    "image": {
                        "name": "leaf.jpg" if folder else "leaf.png",
                        "mimeType": "image/jpeg" if folder else "image/png",
                        "buffer": photo,
                    },
                },
            )
            self.assertTrue(result.ok, result.text())
            if not i:
                url += f"/{result.json()['id']}/observations"
        self.page.reload()
        self.page.locator(".cards").get_by_role("button", name="试验植株").click()
        self.page.get_by_role("combobox", name="指标").select_option("brown")
        expect(self.page.get_by_role("img", name="褐变比例时间曲线")).to_be_visible()
        self.page.get_by_label("开始日期").fill("2025-10-03")
        self.page.get_by_label("结束日期").fill("2025-10-03")
        expect(
            self.page.get_by_text("所选日期内暂无此指标的有效观测。")
        ).to_be_visible()
        self.button("健康基线 · 2025-10-03").click()
        expect(self.page.locator("#report h2")).to_have_text("健康基线")
        self.page.get_by_label("结束日期").fill("2025-10-02")
        expect(
            self.page.get_by_text("结束日期应在开始日期当天或之后。")
        ).to_be_visible()
        self.button("清除日期筛选").click()
        expect(self.page.get_by_role("img", name="褐变比例时间曲线")).to_be_visible()
        area = self.page.get_by_role("article", name="双日影像对照")
        expect(area.get_by_role("status")).to_have_text("基线照片仅作参照。")
        area.get_by_label("较早拍摄").select_option("1")
        expect(area.get_by_role("status")).to_contain_text("版本不同")
        area.get_by_label("较晚拍摄").select_option("2")
        expect(area.get_by_role("status")).to_have_text("两次评分相同。")
        expect(area.get_by_role("table", name="两日视觉指标变化")).to_contain_text(
            "冠层覆盖率"
        )
        self.button("较早记录详情").click()
        first = area.locator("img").first
        self.assertEqual(
            self.page.get_by_alt_text("拍摄原图").get_attribute("src"),
            first.get_attribute("src"),
        )
        self.assertTrue(
            self.page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        )

    def test_care_task_to_followup(self):
        """从待拍开始，经预警处置走到复测上传，再核对任务消失。"""
        self.start_browser()
        from concurrent.futures import ThreadPoolExecutor
        from datetime import datetime, time, timedelta

        from django.contrib.auth.models import User
        from django.utils import timezone

        from .models import Plant
        from .services import store
        from .tests import photograph
        from .vision import inspect_photo

        today = timezone.localdate()
        db = ThreadPoolExecutor(max_workers=1)
        from django.db import connections

        self.addCleanup(db.shutdown)
        self.addCleanup(lambda: db.submit(connections.close_all).result())

        def create_fixtures():
            owner = User.objects.create_user("task-owner", password="garden08")
            plant = Plant.objects.create(
                owner=owner, name="绿萝", interval=4, due=today
            )
            Plant.objects.create(
                owner=User.objects.create_user("someone-else"),
                name="其他用户薄荷",
                due=today,
            )
            from .models import Action

            mint = Plant.objects.create(owner=owner, name="薄荷", due=today)
            store(
                mint,
                timezone.now(),
                inspect_photo(photograph(), (0.025, 0.025, 0.95, 0.95)),
                True,
            )
            Action.objects.create(plant=mint, note="移至窗边")
            return plant

        plant = db.submit(create_fixtures).result()

        def capture(days_ago, yellow=0, baseline=False, brown=0):
            when = timezone.make_aware(
                datetime.combine(today - timedelta(days=days_ago), time(0))
            )
            image = inspect_photo(
                photograph(yellow, brown=brown), (0.025, 0.025, 0.95, 0.95)
            )
            return db.submit(store, plant, when, image, baseline).result()

        capture(5, baseline=True)
        self.name.fill("task-owner")
        self.password.fill("garden08")
        self.button("登录").click()
        tasks = self.page.get_by_role("region", name="养护任务")
        expect(tasks).not_to_contain_text("其他用户薄荷")
        self.button("绿萝 上传照片").click()
        expect(self.page.get_by_role("heading", name="上传观测")).to_be_visible()
        self.button("关闭").click()
        care = self.page.get_by_role("article", name="日常养护")
        care.get_by_label("养护类型").select_option("移位")
        care.get_by_label("备注（可选）").fill("移到明亮窗边")
        self.button("记录养护").click()
        expect(care).to_contain_text("移到明亮窗边")
        expect(self.page.get_by_role("list", name="时间轴事件")).to_contain_text(
            "移到明亮窗边"
        )
        care.get_by_label("暂缓至").fill(today.isoformat())
        self.button("暂缓拍摄提醒").click()
        expect(care).to_contain_text("含当天")
        self.button("← 全部档案").click()
        expect(tasks.get_by_role("button", name="绿萝 上传照片")).to_have_count(0)
        self.button("个人中心").click()
        history = self.page.get_by_role("article", name="养护历史")
        history.get_by_label("选择植物").select_option(str(plant.pk))
        history.get_by_label("记录类型").select_option("日常养护")
        expect(history).to_contain_text("移位 · 移到明亮窗边")
        self.button("管理该株养护").click()
        self.button("恢复拍摄提醒").click()
        expect(care).to_contain_text("拍摄提醒已启用")
        capture(3, yellow=5)
        capture(2, yellow=5, brown=5)
        self.page.reload()
        self.button("绿萝 查看预警").click()
        timeline = self.page.get_by_role("list", name="预警事件时间线")
        expect(timeline).to_contain_text("首次触发")
        expect(timeline).to_contain_text("预警升级")
        self.button("查看预警升级报告").click()
        expect(self.page.locator("#report h2")).to_contain_text("严重")
        latest = self.page.get_by_role("article", name="最新评分分析")
        expect(latest).to_contain_text("黄化比例")
        expect(latest).to_contain_text("褐变比例")
        expect(latest).to_contain_text("冠层覆盖率")
        expect(latest).to_contain_text("20 / 100")
        expect(latest).to_contain_text("当前评分与预警依据一致")
        expect(latest.locator(".scores dd strong").first).not_to_have_text("40")
        expect(latest.get_by_role("button", name="查看原图与报告")).to_be_visible()
        self.page.get_by_label("处置记录").fill("调整位置，继续拍照观察")
        self.button("保存处置").click()
        expect(self.page.get_by_text("待复测", exact=True)).to_be_visible()
        expect(timeline).to_contain_text("调整位置，继续拍照观察")
        expect(self.page.get_by_text("已记录处置，等待新的有效观测。")).to_be_visible()
        expect(self.page.get_by_role("list", name="时间轴事件")).to_contain_text(
            "养护处置"
        )
        expect(self.page.get_by_role("list", name="时间轴事件")).to_contain_text(
            "调整位置，继续拍照观察"
        )
        self.button("← 全部档案").click()
        self.button("绿萝 拍照复测").click()
        expect(self.page.get_by_role("heading", name="上传观测")).to_be_visible()
        self.assertTrue(
            self.page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        )
        capture(1)
        capture(0)
        self.page.reload()
        expect(tasks).to_contain_text("暂无到期拍摄")
        self.page.locator(".cards").get_by_role("button", name="绿萝").click()
        self.page.get_by_text("已结束", exact=True).click()
        expect(timeline).to_contain_text("后续观测")
        expect(
            self.page.get_by_text("相对首次触发，评分上升", exact=False)
        ).to_be_visible()

        # 从个人中心重走同一段历史，并核对切株后失去原图的处置记录。
        self.button("个人中心").click()
        history = self.page.get_by_role("article", name="养护历史")
        plant_picker = history.get_by_label("选择植物")
        expect(plant_picker).not_to_contain_text("其他用户薄荷")
        plant_picker.select_option(str(plant.pk))
        history.get_by_label("记录类型").select_option("预警")
        expect(history).to_contain_text("关注预警 · 已结束")
        history.get_by_label("记录类型").select_option("处置")
        expect(history).to_contain_text("调整位置，继续拍照观察")
        history.get_by_role("button", name="查看关联报告").click()
        expect(self.page.locator("#report h2")).to_contain_text("严重")
        expect(self.page.get_by_role("article", name="最新评分分析")).to_contain_text(
            "100 / 100"
        )
        expect(self.page.locator("#report")).to_contain_text("20 / 100")
        expect(self.page.locator("#report")).to_contain_text("评分与预警依据一致")
        self.button("个人中心").click()
        mint = plant_picker.locator("option", has_text="薄荷").get_attribute("value")
        plant_picker.select_option(mint)
        history.get_by_label("记录类型").select_option("处置")
        expect(history).to_contain_text("关联影像已移除")
        expect(history).to_contain_text("移至窗边")
        expect(history.get_by_role("button", name="查看关联报告")).to_have_count(0)
        history.get_by_label("记录类型").select_option("预警")
        expect(history).to_contain_text("这株植物暂无此类记录。")
