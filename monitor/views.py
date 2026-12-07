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
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.crypto import get_random_string
from django.utils.dateparse import parse_date, parse_datetime
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_http_methods

from .avatars import encode_avatar
from .mail import configure
from .models import (
    AccountAvatar,
    Action,
    Alert,
    Notice,
    Observation,
    Plant,
    RegistrationName,
)
from .operations import catalogs_for, directory, member_access
from .review import remove_reviewed_shots
from .services import plant_data, score_level, store
from .statistics import report
from .vision import SCORING_RULES, inspect_photo, preview_score


def endpoint(methods, public=False):
    """集中检查方法、会话和表单错误，保留 Django 的 CSRF 保护。"""

    def decorate(fn):
        @require_http_methods(methods.split())
        @wraps(fn)
        def wrapped(request, **kwargs):
            if not public and not request.user.is_authenticated:
                return JsonResponse({"error": "请先登录。"}, status=401)
            try:
                value = fn(request, **kwargs)
                return value if isinstance(value, HttpResponse) else JsonResponse(value)
            except (ValueError, ValidationError) as exc:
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
    if not u.is_authenticated:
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
        logout(req)
        return {}
    if op in ("login", "register"):
        name = field(req, "name", 150)
        pwd = req.POST.get("password", "")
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
            if not User.objects.exists():
                raise ValueError("当前还没有账号，请先注册。注册成功后会自动登录。")
            raise ValueError("用户名或密码有误。")
        login(req, u)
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
    p = get_object_or_404(Plant, pk=pk, owner=req.user)
    if req.method == "DELETE":
        p.delete()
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
    # 每条记录用其对应版本的基线试算，包括基线更换前的历史报告。
    reports = []
    for shot in shots:
        baseline = shots_by_id.get(shot.baseline_id)
        analysis = (
            preview_score(baseline.metrics, shot.metrics)
            if baseline and shot.score is not None
            else None
        )
        reports.append({**shot_data(shot), "analysis": analysis})
    summary = plant_data(p)
    preview = next(
        (
            r["analysis"]
            for r in reversed(reports)
            if r["ref"] == summary["base"] and r["analysis"]
        ),
        None,
    )
    return {
        "plant": summary,
        "score_preview": preview,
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
    plant = get_object_or_404(Plant, pk=pk, owner=req.user)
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
    p = get_object_or_404(Plant, pk=pk, owner=req.user)
    taken, data = read_photo(req)
    shot = store(p, taken, data, req.POST.get("base") == "1")
    return shot_data(shot)


@endpoint("GET")
def trend(req, pk):
    p = get_object_or_404(Plant, pk=pk, owner=req.user)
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
    if "shots" not in catalogs_for(req.user):
        qs = qs.filter(plant__owner=req.user)
    shot = get_object_or_404(qs, pk=pk)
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
        event = get_object_or_404(Alert, pk=pk, plant__owner=req.user, ended=False)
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
    remove_reviewed_shots(req.user, [shot], field(req, "reason", 500))
    return {"removed": pk}
