from django.conf import settings
from django.core.mail import send_mail
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from monitor.models import MailPreference, Notice, Plant


class Command(BaseCommand):
    help = "为到期植物生成站内拍摄提醒；重复执行自动去重"

    def handle(self, **options):
        """以植物及计划日期为键，兼容定时器重试。"""
        today = timezone.localdate()
        for plant in Plant.objects.filter(due__lte=today).exclude(
            reminders_paused_until__gte=today
        ):
            Notice.objects.get_or_create(
                plant=plant,
                key=f"due-{plant.due}",
                defaults={"text": f"{plant.name} 到了拍摄日期，可以对照基线记录近况。"},
            )

        if not settings.EMAIL_HOST:
            return
        for pref in MailPreference.objects.filter(verified=True).select_related("user"):
            if pref.email != pref.user.email:
                continue
            pending = Notice.objects.filter(
                plant__owner=pref.user,
                emailed=False,
                created__gte=pref.issued or pref.user.date_joined,
            ).exclude(key__startswith="due-", plant__reminders_paused_until__gte=today)
            for pk in pending.values_list("pk", flat=True):
                with transaction.atomic():
                    message = (
                        Notice.objects.select_for_update()
                        .filter(pk=pk, emailed=False)
                        .first()
                    )
                    if message is None:
                        continue
                    try:
                        send_mail("植序 · 养护提醒", message.text, None, [pref.email])
                    except OSError:
                        self.stderr.write(f"通知 {pk} 邮件投递失败，下次重试")
                        continue
                    message.emailed = True
                    message.save(update_fields=["emailed"])
