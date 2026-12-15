from django.conf import settings
from django.db import models
from django.utils import timezone


class Plant(models.Model):
    """每株植物归属单个用户，并独立维护提醒周期。"""

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    name = models.CharField("名称", max_length=80)
    variety = models.CharField("品种", max_length=100, blank=True)
    interval = models.PositiveSmallIntegerField("拍摄间隔（天）", default=7)
    due = models.DateField("下次提醒")
    reminders_paused_until = models.DateField(null=True, blank=True)

    def __str__(self):
        return self.name


class Observation(models.Model):
    """保存一次拍摄的时间、基线关联与可重算的指标。"""

    plant = models.ForeignKey(Plant, related_name="shots", on_delete=models.CASCADE)
    taken = models.DateTimeField("拍摄时间", db_index=True)
    uploaded = models.DateTimeField("上传时间", auto_now_add=True)
    is_base = models.BooleanField("基线", default=False)
    baseline = models.ForeignKey("self", null=True, on_delete=models.RESTRICT)
    digest = models.CharField(max_length=64)
    reason = models.CharField("质检说明", max_length=200, blank=True)
    metrics = models.JSONField(default=dict)
    deductions = models.JSONField(default=dict)
    score = models.FloatField("评分", null=True)
    version = models.CharField(default="visual-1", max_length=32)
    level = models.CharField(default="待评估", max_length=12)
    trend = models.CharField(default="观测不足", max_length=32)

    class Meta:
        ordering = ("taken", "id")
        constraints = (
            models.UniqueConstraint(
                fields=["plant", "taken"], name="plant_capture_time"
            ),
        )


class Photo(models.Model):
    """原图与标记图随观测事务提交，访问时再单独读取。"""

    shot = models.OneToOneField(
        Observation, related_name="photo", on_delete=models.CASCADE
    )
    original = models.BinaryField()
    mime = models.CharField(max_length=32)
    overlay = models.BinaryField()


class Alert(models.Model):
    """以首个触发观测为起点保存异常事件。"""

    plant = models.ForeignKey(Plant, related_name="alerts", on_delete=models.CASCADE)
    start = models.OneToOneField(Observation, on_delete=models.CASCADE)
    last = models.ForeignKey(Observation, related_name="+", on_delete=models.CASCADE)
    ended = models.BooleanField(default=False)


class Action(models.Model):
    """处置独立保存在植物及观测时间线上，历史重算后仍可查阅。"""

    plant = models.ForeignKey(Plant, related_name="actions", on_delete=models.CASCADE)
    shot = models.ForeignKey(Observation, null=True, on_delete=models.SET_NULL)

    class Routine(models.TextChoices):
        WATER = "浇水"
        REPOT = "换盆"
        MOVE = "移位"
        FERTILIZE = "施肥"
        PRUNE = "修剪"
        OTHER = "其他"

    routine = models.CharField(
        max_length=4, choices=Routine.choices, blank=True, default=""
    )
    note = models.CharField(max_length=1200)
    created = models.DateTimeField(default=timezone.now)


class Notice(models.Model):
    plant = models.ForeignKey(Plant, related_name="notices", on_delete=models.CASCADE)
    key = models.CharField(max_length=100)
    text = models.CharField(max_length=220)
    created = models.DateTimeField(auto_now_add=True)
    seen = models.BooleanField(default=False)
    emailed = models.BooleanField(default=False)

    class Meta:
        constraints = (
            models.UniqueConstraint(fields=["plant", "key"], name="unique_delivery"),
        )


class MailPreference(models.Model):
    """仅向已验证且仍与账户一致的地址投递。"""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    email = models.EmailField(blank=True)
    verified = models.BooleanField(default=False)
    issued = models.DateTimeField(null=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    code = models.CharField(max_length=180, blank=True)


class RegistrationName(models.Model):
    """登录账号需要自动区分时，保留用户原先填写的用户名。"""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    name = models.CharField(max_length=150, db_index=True)


class AccountAvatar(models.Model):
    """保存当前账号专属的方形头像，随账号删除。"""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    image = models.BinaryField()
    updated = models.DateTimeField(auto_now=True)


class RecoveryCode(models.Model):
    """管理员二次验证的一次性恢复码，只保存带密钥的哈希。"""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="recovery_codes"
    )
    code_hash = models.CharField(max_length=64, unique=True)
    used = models.BooleanField(default=False)
    created = models.DateTimeField(auto_now_add=True)
    used_at = models.DateTimeField(null=True)


class AuditEventQuerySet(models.QuerySet):
    """审计事件只允许追加；修改和删除只能走带保留期的运维清理命令。"""

    def update(self, **kwargs):
        raise TypeError("审计记录只追加，不能修改。")

    def delete(self):
        raise TypeError("审计记录只追加，不能通过 ORM 删除。")


class AuditEventManager(models.Manager.from_queryset(AuditEventQuerySet)):
    pass


class AuditEvent(models.Model):
    """敏感操作的最小审计记录，账号或对象删除后仍保留可识别快照。"""

    class Action(models.TextChoices):
        LOGIN_SUCCESS = "login_success", "登录成功"
        LOGIN_FAILURE = "login_failure", "登录失败"
        LOGOUT = "logout", "退出登录"
        TOTP_BIND = "totp_bind", "绑定二次验证"
        TOTP_LOGIN = "totp_login", "二次验证登录"
        TOTP_RECOVERY = "totp_recovery", "使用恢复码"
        TOTP_FAILURE = "totp_failure", "二次验证失败"
        ROLE_CHANGE = "role_change", "角色与权限变更"
        IMAGE_REMOVAL = "image_removal", "影像撤除"
        DATA_EXPORT = "data_export", "数据导出"
        ACCOUNT_DELETE = "account_delete", "账号删除"

    class Result(models.TextChoices):
        SUCCESS = "success", "成功"
        FAILURE = "failure", "失败"

    created_at = models.DateTimeField("时间", auto_now_add=True, db_index=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="audit_events",
    )
    actor_label = models.CharField("操作者", max_length=150, blank=True)
    action = models.CharField("动作", max_length=32, choices=Action.choices, db_index=True)
    target_type = models.CharField("对象类型", max_length=40, blank=True)
    target_id = models.CharField("对象标识", max_length=128, blank=True)
    target_label = models.CharField("对象", max_length=200, blank=True)
    source_ip = models.CharField("来源地址", max_length=64, blank=True)
    result = models.CharField(
        "结果", max_length=16, choices=Result.choices, default=Result.SUCCESS
    )
    detail = models.JSONField("详情", default=dict, blank=True)

    objects = AuditEventManager()

    class Meta:
        ordering = ("-created_at", "-id")

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise TypeError("审计记录只追加，不能修改。")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise TypeError("审计记录只追加，不能删除。")

    def __str__(self):
        return f"{self.get_action_display()} · {self.actor_label or '匿名'}"
