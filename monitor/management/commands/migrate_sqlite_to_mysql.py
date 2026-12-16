"""把现有 SQLite 业务数据复制到已迁移的空 MySQL 库，并做完整性校验。"""

import hashlib
import sqlite3
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction


TABLE_ORDER = (
    "django_content_type",
    "auth_permission",
    "auth_group",
    "auth_user",
    "auth_group_permissions",
    "auth_user_groups",
    "auth_user_user_permissions",
    "django_admin_log",
    "django_session",
    "otp_totp_totpdevice",
    "monitor_plant",
    "monitor_observation",
    "monitor_photo",
    "monitor_alert",
    "monitor_action",
    "monitor_notice",
    "monitor_mailpreference",
    "monitor_registrationname",
    "monitor_accountavatar",
    "monitor_recoverycode",
    "monitor_auditevent",
)
GENERATED_TABLES = frozenset({"django_content_type", "auth_permission"})


def _q(name):
    return "`" + name.replace("`", "``") + "`"


class Command(BaseCommand):
    help = "复制 SQLite 业务数据到当前 MySQL 数据库，并校验行数、外键、影像哈希和自增。"

    def add_arguments(self, parser):
        parser.add_argument(
            "--source",
            default=str(Path(settings.BASE_DIR) / "db.sqlite3"),
            help="SQLite 源文件路径，默认项目根目录的 db.sqlite3",
        )
        parser.add_argument(
            "--yes",
            action="store_true",
            help="确认执行写入（目标库必须已 migrate）",
        )
        parser.add_argument(
            "--force",
            action="store_true",
            help="目标库已有业务数据时，清空后重新复制",
        )

    def handle(self, *args, **options):
        if connection.vendor != "mysql":
            raise CommandError(
                "目标数据库必须是 MySQL；请先设置 DATABASE_URL 或 GARDEN_DB_ENGINE=mysql"
            )
        if not options["yes"]:
            raise CommandError("这是写入操作，确认迁移请加 --yes")
        source = Path(options["source"]).expanduser().resolve()
        if not source.is_file():
            raise CommandError(f"找不到 SQLite 源库：{source}")

        self._check_timezone()
        with connection.cursor() as target:
            target_migrations = self._migrations(target)
        src = sqlite3.connect(f"{source.as_uri()}?mode=ro", uri=True)
        try:
            source_migrations = self._migrations(src.cursor())
            if source_migrations != target_migrations:
                raise CommandError("SQLite 与 MySQL 的迁移记录不一致，请先确认两边代码版本")
            self._preflight(src, options["force"])
            with transaction.atomic():
                self._copy(src)
                self._verify(src)
        finally:
            src.close()
        self.stdout.write(self.style.SUCCESS(f"迁移完成，源库保持只读：{source}"))

    def _migrations(self, cursor):
        cursor.execute("SELECT app, name FROM django_migrations")
        return set(cursor.fetchall())

    def _check_timezone(self):
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT CONVERT_TZ('2026-01-01 12:00:00', 'UTC', 'Asia/Shanghai')"
            )
            if cursor.fetchone()[0] is None:
                raise CommandError(
                    "MySQL 未加载时区表；请先运行："
                    "mysql_tzinfo_to_sql /usr/share/zoneinfo | mysql -u root mysql"
                )

    def _columns(self, src, table):
        source_cols = [row[1] for row in src.execute(f"PRAGMA table_info({_q(table)})")]
        with connection.cursor() as cursor:
            target_cols = [
                f.name
                for f in connection.introspection.get_table_description(cursor, table)
            ]
        if set(source_cols) != set(target_cols):
            raise CommandError(f"表 {table} 的列不一致，不能直接复制")
        return source_cols

    def _count(self, src, table):
        source_count = src.execute(f"SELECT COUNT(*) FROM {_q(table)}").fetchone()[0]
        with connection.cursor() as cursor:
            cursor.execute(f"SELECT COUNT(*) FROM {_q(table)}")
            target_count = cursor.fetchone()[0]
        return source_count, target_count

    def _preflight(self, src, force):
        for table in TABLE_ORDER:
            self._columns(src, table)
            source_count, target_count = self._count(src, table)
            if (
                table not in GENERATED_TABLES
                and target_count
                and not force
            ):
                raise CommandError(
                    f"目标库 {table} 已有 {target_count} 行；确认覆盖请加 --force"
                )
            self.stdout.write(f"预检 {table}: 源 {source_count} 行")

    def _copy(self, src):
        with transaction.atomic():
            with connection.cursor() as target:
                target.execute("SET FOREIGN_KEY_CHECKS=0")
                try:
                    for table in TABLE_ORDER:
                        target.execute(f"DELETE FROM {_q(table)}")
                    for table in TABLE_ORDER:
                        self._copy_table(src, target, table)
                    target.execute("SET FOREIGN_KEY_CHECKS=1")
                except Exception:
                    target.execute("SET FOREIGN_KEY_CHECKS=1")
                    raise

    def _copy_table(self, src, target, table):
        columns = self._columns(src, table)
        col_sql = ", ".join(_q(c) for c in columns)
        row_sql = ", ".join(["%s"] * len(columns))
        source_cursor = src.execute(f"SELECT {col_sql} FROM {_q(table)}")
        while True:
            rows = source_cursor.fetchmany(5)
            if not rows:
                break
            target.executemany(
                f"INSERT INTO {_q(table)} ({col_sql}) VALUES ({row_sql})", rows
            )
        self.stdout.write(f"复制 {table}: {src.execute(f'SELECT COUNT(*) FROM {_q(table)}').fetchone()[0]} 行")

    def _verify(self, src):
        for table in TABLE_ORDER:
            source_count, target_count = self._count(src, table)
            if source_count != target_count:
                raise CommandError(
                    f"{table} 行数不一致：源 {source_count}，目标 {target_count}"
                )
        fk_count = self._verify_foreign_keys()
        image_count = self._verify_images(src)
        self._verify_auto_increment(src)
        self.stdout.write(
            self.style.SUCCESS(
                f"校验通过：{len(TABLE_ORDER)} 张表行数一致，{fk_count} 个外键无孤儿，"
                f"{image_count} 张影像哈希一致，自增主键正常"
            )
        )

    def _verify_foreign_keys(self):
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT TABLE_NAME, CONSTRAINT_NAME, COLUMN_NAME,
                       REFERENCED_TABLE_NAME, REFERENCED_COLUMN_NAME
                FROM information_schema.KEY_COLUMN_USAGE
                WHERE TABLE_SCHEMA = DATABASE() AND REFERENCED_TABLE_NAME IS NOT NULL
                ORDER BY TABLE_NAME, CONSTRAINT_NAME, ORDINAL_POSITION
                """
            )
            rows = cursor.fetchall()
        grouped = {}
        for table, constraint, column, ref_table, ref_column in rows:
            grouped.setdefault((table, constraint, ref_table), []).append(
                (column, ref_column)
            )
        for (table, constraint, ref_table), pairs in grouped.items():
            join = " AND ".join(
                f"t.{_q(column)} = r.{_q(ref_column)}"
                for column, ref_column in pairs
            )
            nonnull = " AND ".join(
                f"t.{_q(column)} IS NOT NULL" for column, _ in pairs
            )
            missing = " OR ".join(
                f"r.{_q(ref_column)} IS NULL" for _, ref_column in pairs
            )
            with connection.cursor() as cursor:
                cursor.execute(
                    f"SELECT COUNT(*) FROM {_q(table)} t LEFT JOIN {_q(ref_table)} r "
                    f"ON {join} WHERE {nonnull} AND ({missing})"
                )
                if cursor.fetchone()[0]:
                    raise CommandError(f"外键校验失败：{table} -> {ref_table}")
        return len(rows)

    def _verify_images(self, src):
        source_cursor = src.execute(
            "SELECT id, original, overlay FROM monitor_photo ORDER BY id"
        )
        count = 0
        with connection.chunked_cursor() as target:
            target.execute(
                "SELECT id, original, overlay FROM monitor_photo ORDER BY id"
            )
            while True:
                source_row = source_cursor.fetchone()
                target_row = target.fetchone()
                if source_row is None or target_row is None:
                    if source_row is not None or target_row is not None:
                        raise CommandError("影像记录数量不一致")
                    break
                if source_row[0] != target_row[0]:
                    raise CommandError("影像主键不一致")
                for source_blob, target_blob in (
                    (source_row[1], target_row[1]),
                    (source_row[2], target_row[2]),
                ):
                    source_hash = (
                        hashlib.sha256(source_blob).hexdigest()
                        if source_blob is not None
                        else None
                    )
                    target_hash = (
                        hashlib.sha256(target_blob).hexdigest()
                        if target_blob is not None
                        else None
                    )
                    if source_hash != target_hash:
                        raise CommandError(f"影像哈希不一致：photo {source_row[0]}")
                count += 1
        return count

    def _verify_auto_increment(self, src):
        for table in TABLE_ORDER:
            if "id" not in self._columns(src, table):
                continue
            with connection.cursor() as cursor:
                cursor.execute(f"SELECT COALESCE(MAX(id), 0) FROM {_q(table)}")
                max_id = cursor.fetchone()[0]
                if not max_id:
                    continue
                cursor.execute(
                    "SELECT AUTO_INCREMENT FROM information_schema.TABLES "
                    "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s",
                    [table],
                )
                auto = cursor.fetchone()[0]
                if auto is None or auto <= max_id:
                    raise CommandError(
                        f"{table} 自增主键异常：max(id)={max_id}, AUTO_INCREMENT={auto}"
                    )
