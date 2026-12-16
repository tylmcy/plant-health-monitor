import hashlib
import json
import math
from datetime import timedelta
from functools import wraps

from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.db.models import Exists, OuterRef
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.crypto import get_random_string
from django.utils.dateparse import parse_date, parse_datetime
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_http_methods

from .access import owned_alert, owned_plant, owned_shot
from .audit import attach_audit, record_audit, record_pending
from .avatars import encode_avatar
from .mail import configure
from .models import (
    AccountAvatar,
    Action,
    Alert,
    Notice,
    Observation,
    Photo,
    Plant,
    RegistrationName,
)
from .operations import catalogs_for, directory, member_access
from .ratelimit import (
    RateLimitUnavailable,
    client_ip,
    login_attempt,
    login_failure,
    login_reset,
    totp_attempt,
    response as limit_response,
)
from .review import remove_reviewed_shots
from .services import delete_plant, plant_data, score_level, store
from .statistics import report
from .totp import is_verified, start_challenge, verify_challenge
from .vision import SCORING_RULES, inspect_photo, preview_score


def endpoint(methods, public=False):
    """集中检查方法、会话和表单错误，保留 Django 的 CSRF 保护。"""

    def decorate(fn):
        @require_http_methods(methods.split())
        @wraps(fn)
        def wrapped(request, **kwargs):
            if not public and not request.user.is_authenticated:
                return JsonResponse({"error": "请先登录。"}, status=401)
            if request.path.startswith("/api/management/") and not (
                request.user.is_authenticated
                and request.user.is_active
                and request.user.is_staff
                and request.session.get("otp_verified")
            ):
                return JsonResponse({"error": "需要管理员身份和二次验证。"}, status=403)
            try:
                value = fn(request, **kwargs)
                return value if isinstance(value, HttpResponse) else JsonResponse(value)
            except RateLimitUnavailable:
                return limit_response(
                    503, "安全保护服务暂不可用，请稍后重试。", 5
                )
            except (ValueError, ValidationError) as exc:
                record_pending(request, exc)
                msg = (
                    " ".join(exc.messages)
                    if isinstance(exc, ValidationError)
                    else str(exc)
                )
                return JsonResponse({"error": msg}, status=400)

        return wrapped

    return decorate


def field(req, key, limit, required=True):
    """统一裁剪空白并验证字符上限。"""
    value = req.POST.get(key, "").strip()
    if (required and not value) or len(value) > limit:
        raise ValueError("请完整填写表单并检查内容长度。")
    return value


def can_view_statistics(user):
    """后台导航和统计接口共用同一权限判断。"""
    return user.is_staff and user.has_perms(("monitor.view_plant", "auth.view_user"))


@ensure_csrf_cookie
@endpoint("GET", public=True)
def session(req):
    u = req.user
    # 返回账号初始化状态；未登录用户始终从登录页进入。
    if not u.is_authenticated or (u.is_staff and not req.session.get("otp_verified")):
        return {"user": None, "needs_first_account": not User.objects.exists()}
    updated = (
        AccountAvatar.objects.filter(user=u).values_list("updated", flat=True).first()
    )
    return {
        "user": {
            "avatar": f"/api/avatar?v={updated.timestamp()}" if updated else None,
            "name": getattr(getattr(u, "registrationname", None), "name", u.username),
            "login_name": u.username,
            "display": u.first_name,
            "email": u.email,
            "staff": u.is_staff,
            "catalogs": catalogs_for(u),
            "manage_roles": u.is_superuser,
            "review_shots": u.is_staff and u.has_perm("monitor.delete_observation"),
            "can_view_statistics": can_view_statistics(u),
        }
    }


@endpoint("POST", public=True)
def totp(req):
    """完成管理员 TOTP 绑定/验证，成功后建立已认证会话。"""
    wait = totp_attempt(client_ip(req))
    if wait:
        return limit_response(429, f"验证尝试过于频繁，请在 {wait} 秒后重试。", wait)
    return {"recovery_codes": verify_challenge(req, req.POST.get("code", ""))}


