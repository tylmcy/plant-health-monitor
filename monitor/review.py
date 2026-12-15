"""后台列表和工作台复用同一影像清理事务。"""

from datetime import timedelta

from django.contrib.admin.models import DELETION, LogEntry
from django.db import transaction
from django.utils import timezone

from .audit import record_audit
from .models import Observation
from .services import plant_data, rebuild


@transaction.atomic
def remove_reviewed_shots(operator, shots, reason, request=None):
    """核实非基线观测，撤除原图并重算受影响的档案和事件。"""
    if not reason.strip() or len(reason) > 500:
        raise ValueError("请填写 1 至 500 字的撤除原因。")
    if not shots or any(shot.is_base for shot in shots):
        raise ValueError("健康基线需随档案管理。")
    plants = {s.plant_id: s.plant for s in shots}
    before = {p.pk: (plant_data(p)["level"], p.alerts.count()) for p in plants.values()}
    Observation.objects.filter(pk__in=[s.pk for s in shots]).delete()
    for p in plants.values():
        rebuild(p)
        latest = p.shots.filter(reason="").last()
        p.due = timezone.localdate(latest.taken) + timedelta(days=p.interval)
        p.save(update_fields=["due"])
        removed = [s for s in shots if s.plant_id == p.pk]
        p.notices.filter(key__in=[f"risk-{s.pk}" for s in removed]).delete()
        level, count = before[p.pk]
        new_level = plant_data(p)["level"]
        new_count = p.alerts.count()
        for shot in removed:
            stamp = timezone.localtime(shot.taken).isoformat(timespec="seconds")
            message = (
                f"影像审核 · {p.name}（档案 #{p.pk}） · 拍摄于 {stamp} · "
                f"本批撤除后等级 {level} → {new_level}，事件数 {count} → {new_count}。"
                f"撤除原因：{reason}"
            )
            LogEntry.objects.log_actions(
                operator.pk, [shot], DELETION, change_message=message
            )
            record_audit(
                "image_removal",
                actor=operator,
                target_type="observation",
                target_id=str(shot.pk),
                target_label=f"{p.name} · #{shot.pk} · {stamp}",
                request=request,
                detail={
                    "plant_id": p.pk,
                    "reason": reason,
                    "level_before": level,
                    "level_after": new_level,
                    "alerts_before": count,
                    "alerts_after": new_count,
                    "is_base": shot.is_base,
                },
            )
