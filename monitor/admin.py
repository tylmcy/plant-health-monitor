
import json

from django import forms
from django.contrib import admin, messages
from django.contrib.admin.models import DELETION, LogEntry
from django.contrib.auth.admin import GroupAdmin, UserAdmin
from django.contrib.auth.models import Group, User
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.template.response import TemplateResponse
from django.urls import path
from django.utils.html import format_html

from .audit import sanitize_detail
from .models import AuditEvent, Observation, Plant
from .review import remove_reviewed_shots
from .services import delete_plant
from .workspace import DirectoryReturnMixin

admin.site.site_header = "植序 · 平台管理"
admin.site.site_title = "植序"


@admin.register(Plant)
class PlantAdmin(DirectoryReturnMixin, admin.ModelAdmin):
    list_display = ("name", "variety", "owner", "interval", "due")
    search_fields = ("name", "variety", "owner__username")
    readonly_fields = ("owner", "interval", "due")

    def get_deleted_objects(self, objs, request):
        """整株确认页允许有影像删除权的管理员一并清理观测，包括其基线。"""
        nested, counts, missing, protected = super().get_deleted_objects(objs, request)
        if request.user.has_perm("monitor.delete_observation"):
            missing.discard(Observation._meta.verbose_name)
        return nested, counts, missing, protected

    def has_add_permission(self, request):
        return False

    def delete_model(self, request, obj):
        delete_plant(obj)

    def delete_queryset(self, request, queryset):
        for plant in queryset:
            delete_plant(plant)


class ReviewForm(forms.Form):
    """确认页和服务端共同校验审核原因。"""

    reason = forms.CharField(
        label="撤除原因", max_length=500, widget=forms.Textarea(attrs={"rows": 3})
    )


@admin.register(Observation)
class ObservationAdmin(admin.ModelAdmin):
    list_display = ("plant", "taken", "is_base", "score", "level", "reason", "original")
    list_filter = ("is_base", "level")
    actions = ("remove_invalid",)
    search_fields = ("plant__name", "plant__owner__username", "reason")
    list_select_related = ("plant",)
    ordering = ("-taken", "-id")
    date_hierarchy = "taken"
    change_list_template = "admin/monitor/observation/queue.html"
    readonly_fields = (
        "plant",
        "taken",
        "uploaded",
        "is_base",
        "baseline",
        "reason",
        "metrics",
        "deductions",
        "score",
        "level",
        "trend",
        "version",
        "original",
    )
    fields = readonly_fields

    @admin.display(description="影像")
    def original(self, obj):
        return format_html('<a href="/api/images/{}/original">查看原图</a>', obj.pk)

    def has_add_permission(self, request):
        return False

    def get_actions(self, request):
        actions = super().get_actions(request)
        actions.pop("delete_selected", None)
        return actions

    def has_delete_permission(self, request, obj=None):
        # 单条也走同一个审核事务，基线清理以整株档案为单位。
        return obj is None and super().has_delete_permission(request, obj)

    def get_urls(self):
        """提供独立于已删除原图的审核历史入口。"""
        return [
            path(
                "reviews/",
                self.admin_site.admin_view(self.reviews),
                name="monitor_observation_reviews",
            )
        ] + super().get_urls()

    def reviews(self, request):
        """只展示影像审核操作，可逐页核对操作者和历史影响。"""
        if not self.has_view_permission(request):
            raise PermissionDenied
        logs = (
            LogEntry.objects.filter(
                content_type=ContentType.objects.get_for_model(Observation),
                action_flag=DELETION,
                change_message__startswith="影像审核",
            )
            .select_related("user")
            .order_by("-action_time", "-pk")
        )
        return TemplateResponse(
            request,
            "admin/monitor/observation/history.html",
            {
                **self.admin_site.each_context(request),
                "title": "影像审核记录",
                "page": Paginator(logs, 40).get_page(request.GET.get("page")),
            },
        )

    @admin.action(description="审核撤除选中影像", permissions=["delete"])
    @transaction.atomic
    def remove_invalid(self, request, queryset):
        """只处理明确勾选的非基线观测，原图、重算和审计一起提交。"""
        shots = list(queryset.select_related("plant"))
        selected = set(request.POST.getlist("_selected_action"))
        if (
            request.POST.get("select_across") == "1"
            or {str(s.pk) for s in shots} != selected
            or not shots
        ):
            self.message_user(
                request, "待审核影像已变化，请重新逐项勾选。", messages.ERROR
            )
            return
        if any(s.is_base for s in shots):
            self.message_user(
                request, "所选内容含健康基线，请单独管理关联档案。", messages.ERROR
            )
            return
        form = ReviewForm(request.POST if "confirm" in request.POST else None)
        if not form.is_valid():
            return TemplateResponse(
                request,
                "admin/monitor/observation/confirm.html",
                {
                    **self.admin_site.each_context(request),
                    "title": "核对待撤除影像",
                    "shots": shots,
                    "form": form,
                },
            )
        remove_reviewed_shots(request.user, shots, form.cleaned_data["reason"], request=request)
        self.message_user(request, "已撤除影像并重算，可在影像审核记录中核对结果。")


@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin):
    """审计只读；列表支持动作、结果、对象类型筛选。"""

    list_display = (
        "created_at",
        "actor_label",
        "action",
        "target_type",
        "target_label",
        "source_ip",
        "result",
    )
    list_filter = ("action", "result", "target_type")
    search_fields = ("actor_label", "target_label", "target_id", "source_ip")
    date_hierarchy = "created_at"
    ordering = ("-created_at", "-id")
    list_select_related = ("actor",)
    fields = (
        "created_at",
        "actor",
        "actor_label",
        "action",
        "target_type",
        "target_id",
        "target_label",
        "source_ip",
        "result",
        "detail_view",
    )
    readonly_fields = fields

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_actions(self, request):
        actions = super().get_actions(request)
        actions.pop("delete_selected", None)
        return actions

    @admin.display(description="详情（已脱敏）")
    def detail_view(self, obj):
        text = json.dumps(sanitize_detail(obj.detail), ensure_ascii=False, indent=2)
        return format_html("<pre>{}</pre>", text)


# 身份与授权变更集中由超级管理员负责。受委派的资料维护员只编辑普通账号资料。


class StaffUserAdmin(DirectoryReturnMixin, UserAdmin):
    def get_fieldsets(self, request, obj=None):
        """限制非超级管理员提交的字段，直接构造表单请求也受相同约束。"""
        if request.user.is_superuser:
            return super().get_fieldsets(request, obj)
        return (("账号资料", {"fields": ("username", "first_name", "last_name", "email")}),)

    def get_readonly_fields(self, request, obj=None):
        return () if request.user.is_superuser else ("username",)

    def has_change_permission(self, request, obj=None):
        if obj and (obj.is_staff or obj.is_superuser) and not request.user.is_superuser:
            return False
        return super().has_change_permission(request, obj)

    def has_add_permission(self, request):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser

    def user_change_password(self, request, id, form_url=""):
        if not request.user.is_superuser:
            raise PermissionDenied
        return super().user_change_password(request, id, form_url)


class StaffGroupAdmin(DirectoryReturnMixin, GroupAdmin):
    """角色权限的写入可影响多名成员，只向超级管理员开放。"""

    def has_add_permission(self, request):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser


admin.site.unregister(User)
admin.site.unregister(Group)
admin.site.register(User, StaffUserAdmin)
admin.site.register(Group, StaffGroupAdmin)
