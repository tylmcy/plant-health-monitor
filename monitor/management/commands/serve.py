import logging
import threading

from django.core.management import call_command
from django.core.management.commands.runserver import Command as RunServer
from django.db import close_old_connections

logger = logging.getLogger(__name__)


class Command(RunServer):
    help = "启动本地界面并每分钟扫描到期提醒"

    def handle(self, *args, **options):
        """开发演示单进程运行，退出时停止提醒线程。"""
        stop = threading.Event()

        def schedule():
            while not stop.is_set():
                try:
                    close_old_connections()
                    call_command("remind")
                except Exception:
                    logger.exception("提醒任务失败，将在下一分钟重试")
                finally:
                    close_old_connections()
                stop.wait(60)

        worker = threading.Thread(target=schedule, daemon=True)
        worker.start()
        try:
            options["use_reloader"] = False
            # 静态资源由 staticfiles 版 runserver 提供。
            call_command(
                "runserver",
                options["addrport"] or "127.0.0.1:8000",
                use_reloader=False,
                verbosity=options["verbosity"],
            )
        finally:
            stop.set()
