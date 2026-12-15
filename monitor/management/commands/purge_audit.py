"""清理超过保留期的审计事件；只有这个运维命令可以绕过只追加保护。"""

from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from monitor.models import AuditEvent


class Command(BaseCommand):
    help = "清理超过保留期的审计事件，默认保留 180 天"

    def add_arguments(self, parser):
        parser.add_argument(
            "--days", type=int, default=180, help="保留天数，默认 180 天"
        )
        parser.add_argument(
            "--dry-run", action="store_true", help="只统计到期数量，不删除"
        )

    def handle(self, *args, **options):
        days = options["days"]
        if days < 1:
            raise ValueError("保留天数必须大于 0。")
        cutoff = timezone.now() - timedelta(days=days)
        events = AuditEvent.objects.filter(created_at__lt=cutoff)
        count = events.count()
        if options["dry_run"]:
            self.stdout.write(
                self.style.WARNING(f"预演：{count} 条审计事件已超过 {days} 天，未删除。")
            )
            return
        if count:
            events._raw_delete(events.db)
        self.stdout.write(
            self.style.SUCCESS(f"已清理 {count} 条超过 {days} 天的审计事件。")
        )
