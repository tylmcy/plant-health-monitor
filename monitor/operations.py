"""为管理员工作台提供按 Django 模型权限过滤的跨用户目录。"""

import json

from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.auth.models import Group, User
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone

from .audit import record_audit
from .models import Observation, Plant

CATALOGS = {"users": User, "groups": Group, "plants": Plant, "shots": Observation}


def catalogs_for(user):
    """导航和列表接口复用相同判断，避免仅在前端隐藏受限内容。"""
    if not user.is_staff:
        return []
    result = []
    for key, model in CATALOGS.items():
        meta = model._meta
        if any(
            user.has_perm(f"{meta.app_label}.{action}_{meta.model_name}")
            for action in ("view", "change")
        ):
            result.append(key)
    return result


def record_url(obj):
    meta = obj._meta
    return reverse(f"admin:{meta.app_label}_{meta.model_name}_change", args=[obj.pk])


def directory(user, kind, params):
    """在数据库中检索、分页，再组装当前页有权查看的管理入口。"""
    if kind not in catalogs_for(user):
        return JsonResponse({"error": "缺少该管理目录的访问权限。"}, status=403)
    term = params.get("q", "").strip()
    if kind == "users":
        qs = (
            User.objects.filter(
                Q(username__icontains=term)
                | Q(first_name__icontains=term)
                | Q(email__icontains=term)
            )
            .prefetch_related("groups")
            .order_by("username")
        )
    elif kind == "groups":
        qs = (
            Group.objects.filter(name__icontains=term)
            .annotate(
                members=Count("user", distinct=True),
                grants=Count("permissions", distinct=True),
            )
            .order_by("name")
        )
    elif kind == "plants":
        qs = (
            Plant.objects.filter(
                Q(name__icontains=term)
                | Q(variety__icontains=term)
                | Q(owner__username__icontains=term)
            )
            .select_related("owner")
            .order_by("-pk")
        )
    else:
        qs = (
            Observation.objects.filter(
                Q(plant__name__icontains=term)
                | Q(reason__icontains=term)
                | Q(plant__owner__username__icontains=term)
            )
            .select_related("plant")
            .order_by("-taken", "-pk")
        )
        if params.get("plant"):
            qs = qs.filter(plant_id=int(params["plant"]))
        if params.get("quality") == "flagged":
            qs = qs.exclude(reason="")
    page = Paginator(qs, 15).get_page(params.get("page"))
    rows = []
    for obj in page:
        row = {"id": obj.pk, "url": record_url(obj)}
        if kind == "users":
            role = (
                "超级管理员"
                if obj.is_superuser
                else "管理员"
                if obj.is_staff
                else "普通用户"
            )
            row.update(
                title=obj.username,
                editable_role=user.is_superuser
                and not obj.is_superuser
                and user.pk != obj.pk,
                fields=[
                    obj.first_name or "—",
                    role,
                    "、".join(g.name for g in obj.groups.all()) or "未分组",
                    "启用" if obj.is_active else "停用",
                ],
            )
        elif kind == "groups":
            row.update(title=obj.name, fields=[str(obj.members), str(obj.grants)])
        elif kind == "plants":
            row.update(
                title=obj.name,
                fields=[obj.variety or "—", obj.owner.username, str(obj.due)],
                delete_url=reverse("admin:monitor_plant_delete", args=[obj.pk])
                if user.has_perm("monitor.delete_plant")
                else None,
            )
        else:
            row.update(
                title=obj.plant.name,
                fields=[
                    timezone.localtime(obj.taken).strftime("%Y-%m-%d %H:%M"),
                    "健康基线" if obj.is_base else "日常观测",
                    obj.reason or "通过",
                ],
                is_base=obj.is_base,
            )
        rows.append(row)
    return {
        "rows": rows,
        "total": page.paginator.count,
        "page": page.number,
        "pages": page.paginator.num_pages,
    }


def access_state(account):
    """返回成员授权快照，保存时用于检测页面打开后的并发修改。"""
    return {
        "staff": account.is_staff,
        "active": account.is_active,
        "groups": list(account.groups.order_by("pk").values_list("pk", flat=True)),
    }


@transaction.atomic
def member_access(request, pk):
    """在同一事务内变更角色、写入审核日志，排除当前操作者及超级管理员。"""
    if not request.user.is_superuser or not request.user.is_staff:
        return JsonResponse({"error": "仅超级管理员可分配角色。"}, status=403)
    member = get_object_or_404(User, pk=pk)
    if member.is_superuser or member.pk == request.user.pk:
        return JsonResponse({"error": "该账号受保护。"}, status=403)
    state = access_state(member)
    if request.method == "GET":
        return {
            "state": state,
            "roles": list(Group.objects.order_by("name").values("id", "name")),
        }
    if json.loads(request.POST.get("previous", "null")) != state:
        return JsonResponse(
            {"error": "账号权限已变化，请重新打开后再保存。"}, status=409
        )
    staff, active = request.POST.get("staff"), request.POST.get("active")
    if staff not in ("0", "1") or active not in ("0", "1"):
        raise ValueError("请选择账号身份和状态。")
    groups = set(map(int, request.POST.getlist("groups")))
    if Group.objects.filter(pk__in=groups).count() != len(groups):
        raise ValueError("角色组已变化，请重新打开。")
    member.is_staff, member.is_active = staff == "1", active == "1"
    member.save(update_fields=["is_staff", "is_active"])
    member.groups.set(groups)
    after = access_state(member)
    if after != state:
        LogEntry.objects.log_actions(
            request.user.pk,
            [member],
            CHANGE,
            change_message=f"账号授权调整：{state} → {after}",
        )
        record_audit(
            "role_change",
            actor=request.user,
            target=member,
            request=request,
            detail={"before": state, "after": after},
        )
    return {"state": after}
