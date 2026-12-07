"""在专用空数据库中生成演示用图像与两类本机账号。"""

import os
from datetime import timedelta
from io import BytesIO
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import get_random_string
from PIL import Image, ImageDraw

from monitor.models import Action, Plant
from monitor.services import store
from monitor.vision import inspect_photo


def sample(yellow, brown):
    """生成叶色面积可控的教学图，并使用与用户上传相同的分析流程。"""
    image = Image.new("RGB", (280, 240), "#d7d4cf")
    draw = ImageDraw.Draw(image)
    for index in range(20):
        x, y = 36 + index % 5 * 42, 35 + index // 5 * 42
        color = (
            "#e8cf36"
            if index < yellow
            else "#ad652c"
            if index < yellow + brown
            else "#287840"
        )
        draw.ellipse((x, y, x + 39, y + 49), fill=color)
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return inspect_photo(
        SimpleUploadedFile("synthetic.png", buffer.getvalue()),
        (0.025, 0.025, 0.95, 0.95),
    )


class Command(BaseCommand):
    help = "仅在显式指定的空演示库中生成合成养护案例和随机登录凭据"

    def handle(self, **options):
        """一次性初始化；拒绝对已有用户和默认工作库执行写入。"""
        db = Path(settings.DATABASES["default"]["NAME"]).resolve()
        if (
            not os.getenv("GARDEN_DB")
            or db == (settings.BASE_DIR / "db.sqlite3").resolve()
        ):
            raise CommandError("请用 GARDEN_DB 指定独立演示库并先执行 migrate。")
        with transaction.atomic():
            if User.objects.exists() or Plant.objects.exists():
                raise CommandError("此库已有数据，初始化已停止。")
            user_pwd, admin_pwd = ["G7" + get_random_string(9) for _ in range(2)]
            owner = User.objects.create_user("demo-care", password=user_pwd)
            User.objects.create_superuser("demo-admin", password=admin_pwd)
            now = timezone.now()
            for name, sequence in (
                ("绿萝 · 合成预警", [(7, 0, 0), (5, 5, 0), (4, 5, 5)]),
                ("薄荷 · 合成恢复", [(8, 0, 0), (6, 5, 0), (3, 0, 0), (2, 0, 0)]),
            ):
                plant = Plant.objects.create(
                    owner=owner, name=name, interval=3, due=timezone.localdate()
                )
                for index, (days, yellow, brown) in enumerate(sequence):
                    taken = now - timedelta(days=days)
                    shot = store(plant, taken, sample(yellow, brown), index == 0)
                    if index == 1:
                        Action.objects.create(
                            plant=plant,
                            shot=shot,
                            created=taken + timedelta(minutes=30),
                            note="演示处置：调整位置，安排复测。",
                        )
        self.stdout.write(
            f"演示库已建立。仅在本机保存以下随机凭据。\ndemo-care  {user_pwd}\ndemo-admin  {admin_pwd}"
        )
