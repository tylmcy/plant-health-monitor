from django.contrib import admin
from django.urls import path
from django.views.generic import RedirectView, TemplateView

from monitor import views

urlpatterns = [
    path("health/ready", views.health),
    path("", TemplateView.as_view(template_name="index.html")),
    # 后台书签沿用 Django 的 next 参数，由统一登录页恢复目标。
    path("admin/login/", RedirectView.as_view(url="/", query_string=True)),
    path("admin/", admin.site.urls),
    path("api/session", views.session),
    path("api/avatar", views.avatar),
    path("api/account/totp", views.totp),
    path("api/account/export", views.export_account),
    path("api/account/delete", views.delete_account),
    path("api/account/<str:op>", views.account),
    path("api/plants", views.plants),
    path("api/plants/<int:pk>", views.detail),
    path("api/plants/<int:pk>/observations", views.upload),
    path("api/plants/<int:pk>/trend", views.trend),
    path("api/plants/<int:pk>/care/<str:operation>", views.care),
    path("api/images/<int:pk>/<str:kind>", views.image),
    path("api/alerts/<int:pk>/actions", views.act),
    path("api/inbox", views.inbox),
    path("api/management/shots/<int:pk>/review", views.management_review),
    path("api/management/users/<int:pk>/access", views.management_access),
    path("api/management/<str:kind>", views.management_directory),
    path("api/stats", views.stats),
]
