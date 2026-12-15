"""单机多进程共享的令牌桶，在会话和密码计算之前限制请求。"""

import ipaddress
import math
import sqlite3
import time

from django.conf import settings
from django.http import JsonResponse
from django.utils.crypto import salted_hmac

# 同一 IP+账号连续失败达到阈值后进入退避；成功登录后清零。
LOGIN_FAILURE_THRESHOLD = 5
LOGIN_BACKOFF_SECONDS = (30, 60, 120, 240, 480, 900)


def client_ip(request):
    """仅沿可信代理链从右向左寻找客户端，直连请求忽略转发头。"""
    networks = [ipaddress.ip_network(item) for item in settings.RATE_TRUSTED_PROXIES]
    try:
        peer = ipaddress.ip_address(request.META.get("REMOTE_ADDR", ""))
        if not any(peer in net for net in networks):
            return str(peer)
        chain = request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")
        for item in reversed(chain):
            peer = ipaddress.ip_address(item.strip())
            if not any(peer in net for net in networks):
                return str(peer)
        return str(peer)
    except ValueError:
        return "invalid"


def _bucket_table(conn):
    conn.execute(
        "CREATE TABLE IF NOT EXISTS buckets (key TEXT PRIMARY KEY, tokens REAL, updated REAL, expires REAL)"
    )


def _failure_table(conn):
    conn.execute(
        "CREATE TABLE IF NOT EXISTS login_failures (key TEXT PRIMARY KEY, failures INTEGER NOT NULL, locked_until REAL NOT NULL, updated REAL NOT NULL)"
    )


def _take(conn, rules, now):
    """在已开启的事务内计算并扣除全部桶；拒绝时不扣其他桶。"""
    conn.execute("DELETE FROM buckets WHERE expires <= ?", (now,))
    states, wait = [], 0
    for key, capacity, period in rules:
        row = conn.execute(
            "SELECT tokens, updated FROM buckets WHERE key=?", (key,)
        ).fetchone()
        rate = capacity / period
        tokens = (
            capacity
            if row is None
            else min(capacity, row[0] + max(0, now - row[1]) * rate)
        )
        wait = max(wait, math.ceil((1 - tokens) / rate))
        states.append((key, max(0, tokens - 1), now, now + period * 2))
    if wait <= 0:
        conn.executemany("INSERT OR REPLACE INTO buckets VALUES (?,?,?,?)", states)
    return max(0, wait)


def consume(path, rules, now=None):
    """一次事务计算并扣除全部桶；拒绝时不扣其他桶，过期状态及时回收。"""
    now = time.time() if now is None else now
    with sqlite3.connect(str(path), timeout=1, isolation_level=None) as conn:
        conn.execute("PRAGMA busy_timeout=1000")
        _bucket_table(conn)
        conn.execute("BEGIN IMMEDIATE")
        try:
            wait = _take(conn, rules, now)
            conn.commit()
            return wait
        except Exception:
            conn.rollback()
            raise


def _login_ids(ip, account):
    """账号标识在存储前哈希，避免把登录名和来源 IP 原样写进限流库。"""
    normalized = account.strip().casefold()
    pair = salted_hmac("rate-login", f"{ip}\x00{normalized}").hexdigest()
    account_id = salted_hmac("rate-account", normalized).hexdigest()
    return pair, account_id


def totp_attempt(ip):
    """限制同一来源对验证码/恢复码接口的高频尝试，成功与否都消耗额度。"""
    if not settings.RATE_LIMIT_ENABLED:
        return 0
    identity = salted_hmac("rate-totp", ip).hexdigest()
    return consume(
        settings.RATE_LIMIT_DB,
        [("totp:" + identity, *settings.RATE_LIMIT_POLICIES["totp"])],
    )


def login_attempt(ip, account, now=None):
    """登录前检查 IP+账号退避锁以及组合桶、账号慢速桶。

    返回值是建议的重试秒数；0 表示本次可以继续验证密码。
    """
    if not settings.RATE_LIMIT_ENABLED:
        return 0
    now = time.time() if now is None else now
    pair, account_id = _login_ids(ip, account)
    policy = settings.RATE_LIMIT_POLICIES
    rules = [
        ("login:" + pair, *policy["login"]),
        ("login-account:" + account_id, *policy["login_account"]),
    ]
    with sqlite3.connect(
        str(settings.RATE_LIMIT_DB), timeout=1, isolation_level=None
    ) as conn:
        conn.execute("PRAGMA busy_timeout=1000")
        _bucket_table(conn)
        _failure_table(conn)
        conn.execute("BEGIN IMMEDIATE")
        try:
            row = conn.execute(
                "SELECT locked_until FROM login_failures WHERE key=?", (pair,)
            ).fetchone()
            if row and row[0] > now:
                conn.rollback()
                return max(1, math.ceil(row[0] - now))
            wait = _take(conn, rules, now)
            conn.commit()
            return wait
        except Exception:
            conn.rollback()
            raise


