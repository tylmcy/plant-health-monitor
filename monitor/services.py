from datetime import timedelta
from statistics import linear_regression, median

from django.db import transaction
from django.utils import timezone

from .models import Action, Alert, Notice, Observation, Photo
from .vision import evaluate


@transaction.atomic
def delete_plant(plant):
    """按对象关系显式清理，避免 MySQL 级联删除遇到外键顺序限制。"""
    shots = Observation.objects.filter(plant=plant)
    Photo.objects.filter(shot__plant=plant).delete()
    Alert.objects.filter(plant=plant).delete()
    Action.objects.filter(plant=plant).delete()
    Notice.objects.filter(plant=plant).delete()
    shots.update(baseline=None)
    shots.delete()
    plant.delete()


def score_level(score):
    """按单次评分划分基础等级，时序规则可进一步上调。"""
    return "严重" if score < 60 else "关注" if score < 80 else "正常"


def classify(days, score):
    """使用最近三个拍摄日的中位数，避免同日连拍夸大变化速度。"""
    level = score_level(score)
    trend = "观测不足"
    dates = list(days)[-3:]
    if len(dates) == 3 and (dates[-1] - dates[0]).days <= 14:
        values = [median(days[d]) for d in dates]
        rate = linear_regression([(d - dates[0]).days for d in dates], values).slope
        trend = "近期波动平稳"
        if values[0] > values[1] > values[2] and rate <= -3:
            trend = "持续下降"
            if level == "正常":
                level = "关注"
        if values[0] < values[1] < values[2] and rate >= 3:
            trend = "近期回升"
    return level, trend


@transaction.atomic
def rebuild(plant):
    """按拍摄时间重放有效记录，历史补传与审核清理共用同一套规则。"""
    keep = []
    base = event = None
    days = {}
    normal_since = None
    for shot in plant.shots.all():
        if shot.is_base:
            if event:
                event.ended = True
                event.save(update_fields=["ended"])
            base, event, normal_since, days = shot, None, None, {}
            continue
        if shot.reason or base is None:
            continue
        shot.baseline = base
        shot.deductions, shot.score = evaluate(base.metrics, shot.metrics)
        day = timezone.localdate(shot.taken)
        days.setdefault(day, []).append(shot.score)
        shot.level, shot.trend = classify(days, shot.score)
        shot.save(update_fields=["baseline", "deductions", "score", "level", "trend"])
        if shot.level != "正常":
            normal_since = None
            if event is None:
                event, _ = Alert.objects.update_or_create(
                    start=shot, defaults={"plant": plant, "last": shot, "ended": False}
                )
                keep.append(event.pk)
        if event:
            event.last = shot
            if shot.level == "正常":
                if normal_since and normal_since != day:
                    event.ended = True
                normal_since = normal_since or day
            event.save(update_fields=["last", "ended"])
            if event.ended:
                event = None
    plant.alerts.exclude(pk__in=keep).delete()


@transaction.atomic
def store(plant, taken, data, baseline):
    """拍摄时刻作为幂等键，原图、评估、通知一并提交。"""
    existing = plant.shots.filter(taken=taken).first()
    if existing:
        if existing.digest == data["digest"] and existing.is_base == baseline:
            return existing
        raise ValueError("这个拍摄时刻已有其他记录，请核对时间。")
    if baseline and data["reason"]:
        raise ValueError(data["reason"])
    if not baseline and not plant.shots.filter(is_base=True, taken__lt=taken).exists():
        raise ValueError("拍摄时间必须晚于一张有效的健康基线。")
    if not baseline and not data["reason"]:
        ref = plant.shots.filter(is_base=True, taken__lt=taken).last()
        ratio = data["metrics"]["cover"] / max(ref.metrics["cover"], 0.01)
        if ratio < 0.4 or ratio > 2.5:
            data["reason"] = (
                "画面中植株占比与基线相差较大，请核对距离与框选区域后重拍。"
            )
    latest = plant.shots.filter(reason="").last()
    active = plant.alerts.filter(ended=False).select_related("last").first()
    old_level = active.last.level if active else None
    shot = Observation.objects.create(
        plant=plant,
        taken=taken,
        is_base=baseline,
        metrics=data["metrics"],
        reason=data["reason"],
        digest=data["digest"],
    )
    Photo.objects.create(
        shot=shot, original=data["raw"], mime=data["mime"], overlay=data["overlay"]
    )
    rebuild(plant)
    shot.refresh_from_db()
    if not shot.reason and (latest is None or taken > latest.taken):
        plant.due = timezone.localdate(taken) + timedelta(days=plant.interval)
        plant.save(update_fields=["due"])
        event = plant.alerts.filter(ended=False).first()
        if (
            event
            and shot.level in ("严重", "关注")
            and (not active or (shot.level == "严重" and old_level != "严重"))
        ):
            Notice.objects.get_or_create(
                plant=plant,
                key=f"risk-{shot.id}",
                defaults={
                    "text": f"{plant.name} · {shot.level}，本次 {shot.score:g} 分，{shot.trend}。请查看对照图。"
                },
            )
    return shot


def plant_data(p):
    """列表以最近基线后的最新有效评估为准。"""
    base = p.shots.filter(is_base=True).last()
    last = p.shots.filter(baseline=base, score__isnull=False).last() if base else None
    return {
        "id": p.pk,
        "name": p.name,
        "variety": p.variety,
        "interval": p.interval,
        "due": p.due,
        "reminders_paused_until": p.reminders_paused_until,
        "base": base.pk if base else None,
        "last_taken": last.taken if last else base.taken if base else None,
        "score": last.score if last else None,
        "level": last.level if last else "待评估",
        "trend": last.trend if last else "观测不足",
    }
