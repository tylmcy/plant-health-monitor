"""根据当前管理页面和来源目录构造受限的工作台返回地址。"""

from urllib.parse import parse_qs, urlencode

from django.http import HttpResponseRedirect


def directory_context(request):
    """仅复制本地目录和已知筛选项，忽略外部地址与非目录来源。"""
    path = request.path
    catalog = next(
        (
            key
            for prefix, key in (
                ("/admin/auth/user/", "users"),
                ("/admin/auth/group/", "groups"),
                ("/admin/monitor/plant/", "plants"),
                ("/admin/monitor/observation/", "shots"),
            )
            if path.startswith(prefix)
        ),
        "home",
    )
    origin = parse_qs(request.GET.get("origin_list", ""))
    query = {"workspace": catalog}
    if origin.get("workspace") == [catalog]:
        query.update(
            {
                k: origin[k][0]
                for k in ("q", "quality", "page", "plant", "name", "parent")
                if k in origin
            }
        )
    labels = {
        "users": "用户账号列表",
        "groups": "角色组列表",
        "plants": "监测档案列表",
        "shots": "监测影像列表",
        "home": "管理工作台",
    }
    return {
        "catalog": catalog,
        "back": "/?" + urlencode(query),
        "label": labels[catalog],
    }


class DirectoryReturnMixin:
    """从工作台提交普通保存时回到原列表，保留 Django 的继续编辑和弹窗流程。"""

    def response_post_save_change(self, request, obj):
        if "origin_list" in request.GET:
            return HttpResponseRedirect(directory_context(request)["back"])
        return super().response_post_save_change(request, obj)

    def response_post_save_add(self, request, obj):
        if "origin_list" in request.GET:
            return HttpResponseRedirect(directory_context(request)["back"])
        return super().response_post_save_add(request, obj)

    def response_delete(self, request, obj_display, obj_id):
        response = super().response_delete(request, obj_display, obj_id)
        if "origin_list" in request.GET and response.status_code == 302:
            response["Location"] = directory_context(request)["back"]
        return response