@endpoint("GET POST DELETE")
def avatar(req):
    """只读取或修改当前登录账号的头像。"""
    owned = AccountAvatar.objects.filter(user=req.user)
    if req.method == "DELETE":
        owned.delete()
        return {}
    if req.method == "POST":
        image = encode_avatar(req.FILES.get("avatar"))
        owned.update_or_create(user=req.user, defaults={"image": image})
        return {}
    item = get_object_or_404(owned)
    return HttpResponse(
        item.image,
        content_type="image/webp",
        headers={"Cache-Control": "private, no-store"},
    )


@endpoint("POST", public=True)
@transaction.atomic
def account(req, op):
    """注册登录和密码修改复用 Django 的密码哈希与校验。"""
    if op == "logout":
        if req.user.is_authenticated:
            record_audit(
                "logout", actor=req.user, target=req.user, request=req
            )
        logout(req)
        return {}
    if op in ("login", "register"):
        name = field(req, "name", 150)
        pwd = req.POST.get("password", "")
        ip = client_ip(req)
        if op == "login":
            try:
                wait = login_attempt(ip, name)
            except RateLimitUnavailable:
                return limit_response(503, "安全保护服务暂不可用，请稍后重试。", 5)
            if wait:
                if op == "login":
                    record_audit(
                        "login_failure",
                        target_type="account",
                        target_label=name,
                        result="failure",
                        request=req,
                        detail={"reason": "rate_limited"},
                    )
                return limit_response(
                    429, f"访问过于频繁，请在 {wait} 秒后重试。", wait
                )
        if op == "register":
            candidate = User(username=name)
            candidate.full_clean(exclude=["password"], validate_unique=False)
            validate_password(pwd, candidate)
            # 整个注册在 IMMEDIATE 事务中，重名也创建独立用户和新会话。
            name = candidate.username
            handle = name
            while User.objects.filter(username=handle).exists():
                handle = f"{name[:141]}-{get_random_string(8)}"
            u = User.objects.create_user(handle, password=pwd)
            if handle != name:
                RegistrationName.objects.create(user=u, name=name)
        else:
            u = authenticate(req, username=name, password=pwd)
        if not u:
            if op == "login":
                try:
                    wait = login_failure(ip, name)
                except RateLimitUnavailable:
                    return limit_response(503, "安全保护服务暂不可用，请稍后重试。", 5)
                if wait:
                    record_audit(
                        "login_failure",
                        target_type="account",
                        target_label=name,
                        result="failure",
                        request=req,
                        detail={"reason": "invalid_credentials", "locked": True},
                    )
                    return limit_response(
                        429, f"连续登录失败，请在 {wait} 秒后重试。", wait
                    )
            reason = "no_accounts" if not User.objects.exists() else "invalid_credentials"
            msg = "当前还没有账号，请先注册。注册成功后会自动登录。" if reason == "no_accounts" else "用户名或密码有误。"
            error = ValueError(msg)
            if op == "login":
                attach_audit(
                    error,
                    "login_failure",
                    target_type="account",
                    target_label=name,
                    result="failure",
                    detail={"reason": reason},
                )
            raise error
        if op == "login":
            try:
                login_reset(ip, name)
            except RateLimitUnavailable:
                return limit_response(503, "安全保护服务暂不可用，请稍后重试。", 5)
            if u.is_staff:
                # 管理员密码通过后只签发挑战，不建立已认证会话。
                return start_challenge(req, u) or {}
            record_audit("login_success", actor=u, target=u, request=req)
        # 登录成功后轮换会话标识，避免旧 Cookie 被继续使用。
        req.session.cycle_key()
        login(req, u)
        req.session["otp_verified"] = False
    elif op == "mail" and req.user.is_authenticated:
        return {
            "message": configure(
                req.user, req.POST.get("operation"), req.POST.get("code", "")
            )
        }
    elif op == "profile" and req.user.is_authenticated:
        u = req.user
        u.first_name = field(req, "display", 150, False)
        email = field(req, "email", 254, False)
        if email:
            validate_email(email)
        if u.email != email:
            from .models import MailPreference

            MailPreference.objects.filter(user=u).delete()
        u.email = email
        if req.POST.get("password"):
            if not u.check_password(req.POST.get("old", "")):
                raise ValueError("原密码有误。")
            validate_password(req.POST["password"], u)
            u.set_password(req.POST["password"])
            update_session_auth_hash(req, u)
        u.save()
    else:
        raise ValueError("操作不可用。")
    return {}


