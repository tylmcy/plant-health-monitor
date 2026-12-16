"""Redis 共享令牌桶，在会话和密码计算之前限制请求。"""

import ipaddress
import math
import time
from functools import lru_cache

import redis
from django.conf import settings
from django.http import JsonResponse
from django.utils.crypto import salted_hmac

# 同一 IP+账号连续失败达到阈值后进入退避；成功登录后清零。
LOGIN_FAILURE_THRESHOLD = 5
LOGIN_BACKOFF_SECONDS = (30, 60, 120, 240, 480, 900)

# 一次 Lua 调用检查所有桶；只有全部桶都通过才扣减，避免部分扣减。
_CONSUME_SCRIPT = """
local now = tonumber(ARGV[1])
local wait = 0
local states = {}
for i = 1, #KEYS do
  local key = KEYS[i]
  local capacity = tonumber(ARGV[2 * i])
  local period = tonumber(ARGV[2 * i + 1])
  local row = redis.call('HMGET', key, 'tokens', 'updated')
  local tokens = tonumber(row[1])
  local updated = tonumber(row[2])
  if tokens == nil or updated == nil then
    tokens = capacity
  else
    local delta = now - updated
    if delta < 0 then delta = 0 end
    tokens = tokens + delta * (capacity / period)
    if tokens > capacity then tokens = capacity end
  end
  if tokens < 1 then
    local need = math.ceil((1 - tokens) * period / capacity)
    if need > wait then wait = need end
  else
    states[i] = {key, tokens - 1, period}
  end
end
if wait > 0 then return wait end
for i = 1, #KEYS do
  local state = states[i]
  redis.call('HSET', state[1], 'tokens', state[2], 'updated', now)
  redis.call('PEXPIRE', state[1], math.ceil(state[3] * 2 * 1000))
end
return 0
"""

_FAILURE_SCRIPT = """
local now = tonumber(ARGV[1])
local threshold = tonumber(ARGV[2])
local failures = redis.call('HINCRBY', KEYS[1], 'failures', 1)
local wait = 0
if failures >= threshold then
  local index = failures - threshold + 1
  local count = #ARGV - 2
  if index > count then index = count end
  wait = tonumber(ARGV[2 + index])
  redis.call('HSET', KEYS[1], 'locked_until', now + wait)
end
redis.call('HSET', KEYS[1], 'updated', now)
redis.call('PEXPIRE', KEYS[1], 86400000)
return wait
"""


class RateLimitUnavailable(Exception):
    """Redis 不可用或调用失败，调用方需要降级或拒绝写入。"""


@lru_cache(maxsize=8)
def _client(url):
    return redis.Redis.from_url(
        url,
        decode_responses=True,
        socket_connect_timeout=0.5,
        socket_timeout=1.0,
        health_check_interval=30,
    )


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


def consume(url, rules, now=None):
    """一次 Redis Lua 调用计算并扣除全部桶；拒绝时不扣其他桶。"""
    if not rules:
        return 0
    now = time.time() if now is None else now
    keys = [item[0] for item in rules]
    args = [str(now)]
    for _, capacity, period in rules:
        args.extend((str(capacity), str(period)))
    try:
        value = _client(url).eval(_CONSUME_SCRIPT, len(keys), *keys, *args)
    except redis.RedisError as exc:
        raise RateLimitUnavailable from exc
    return max(0, int(value or 0))


def _login_ids(ip, account):
    """账号标识在存储前哈希，避免把登录名和来源 IP 原样写进 Redis。"""
    normalized = account.strip().casefold()
    pair = salted_hmac("rate-login", f"{ip}\x00{normalized}").hexdigest()
    account_id = salted_hmac("rate-account", normalized).hexdigest()
    return pair, account_id


def _failure_key(pair):
    return "failure:" + pair


def totp_attempt(ip):
    """限制同一来源对验证码/恢复码接口的高频尝试，成功与否都消耗额度。"""
    if not settings.RATE_LIMIT_ENABLED:
        return 0
    identity = salted_hmac("rate-totp", ip).hexdigest()
    return consume(
        settings.REDIS_URL,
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
    try:
        locked = _client(settings.REDIS_URL).hget(_failure_key(pair), "locked_until")
    except redis.RedisError as exc:
        raise RateLimitUnavailable from exc
    if locked and float(locked) > now:
        return max(1, math.ceil(float(locked) - now))
    policy = settings.RATE_LIMIT_POLICIES
    rules = [
        ("login:" + pair, *policy["login"]),
        ("login-account:" + account_id, *policy["login_account"]),
    ]
    return consume(settings.REDIS_URL, rules, now)


def login_failure(ip, account, now=None):
    """记录一次凭据失败；达到阈值时返回需要等待的秒数。"""
    if not settings.RATE_LIMIT_ENABLED:
        return 0
    now = time.time() if now is None else now
    pair, _ = _login_ids(ip, account)
    args = [
        str(now),
        str(LOGIN_FAILURE_THRESHOLD),
        *(str(item) for item in LOGIN_BACKOFF_SECONDS),
    ]
    try:
        value = _client(settings.REDIS_URL).eval(
            _FAILURE_SCRIPT, 1, _failure_key(pair), *args
        )
    except redis.RedisError as exc:
        raise RateLimitUnavailable from exc
    return int(value or 0)


def login_reset(ip, account, now=None):
    """成功登录后清除失败计数和本组合/账号桶，避免旧失败继续影响下一次登录。"""
    if not settings.RATE_LIMIT_ENABLED:
        return
    pair, account_id = _login_ids(ip, account)
    try:
        _client(settings.REDIS_URL).delete(
            _failure_key(pair),
            "login:" + pair,
            "login-account:" + account_id,
        )
    except redis.RedisError as exc:
        raise RateLimitUnavailable from exc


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
            wait = consume(settings.REDIS_URL, rules)
        except RateLimitUnavailable:
            # 保护状态不可用时禁止写入，轻量读取仍允许经过后续身份校验。
            if request.method not in ("GET", "HEAD", "OPTIONS"):
                return response(503, "安全保护服务暂不可用，请稍后重试。", 5)
            return self.get_response(request)
        if wait:
            return response(429, f"访问过于频繁，请在 {wait} 秒后重试。", wait)
        return self.get_response(request)
