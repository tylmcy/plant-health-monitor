"""打包本地发行源码、浏览器资源与研究文档，使用允许清单选择发布内容。"""

import argparse
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
FOLDER = "plant-monitor-1.0.0"


def files():
    """只发布应用文件、构建产物和文本研究记录；私有原图与工作库留在原目录。"""
    fixed = [
        "manage.py",
        "README.md",
        "requirements.txt",
        "requirements-production.txt",
        "requirements-test.txt",
        "frontend/index.html",
        "frontend/dist/manifest.json",
        "frontend/package.json",
        "frontend/package-lock.json",
        "frontend/tsconfig.json",
        "frontend/vite.config.ts",
    ]
    yield from (ROOT / name for name in fixed)
    for folder, allowed in (
        ("deploy", {".py", ".service", ".timer", ".example", ".md"}),
        ("monitor", {".py", ".html", ".css"}),
        ("garden", {".py"}),
        ("tools", {".py"}),
        ("frontend/src", {".vue", ".ts", ".css", ".webp"}),
        ("frontend/dist", {".html", ".css", ".js", ".webp"}),
        ("docs", {".md", ".svg", ".json", ".py", ".html", ".txt", ".cjs"}),
        ("openspec", {".md", ".yaml"}),
    ):
        yield from sorted(
            p for p in (ROOT / folder).rglob("*") if p.is_file() and p.suffix in allowed
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if not (ROOT / "frontend/dist/index.html").is_file():
        parser.error("请先构建前端。")
    with ZipFile(args.output, "x", compression=ZIP_DEFLATED) as archive:
        for file in files():
            archive.write(file, FOLDER + "/" + file.relative_to(ROOT).as_posix())