def _iso(value):
    return value.isoformat() if value is not None else None


@endpoint("GET")
def export_account(req):
    """导出当前账号自己的档案、观测、报告、处置与影像清单。"""
    requested = req.GET.get("user")
    if requested is not None and requested != str(req.user.pk):
        raise Http404("未找到。")
    user = req.user
    plants = list(Plant.objects.filter(owner=user).order_by("id"))
    observations = list(
        Observation.objects.filter(plant__owner=user)
        .select_related("plant")
        .order_by("plant_id", "taken", "id")
    )
    alerts = list(
        Alert.objects.filter(plant__owner=user)
        .order_by("id")
        .values("id", "plant_id", "start_id", "last_id", "ended")
    )
    actions = list(
        Action.objects.filter(plant__owner=user)
        .order_by("id")
        .values("id", "plant_id", "shot_id", "routine", "note", "created")
    )
    notices = list(
        Notice.objects.filter(plant__owner=user)
        .order_by("id")
        .values("id", "plant_id", "key", "text", "created", "seen", "emailed")
    )
    images = []
    photos = (
        Photo.objects.filter(shot__plant__owner=user)
        .select_related("shot")
        .order_by("shot_id", "id")
    )
    for photo in photos:
        for kind in ("original", "overlay"):
            content = getattr(photo, kind)
            images.append(
                {
                    "shot_id": photo.shot_id,
                    "plant_id": photo.shot.plant_id,
                    "kind": kind,
                    "mime": photo.mime if kind == "original" else "image/jpeg",
                    "bytes": len(content),
                    "sha256": hashlib.sha256(content).hexdigest(),
                    "url": f"/api/images/{photo.shot_id}/{kind}",
                }
            )
    registration = getattr(user, "registrationname", None)
    payload = {
        "exported_at": _iso(timezone.now()),
        "account": {
            "id": user.pk,
            "login_name": user.username,
            "name": registration.name if registration else user.username,
            "display": user.first_name,
            "email": user.email,
            "date_joined": _iso(user.date_joined),
            "last_login": _iso(user.last_login),
            "is_staff": user.is_staff,
            "is_active": user.is_active,
        },
        "plants": [
            {
                "id": p.pk,
                "name": p.name,
                "variety": p.variety,
                "interval": p.interval,
                "due": _iso(p.due),
                "reminders_paused_until": _iso(p.reminders_paused_until),
            }
            for p in plants
        ],
        "observations": [
            {
                "id": s.pk,
                "plant_id": s.plant_id,
                "taken": _iso(s.taken),
                "uploaded": _iso(s.uploaded),
                "is_base": s.is_base,
                "baseline_id": s.baseline_id,
                "digest": s.digest,
                "reason": s.reason,
                "metrics": s.metrics,
                "deductions": s.deductions,
                "score": s.score,
                "version": s.version,
                "level": s.level,
                "trend": s.trend,
            }
            for s in observations
        ],
        "reports": [
            {
                "shot_id": s.pk,
                "plant_id": s.plant_id,
                "taken": _iso(s.taken),
                "score": s.score,
                "level": s.level,
                "trend": s.trend,
                "baseline_id": s.baseline_id,
                "metrics": s.metrics,
                "deductions": s.deductions,
                "version": s.version,
            }
            for s in observations
            if s.score is not None
        ],
        "alerts": alerts,
        "actions": actions,
        "notices": notices,
        "images": images,
    }
    record_audit(
        "data_export",
        actor=user,
        target=user,
        request=req,
        detail={
            "plants": len(plants),
            "observations": len(observations),
            "images": len(images),
        },
    )
    response = JsonResponse(
        payload, json_dumps_params={"ensure_ascii": False, "indent": 2}
    )
    response["Content-Disposition"] = (
        f'attachment; filename="plant-export-{user.pk}.json"'
    )
    return response


