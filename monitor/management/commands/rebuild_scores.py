"""按当前规则重算存量观测的评分、等级与预警，供口径调整后回填。"""

from django.core.management.base import BaseCommand
from django.db import transaction

from monitor.models import Observation, Plant
from monitor.services import rebuild


class Command(BaseCommand):
    help = "重算所有植物的评分、等级与预警；--dry-run 只统计变化"

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run", action="store_true", help="只统计将变化的记录，不写入数据库"
        )

    @transaction.atomic
    def handle(self, *args, **options):
        total = changed = 0
        for plant in Plant.objects.order_by("pk"):
            before = {
                row["pk"]: (row["score"], row["level"], row["trend"], row["deductions"])
                for row in Observation.objects.filter(plant=plant).values(
                    "pk", "score", "level", "trend", "deductions"
                )
            }
            rebuild(plant)
            after = {
                row["pk"]: (row["score"], row["level"], row["trend"], row["deductions"])
                for row in Observation.objects.filter(plant=plant).values(
                    "pk", "score", "level", "trend", "deductions"
                )
            }
            total += len(after)
            changed += sum(1 for pk in after if before.get(pk) != after[pk])

        if options["dry_run"]:
            transaction.set_rollback(True)
            self.stdout.write(
                self.style.WARNING(
                    f"预演：共 {total} 条观测，{changed} 条评分、等级或趋势将变化，未写入数据库。"
                )
            )
            return
        self.stdout.write(
            self.style.SUCCESS(
                f"已重算 {total} 条观测，{changed} 条评分、等级或趋势发生变化。"
            )
        )