def login_failure(ip, account, now=None):
    """记录一次凭据失败；达到阈值时返回需要等待的秒数。"""
    if not settings.RATE_LIMIT_ENABLED:
        return 0
    now = time.time() if now is None else now
    pair, _ = _login_ids(ip, account)
    with sqlite3.connect(
        str(settings.RATE_LIMIT_DB), timeout=1, isolation_level=None
    ) as conn:
        conn.execute("PRAGMA busy_timeout=1000")
        _failure_table(conn)
        conn.execute("BEGIN IMMEDIATE")
        try:
            row = conn.execute(
                "SELECT failures FROM login_failures WHERE key=?", (pair,)
            ).fetchone()
            failures = (row[0] if row else 0) + 1
            wait = 0
            locked_until = 0
            if failures >= LOGIN_FAILURE_THRESHOLD:
                index = failures - LOGIN_FAILURE_THRESHOLD
                wait = LOGIN_BACKOFF_SECONDS[
                    min(index, len(LOGIN_BACKOFF_SECONDS) - 1)
                ]
                locked_until = now + wait
            conn.execute(
                "INSERT OR REPLACE INTO login_failures VALUES (?,?,?,?)",
                (pair, failures, locked_until, now),
            )
            conn.commit()
            return wait
        except Exception:
            conn.rollback()
            raise


def login_reset(ip, account, now=None):
    """成功登录后清除失败计数和本组合/账号桶，避免旧失败继续影响下一次登录。"""
    if not settings.RATE_LIMIT_ENABLED:
        return
    pair, account_id = _login_ids(ip, account)
    with sqlite3.connect(
        str(settings.RATE_LIMIT_DB), timeout=1, isolation_level=None
    ) as conn:
        conn.execute("PRAGMA busy_timeout=1000")
        _bucket_table(conn)
        _failure_table(conn)
        conn.execute("BEGIN IMMEDIATE")
        try:
            conn.execute("DELETE FROM login_failures WHERE key=?", (pair,))
            conn.execute(
                "DELETE FROM buckets WHERE key IN (?,?)",
                ("login:" + pair, "login-account:" + account_id),
            )
            conn.commit()
        except Exception:
            conn.rollback()
            raise


def response(status, message, retry):
    """API 和管理页面均返回明确状态及恢复时间，禁止缓存拒绝结果。"""
    return JsonResponse(
        {"error": message, "retry_after": retry},
        status=status,
        headers={"Retry-After": str(retry), "Cache-Control": "no-store"},
    )


class RateLimitMiddleware:
    """所有动态路径共用 IP 桶，敏感请求增加独立额度。"""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not settings.RATE_LIMIT_ENABLED:
            return self.get_response(request)
        ip = client_ip(request)
        identity = salted_hmac("rate-ip", ip).hexdigest()
        policy = settings.RATE_LIMIT_POLICIES
        names = ["global"]
        if request.method == "POST":
            if request.path == "/api/account/login":
                # 登录由视图按 IP+账号组合桶和账号慢速桶处理。
                pass
            elif request.path == "/api/account/register":
                names.append("register")
            elif request.path == "/api/account/mail":
                names.append("mail")
            elif request.path == "/api/plants" or request.path.endswith(
                "/observations"
            ):
                names.append("upload")
            elif request.path == "/api/account/profile":
                names.append("profile")
        rules = [(name + ":" + identity, *policy[name]) for name in names]
        try:
            wait = consume(settings.RATE_LIMIT_DB, rules)
        except sqlite3.Error:
            # 保护状态不可用时禁止写入，轻量读取仍允许经过后续身份校验。
            if request.method not in ("GET", "HEAD", "OPTIONS"):
                return response(503, "安全保护服务暂不可用，请稍后重试。", 5)
            return self.get_response(request)
        if wait:
            return response(429, f"访问过于频繁，请在 {wait} 秒后重试。", wait)
        return self.get_response(request)
