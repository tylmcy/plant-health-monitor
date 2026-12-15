"""对象级鉴权 helper：按归属读取，跨账号统一返回 404。"""

from django.http import Http404
from django.shortcuts import get_object_or_404

from .models import Action, Alert, Observation, Plant


def _require_authenticated(user):
    if not getattr(user, "is_authenticated", False):
        raise Http404("资源不存在。")


def _owned_related(model, user, pk, queryset=None):
    """按植物归属过滤观测、预警和处置，可选传入已带关联的查询集。"""
    _require_authenticated(user)
    qs = model.objects.all() if queryset is None else queryset
    return get_object_or_404(qs.filter(plant__owner=user), pk=pk)


def owned_plant(user, pk):
    """读取本人植物；管理员也不会因此获得跨账号读取权限。"""
    _require_authenticated(user)
    return get_object_or_404(Plant, pk=pk, owner=user)


def owned_shot(user, pk, queryset=None):
    """读取本人观测。"""
    return _owned_related(Observation, user, pk, queryset)


def owned_alert(user, pk, queryset=None):
    """读取本人植物的预警。"""
    return _owned_related(Alert, user, pk, queryset)


def owned_action(user, pk, queryset=None):
    """读取本人植物的处置记录。"""
    return _owned_related(Action, user, pk, queryset)
