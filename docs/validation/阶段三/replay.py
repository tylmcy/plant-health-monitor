"""阶段三离线回放。从项目根目录设置 PYTHONPATH=.，参数为实拍资料目录。"""

import argparse
import hashlib
import json
import os
from datetime import date
from pathlib import Path

import cv2
import django
import numpy as np
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image, ImageOps
from PIL import __version__ as pillow_version

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "garden.settings")
django.setup()
from monitor.services import classify, score_level
from monitor.vision import crown_mask, evaluate, inspect_photo

HERE = Path(__file__).resolve().parent
BOX = (0.025, 0.025, 0.95, 0.95)


def measure(bgr):
    """两组共用像素和色区，唯一处理差异为冠层掩膜的生成方式。"""
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    green = cv2.inRange(hsv, (39, 45, 28), (90, 255, 255)) > 0
    yellow = cv2.inRange(hsv, (18, 45, 65), (38, 255, 255)) > 0
    brown = cv2.inRange(hsv, (3, 45, 28), (17, 255, 210)) > 0
    h, w = green.shape
    rect = np.zeros_like(green)
    x, y = max(1, int(w * BOX[0])), max(1, int(h * BOX[1]))
    rect[y : y + int(h * BOX[3]) - 2, x : x + int(w * BOX[2]) - 2] = True
    cv2.setRNGSeed(0)
    masks = {"HSV": rect & (green | yellow | brown), "GrabCut": crown_mask(bgr, BOX)}
    labels, metrics = {}, {}
    for name, leaf in masks.items():
        # 1 前景，2 黄色前景，3 褐色前景。
        label = leaf.astype(np.uint8)
        label[leaf & yellow] = 2
        label[leaf & brown] = 3
        labels[name] = label
        count = int(leaf.sum())
        metrics[name] = {
            "cover": round(100 * count / leaf.size, 3),
            **{
                k: round(100 * np.count_nonzero(label == n) / count, 3)
                if count
                else None
                for k, n in (("yellow", 2), ("brown", 3))
            },
        }
    return labels, metrics


def counts(truth, prediction):
    """统计有效标注范围的交并集和各颜色像素数；255 表示无法判读。"""
    keep = truth != 255
    ref, pred = truth[keep], prediction[keep]
    return {
        "intersection": int(((ref > 0) & (pred > 0)).sum()),
        "union": int(((ref > 0) | (pred > 0)).sum()),
        "ref": np.bincount(ref, minlength=4).tolist(),
        "pred": np.bincount(pred, minlength=4).tolist(),
    }


def grid_scores(lines, labels):
    """根据预先固定的归一化单元中心抽样，所有方法都跳过相同的模糊点。"""
    codes = {"0": 0, "g": 1, "y": 2, "b": 3, "?": 255}
    truth = np.array([[codes[c] for c in row] for row in lines])
    output = {}
    for name, label in labels.items():
        h, w = label.shape
        ys = ((np.arange(6) + 0.5) * h / 6).astype(int)
        xs = ((np.arange(8) + 0.5) * w / 8).astype(int)
        output[name] = counts(truth, label[np.ix_(ys, xs)])
    return output


def controlled():
    """构造位置与叶色完全固定的像素真值，改变背景和全图亮度。"""
    truth = np.zeros((320, 400), np.uint8)
    for x, y, angle, kind in [
        (143, 129, 25, 1),
        (246, 124, 145, 1),
        (152, 190, 140, 2),
        (236, 190, 30, 3),
        (200, 149, 90, 1),
    ]:
        cv2.ellipse(truth, (x, y), (53, 23), angle, 0, 360, kind, -1)
    results = []
    for background, color in (("灰底", (165, 165, 165)), ("黄底", (60, 185, 210))):
        for gain in (0.85, 1.0, 1.15):
            palette = np.array([color, (44, 135, 54), (42, 190, 205), (42, 87, 135)])
            frame = np.clip(palette[truth] * gain, 0, 255).astype(np.uint8)
            labels, metrics = measure(frame)
            results.append(
                {
                    "background": background,
                    "gain": gain,
                    "metrics": metrics,
                    "counts": {
                        key: counts(truth, mask) for key, mask in labels.items()
                    },
                }
            )
    baseline = results[1]["metrics"]
    for row in results:
        row["scores"] = {
            key: evaluate(baseline[key], value)[1]
            for key, value in row["metrics"].items()
        }
    return results


def time_series(rows, include_suspect):
    """按文件名的观测日重放，质量与取景失败的行不进入变化率计算。"""
    base = None
    days = {}
    output = []
    for row in rows:
        metrics = row["production"]
        if row["suspect"] and not include_suspect:
            output.append({"status": "归属待核对"})
        elif row["quality"]:
            output.append({"status": row["quality"]})
        elif base is None:
            base = metrics
            output.append({"status": "临时基线"})
        elif not 0.4 <= metrics["cover"] / max(base["cover"], 0.01) <= 2.5:
            output.append({"status": "取景尺度不一致"})
        else:
            score = evaluate(base, metrics)[1]
            days[date.fromisoformat(row["day"])] = [score]
            level, trend = classify(days, score)
            output.append(
                {
                    "status": "评分",
                    "score": score,
                    "absolute": score_level(score),
                    "temporal": level,
                    "trend": trend,
                }
            )
    return output


def run(folder):
    """核对样本完整性并调用正式评估函数；不写业务数据库或照片目录。"""
    manifest = json.loads((HERE / "输入清单.json").read_text())
    grids = json.loads((HERE / "网格标注.json").read_text())
    result = {
        "versions": {
            "opencv": cv2.__version__,
            "numpy": np.__version__,
            "pillow": pillow_version,
        },
        "controlled": controlled(),
        "plants": {},
    }
    for plant in ("薄荷叶", "绿萝"):
        rows = []
        for path in sorted(
            (folder / plant).glob("*.jpg"),
            key=lambda p: tuple(map(int, p.stem.split("."))),
        ):
            key = f"{plant}/{path.name}"
            raw = path.read_bytes()
            if hashlib.sha256(raw).hexdigest() != manifest.get(key):
                raise ValueError(f"照片不匹配输入清单：{key}")
            with Image.open(path) as src:
                img = ImageOps.exif_transpose(src).convert("RGB")
                img.thumbnail((800, 800))
            labels, metrics = measure(cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2BGR))
            cv2.setRNGSeed(0)
            official = inspect_photo(SimpleUploadedFile(path.name, raw), BOX)
            if not official["reason"] and metrics["GrabCut"] != official["metrics"]:
                raise ValueError(f"实验指标与业务指标不一致：{key}")
            day = date(2026, *map(int, path.stem.split(".")))
            row = {
                "file": key,
                "day": day.isoformat(),
                "metrics": metrics,
                "production": official["metrics"],
                "quality": official["reason"],
                "suspect": key == "绿萝/10.26.jpg",
            }
            if key in grids:
                row["grid"] = grid_scores(grids[key], labels)
            rows.append(row)
        for name, include in (("primary", False), ("sensitivity", True)):
            for row, state in zip(rows, time_series(rows, include), strict=True):
                row[name] = state
        result["plants"][plant] = rows
    if set(manifest) != {r["file"] for rows in result["plants"].values() for r in rows}:
        raise ValueError("资料中缺少冻结清单内的照片")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    cv2.setNumThreads(1)
    args.out.write_text(
        json.dumps(run(args.folder), ensure_ascii=False, indent=2) + "\n"
    )
