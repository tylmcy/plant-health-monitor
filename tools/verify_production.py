"""在临时数据库中启动真实 Gunicorn，任何验收失败均以非零状态退出。"""

import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(*args, env):
    return subprocess.run(
        [sys.executable, "manage.py", *args],
        cwd=ROOT,
        env=env,
        check=False,
        capture_output=True,
        text=True,
    )


def verify():
    """检查启动约束、部署检查、重定向、就绪接口和构建后的真实资源。"""
    with tempfile.TemporaryDirectory() as folder:
        env = {
            **os.environ,
            "DJANGO_SETTINGS_MODULE": "garden.production",
            "DJANGO_SECRET_KEY": secrets.token_urlsafe(60),
            "DJANGO_ALLOWED_HOSTS": "127.0.0.1",
            "GARDEN_DB": folder + "/db.sqlite3",
            "DATABASE_URL": "",
            "REDIS_URL": "redis://127.0.0.1:6379/0",
        }
        for missing in (
            "DJANGO_SECRET_KEY",
            "DJANGO_ALLOWED_HOSTS",
            "GARDEN_DB",
            "REDIS_URL",
        ):
            invalid = dict(env)
            invalid.pop(missing)
            assert run("check", env=invalid).returncode != 0, missing
        for args in (
            ("migrate", "--noinput"),
            ("collectstatic", "--noinput"),
            ("check", "--deploy", "--fail-level", "WARNING"),
        ):
            result = run(*args, env=env)
            assert result.returncode == 0, result.stdout + result.stderr
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "gunicorn",
                "garden.wsgi:application",
                "--bind",
                f"127.0.0.1:{port}",
                "--workers",
                "2",
            ],
            cwd=ROOT,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        try:

            def get(path):
                request = urllib.request.Request(
                    f"http://127.0.0.1:{port}" + path,
                    headers={"X-Forwarded-Proto": "https"},
                )
                return urllib.request.urlopen(request, timeout=3)

            for _ in range(50):
                try:
                    with get("/health/ready") as response:
                        assert response.status == 200
                        assert json.load(response) == {"status": "ok"}
                    break
                except (OSError, urllib.error.URLError):
                    if process.poll() is not None:
                        raise RuntimeError(process.stderr.read().decode())
                    time.sleep(0.1)
            else:
                raise AssertionError("Gunicorn 启动超时")
            with get("/") as response:
                assert b'id="app"' in response.read()
            manifest = json.loads((ROOT / "frontend/dist/manifest.json").read_text())
            with get("/static/app/" + manifest["index.html"]["file"]) as response:
                assert response.status == 200 and len(response.read()) > 1000

            class NoRedirect(urllib.request.HTTPRedirectHandler):
                def redirect_request(self, *args):
                    return None

            try:
                urllib.request.build_opener(NoRedirect).open(
                    f"http://127.0.0.1:{port}/"
                )
                raise AssertionError("明文请求未重定向")
            except urllib.error.HTTPError as exc:
                assert exc.code == 301 and exc.headers["Location"].startswith(
                    "https://"
                )
            print(
                "PASS: 缺失配置拒绝、部署检查无警告、双进程 Gunicorn、就绪接口、首页、静态资源、HTTPS 重定向"
            )
        finally:
            process.terminate()
            process.wait(timeout=10)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("验收必须启用断言，禁止使用 -O")
    verify()