@endpoint("POST")
@transaction.atomic
def delete_account(req):
    """密码加确认文本二次确认后删除账号及关联数据，保留最小审计。"""
    password = req.POST.get("password", "")
    confirmation = req.POST.get("confirm", "").strip()
    if not password:
        error = ValueError("请输入当前密码。")
        attach_audit(
            error,
            "account_delete",
            actor=req.user,
            target=req.user,
            result="failure",
            detail={"reason": "missing_password"},
        )
        raise error
    if not req.user.check_password(password):
        error = ValueError("密码有误。")
        attach_audit(
            error,
            "account_delete",
            actor=req.user,
            target=req.user,
            result="failure",
            detail={"reason": "invalid_password"},
        )
        raise error
    if confirmation != "删除账号":
        error = ValueError("请输入“删除账号”完成确认。")
        attach_audit(
            error,
            "account_delete",
            actor=req.user,
            target=req.user,
            result="failure",
            detail={"reason": "confirmation"},
        )
        raise error
    user = req.user
    counts = {
        "plants": Plant.objects.filter(owner=user).count(),
        "observations": Observation.objects.filter(plant__owner=user).count(),
        "images": Photo.objects.filter(shot__plant__owner=user).count(),
        "alerts": Alert.objects.filter(plant__owner=user).count(),
        "actions": Action.objects.filter(plant__owner=user).count(),
        "notices": Notice.objects.filter(plant__owner=user).count(),
    }
    record_audit(
        "account_delete", actor=user, target=user, request=req, detail=counts
    )
    for plant in Plant.objects.filter(owner=user):
        delete_plant(plant)
    user.delete()
    logout(req)
    return {"deleted": True}


def shot_data(s):
    return {
        "id": s.pk,
        "taken": s.taken,
        "uploaded": s.uploaded,
        "base": s.is_base,
        "ref": s.baseline_id,
        "reason": s.reason,
        "score": s.score,
        "level": s.level,
        "score_level": score_level(s.score) if s.score is not None else None,
        "trend": s.trend,
        "metrics": s.metrics,
        "deductions": s.deductions,
        "version": s.version,
    }


def read_photo(req):
    """框坐标使用相对比例，适配手机与桌面预览尺寸。"""
    taken = parse_datetime(req.POST.get("taken", ""))
    if not taken:
        raise ValueError("请填写有效拍摄时间。")
    if timezone.is_naive(taken):
        taken = timezone.make_aware(taken)
    if taken > timezone.now() + timedelta(minutes=1):
        raise ValueError("拍摄时间不能晚于当前时间。")
    box = json.loads(req.POST.get("box", "[0.025,0.025,0.95,0.95]"))
    if (
        not isinstance(box, list)
        or len(box) != 4
        or not all(type(n) in (float, int) and math.isfinite(n) for n in box)
    ):
        raise ValueError("请重新框选枝叶。")
    x, y, w, h = box
    if min(x, y) < 0 or min(w, h) < 0.1 or x + w > 1.00001 or y + h > 1.00001:
        raise ValueError("取景框太小或超出照片。")
    return taken, inspect_photo(req.FILES.get("image"), box)


def plant_fields(req):
    interval = int(req.POST.get("interval", 7))
    if not 1 <= interval <= 365:
        raise ValueError("拍摄周期应为 1 至 365 天。")
    return {
        "name": field(req, "name", 80),
        "variety": field(req, "variety", 100, False),
        "interval": interval,
    }


