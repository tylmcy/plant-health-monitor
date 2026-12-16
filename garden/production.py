"""单机生产配置；由反向代理终止 TLS，秘密和数据路径显式注入。"""

import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

from .env import load_env

load_env(Path(__file__).resolve().parent.parent / ".env")

# 导入基础配置前检查，避免生产环境意外生成本地密钥。
for name in (
    "DJANGO_SECRET_KEY",
    "DJANGO_ALLOWED_HOSTS",
    "GARDEN_RATE_DB",
):
    if not os.environ.get(name):
        raise ImproperlyConfigured(f"生产环境必须设置 {name}")
if not any(
    os.environ.get(name) for name in ("DATABASE_URL", "GARDEN_DB", "GARDEN_DB_NAME")
):
    raise ImproperlyConfigured("生产环境必须设置 DATABASE_URL（或 GARDEN_DB / GARDEN_DB_NAME）")
if len(os.environ["DJANGO_SECRET_KEY"]) < 50:
    raise ImproperlyConfigured("生产密钥至少 50 个字符")
if "*" in os.environ["DJANGO_ALLOWED_HOSTS"]:
    raise ImproperlyConfigured("生产域名不可使用通配符")

from .settings import *

DEBUG = False
RATE_LIMIT_ENABLED = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_SSL_REDIRECT = True
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
# Gunicorn 仅绑定回环地址，Nginx 必须覆盖此头，源站端口不得公开。
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
RATE_TRUSTED_PROXIES = ["127.0.0.1/32", "::1/128"]
MIDDLEWARE.insert(1, "whitenoise.middleware.WhiteNoiseMiddleware")
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}
