"""从当前构建清单加载共用导航及其样式（测试构建同样适用）。"""

import json
from pathlib import Path

from django import template
from django.conf import settings
from django.templatetags.static import static
from django.utils.html import format_html, format_html_join

from monitor.workspace import directory_context

register = template.Library()
register.simple_tag(directory_context)


@register.simple_tag
def workspace_assets():
    root = Path(settings.TEMPLATES[0]["DIRS"][0])
    manifest = json.loads((root / "manifest.json").read_text())
    entry = manifest["src/adminHeader.ts"]
    css = []

    def collect(chunk):
        for name in chunk.get("imports", []):
            collect(manifest[name])
        css.extend(chunk.get("css", []))

    collect(entry)
    links = format_html_join(
        "",
        '<link rel="stylesheet" href="{}">',
        ((static("app/" + f),) for f in dict.fromkeys(css)),
    )
    return format_html(
        '{}<script type="module" src="{}"></script>',
        links,
        static("app/" + entry["file"]),
    )