def alert_status():
    """处置归属于触发之后、当前事件最近一次观测之前的证据范围。"""
    actions = Action.objects.filter(
        plant_id=OuterRef("plant_id"),
        shot__taken__gte=OuterRef("start__taken"),
        shot__taken__lte=OuterRef("last__taken"),
    )
    return Alert.objects.annotate(has_action=Exists(actions))


@endpoint("GET POST")
def plants(req):
    if req.method == "GET":
        active = alert_status().filter(plant_id=OuterRef("pk"), ended=False)
        owned = Plant.objects.filter(owner=req.user).annotate(
            awaiting_review=Exists(active.filter(has_action=False)),
            awaiting_followup=Exists(active.filter(has_action=True)),
        )
        today = timezone.localdate()
        return {
            "plants": [
                {
                    **plant_data(p),
                    "task": (
                        "review"
                        if p.awaiting_review
                        else "followup"
                        if p.awaiting_followup
                        else "capture"
                        if p.due <= today
                        and not (
                            p.reminders_paused_until
                            and p.reminders_paused_until >= today
                        )
                        else None
                    ),
                }
                for p in owned.order_by("name", "id")
            ]
        }
    fields = plant_fields(req)
    taken, data = read_photo(req)
    with transaction.atomic():
        p = Plant.objects.create(owner=req.user, due=timezone.localdate(), **fields)
        store(p, taken, data, True)
    return {"id": p.pk}


@endpoint("GET POST DELETE")
def detail(req, pk):
    p = owned_plant(req.user, pk)
    if req.method == "DELETE":
        delete_plant(p)
        return {}
    if req.method == "POST":
        fields = plant_fields(req)
        if p.interval != fields["interval"]:
            latest = p.shots.filter(reason="").last()
            p.due = (
                timezone.localdate(latest.taken) if latest else timezone.localdate()
            ) + timedelta(days=fields["interval"])
        for k, v in fields.items():
            setattr(p, k, v)
        p.save()
    shots = list(p.shots.all())
    shots_by_id = {shot.pk: shot for shot in shots}
    # 当前评分是唯一总分；平滑值只作为曲线参考，不参与等级判定。
    reports = []
    for shot in shots:
        baseline = shots_by_id.get(shot.baseline_id)
        reference = (
            {"score": preview_score(baseline.metrics, shot.metrics)["score"]}
            if baseline and shot.score is not None
            else None
        )
        reports.append({**shot_data(shot), "reference": reference})
    return {
        "plant": plant_data(p),
        "scoring_rules": SCORING_RULES,
        "shots": reports,
        "alerts": list(
            alert_status()
            .filter(plant=p)
            .order_by("-start__taken")
            .values("id", "start_id", "last_id", "ended", "has_action")
        ),
        "routine_care": list(
            p.actions.exclude(routine="")
            .order_by("-created", "-id")
            .values("id", "routine", "note", "created")
        ),
        "actions": list(
            p.actions.filter(routine="")
            .order_by("-created")
            .values("id", "note", "created", "shot_id")
        ),
    }


@endpoint("POST")
def care(req, pk, operation):
    """管理本人植物的日常养护和拍摄暂停偏好。"""
    plant = owned_plant(req.user, pk)
    if operation == "log":
        routine = req.POST.get("routine")
        taken = parse_datetime(req.POST.get("taken", ""))
        if routine not in Action.Routine.values or taken is None:
            raise ValueError("请填写养护类型和有效时间。")
        if timezone.is_naive(taken):
            taken = timezone.make_aware(taken)
        if taken > timezone.now() + timedelta(minutes=1):
            raise ValueError("养护时间不能晚于当前时间。")
        Action.objects.create(
            plant=plant,
            routine=routine,
            created=taken,
            note=field(req, "note", 1200, False),
        )
    elif operation == "reminder":
        value = req.POST.get("until", "")
        until = parse_date(value) if value else None
        if value and (until is None or until < timezone.localdate()):
            raise ValueError("请选择今天或之后的暂缓日期。")
        plant.reminders_paused_until = until
        plant.save(update_fields=["reminders_paused_until"])
    else:
        raise ValueError("未知养护操作。")
    return {}


