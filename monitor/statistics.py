"""平台汇总与明细复用同一组植株和事件查询条件。"""

from datetime import date, timedelta

from django.contrib.auth.models import User
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, OuterRef, Q, Subquery, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from .models import Alert, Observation, Plant

LEVELS = ("正常", "关注", "严重", "待评估")


@transaction.atomic
def report(params, can_view_events):
    """日期只约束首次触发事件，植物分布始终反映当前最新有效评估。"""
    today = timezone.localdate()
    try:
        start = date.fromisoformat(
            params.get("start", (today - timedelta(days=29)).isoformat())
        )
        end = date.fromisoformat(params.get("end", today.isoformat()))
    except ValueError:
        raise ValueError("请输入有效的起止日期。") from None
    if start > end:
        raise ValueError("开始日期不能晚于结束日期。")

    # 新基线自身没有分数，切换后直到下一次有效评估均属于待评估。
    latest = (
        Observation.objects.filter(plant_id=OuterRef("pk"))
        .filter(Q(is_base=True) | Q(score__isnull=False))
        .order_by("-taken", "-pk")
    )
    plants = Plant.objects.annotate(
        current_level=Coalesce(Subquery(latest.values("level")[:1]), Value("待评估"))
    )
    levels = dict(
        plants.values("current_level")
        .annotate(total=Count("pk"))
        .values_list("current_level", "total")
    )
    events = Alert.objects.filter(start__taken__date__range=(start, end))
    result = {
        "start": start,
        "end": end,
        "users": User.objects.count(),
        "plants": sum(levels.values()),
        "levels": levels,
        "events": events.count(),
        "can_view_events": can_view_events,
        "recent": Alert.objects.filter(
            start__taken__gte=timezone.now() - timedelta(days=30)
        ).count(),
    }
    kind = params.get("detail")
    if kind is None:
        return result
    if kind == "plants" and params.get("level") in LEVELS:
        rows = (
            plants.filter(current_level=params["level"])
            .order_by("name", "pk")
            .values("id", "name", "owner__username", "current_level")
        )
    elif kind == "events" and can_view_events:
        rows = events.order_by("-start__taken", "-pk").values(
            "id", "plant__name", "plant_id", "start__taken", "start__level", "ended"
        )
    else:
        raise ValueError("统计明细类型或等级无效。")
    try:
        number = int(params.get("page", 1))
    except ValueError:
        raise ValueError("页码必须为正整数。") from None
    if number < 1:
        raise ValueError("页码必须为正整数。")
    page = Paginator(rows, 20).get_page(number)
    result.update(rows=list(page), page=page.number, pages=page.paginator.num_pages)
    return result