@endpoint("POST")
def upload(req, pk):
    p = owned_plant(req.user, pk)
    taken, data = read_photo(req)
    shot = store(p, taken, data, req.POST.get("base") == "1")
    return shot_data(shot)


@endpoint("GET")
def trend(req, pk):
    p = owned_plant(req.user, pk)
    return {
        "points": list(
            p.shots.filter(score__isnull=False).values(
                "id", "taken", "score", "baseline_id"
            )
        )
    }


@endpoint("GET")
def image(req, pk, kind):
    qs = Observation.objects.select_related("photo")
    if (
        req.user.is_staff
        and req.session.get("otp_verified")
        and "shots" in catalogs_for(req.user)
    ):
        # 管理员仅在显式拥有影像目录权限且完成二次验证时走独立查询。
        shot = get_object_or_404(qs, pk=pk)
    else:
        shot = owned_shot(req.user, pk, qs)
    if kind not in ("original", "overlay"):
        raise ValueError("未知图片类型。")
    photo = shot.photo
    response = HttpResponse(
        getattr(photo, kind),
        content_type=photo.mime if kind == "original" else "image/jpeg",
    )
    response["Cache-Control"] = "private, no-store"
    return response


@endpoint("POST")
def act(req, pk):
    with transaction.atomic():
        event = owned_alert(req.user, pk, Alert.objects.filter(ended=False))
        Action.objects.create(
            plant=event.plant, shot=event.last, note=field(req, "note", 1200)
        )
    return {}


@endpoint("GET POST")
def inbox(req):
    qs = Notice.objects.filter(plant__owner=req.user)
    if req.method == "POST":
        qs.update(seen=True)
    return {
        "messages": list(
            qs.order_by("-created").values("plant_id", "text", "seen", "created")
        ),
        "recent": Alert.objects.filter(
            plant__owner=req.user, start__taken__gte=timezone.now() - timedelta(days=30)
        ).count(),
    }


@endpoint("GET")
def stats(req):
    if not can_view_statistics(req.user):
        return JsonResponse({"error": "需要平台统计权限。"}, status=403)
    if not is_verified(req):
        return JsonResponse({"error": "需要完成管理员二次验证。"}, status=403)
    can_view_events = req.user.has_perm("monitor.view_alert")
    if req.GET.get("detail") == "events" and not can_view_events:
        return JsonResponse({"error": "需要查看预警的权限。"}, status=403)
    return report(req.GET, can_view_events)


@endpoint("GET")
def management_directory(req, kind):
    """角色检查在每次管理目录请求时执行。"""
    return directory(req.user, kind, req.GET)

@endpoint("GET POST")
def management_access(req, pk):
    """工作台中的成员身份、启停和角色组编辑入口。"""
    return member_access(req, pk)


@endpoint("POST")
@transaction.atomic
def management_review(req, pk):
    """仅授权审核员可按明确指定的观测撤除，写入和重算同时提交。"""
    if "shots" not in catalogs_for(req.user) or not req.user.has_perm("monitor.delete_observation"):
        return JsonResponse({"error": "缺少影像审核权限。"}, status=403)
    shot = get_object_or_404(Observation.objects.select_related("plant"), pk=pk)
    remove_reviewed_shots(req.user, [shot], field(req, "reason", 500), request=req)
    return {"removed": pk}


@endpoint("GET", public=True)
def health(req):
    """就绪探针检查数据库连接，失败时不暴露内部错误。"""
    from django.db import DatabaseError, connection

    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except DatabaseError:
        return JsonResponse({"status": "unavailable"}, status=503)
    return {"status": "ok"}
