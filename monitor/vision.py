"""本地视觉算法，颜色阈值与权重是用于首轮校准的原型参数。"""

import hashlib
import io
import threading

import cv2
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

LIMIT = 10 * 1024 * 1024
# GrabCut 的 GMM 初始化使用进程级 RNG；固定种子并串行化，避免同图不同分。
_GRABCUT_LOCK = threading.Lock()


def crown_mask(bgr, box):
    """在相对坐标框内分割枝叶，返回与分析图等大的布尔掩膜。"""
    h, w = bgr.shape[:2]
    x, y, bw, bh = box
    rect = (
        max(1, int(x * w)),
        max(1, int(y * h)),
        int(bw * w) - 2,
        int(bh * h) - 2,
    )
    mask = np.zeros((h, w), np.uint8)
    with _GRABCUT_LOCK:
        cv2.setRNGSeed(0)
        cv2.grabCut(bgr, mask, rect, None, None, 3, cv2.GC_INIT_WITH_RECT)
    return (mask & 1).astype(bool)


def inspect_photo(upload, box):
    """限制解码规模，统一方向和尺寸，提取框内冠层与黄褐色面积。"""
    if not upload or upload.size > LIMIT:
        raise ValueError("请选择 10 MB 以内的 JPEG、PNG 或 WebP 照片。")
    raw = upload.read()
    try:
        with Image.open(io.BytesIO(raw)) as src:
            if (
                src.format not in ("PNG", "JPEG", "WEBP")
                or src.width * src.height > 18_000_000
            ):
                raise ValueError("请上传 1800 万像素以内的 JPEG、PNG 或 WebP。")
            mime = Image.MIME[src.format]
            img = ImageOps.exif_transpose(src).convert("RGB")
            img.thumbnail((800, 800))
    except (OSError, UnidentifiedImageError, Image.DecompressionBombError) as exc:
        raise ValueError("文件无法读取，请重新选择照片。") from exc
    bgr = cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2BGR)
    h, w = bgr.shape[:2]
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    reason = ""
    if min(h, w) < 64:
        reason = "图像过小，请靠近植物重新拍摄。"
    elif gray.mean() < 32 or gray.mean() > 245:
        reason = "曝光不足或过亮，请在接近基线的光照下重拍。"
    elif cv2.Laplacian(gray, cv2.CV_64F).var() < 12:
        reason = "边缘不清晰，请对焦叶片后重拍。"
    metrics = {}
    if not reason:
        leaf = crown_mask(bgr, box)
        count = int(leaf.sum())
        if count < w * h * 0.01:
            reason = "植株区域太小，请重新框选枝叶或调整背景。"
        else:
            hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
            yellow = leaf & (cv2.inRange(hsv, (18, 45, 65), (38, 255, 255)) > 0)
            brown = leaf & (cv2.inRange(hsv, (3, 45, 28), (17, 255, 210)) > 0)
            metrics = {
                "yellow": round(yellow.sum() / count * 100, 3),
                "brown": round(brown.sum() / count * 100, 3),
                "cover": round(count / (w * h) * 100, 3),
            }
            bgr[~leaf] //= 3
            bgr[yellow] = (42, 210, 255)
            bgr[brown] = (100, 67, 200)
    _, overlay = cv2.imencode(".jpg", bgr)
    return {
        "raw": raw,
        "mime": mime,
        "overlay": overlay.tobytes(),
        "metrics": metrics,
        "reason": reason,
        "digest": hashlib.sha256(raw).hexdigest(),
    }


# 指标上限、扣满分的百分点变化及变化方向，同时供报告与计算使用。
SCORING_RULES = {
    "yellow": {"cap": 40, "span": 20, "direction": 1},
    "brown": {"cap": 40, "span": 20, "direction": 1},
    "cover": {"cap": 20, "span": 25, "direction": -1},
}


def evaluate(base, current):
    """按百分点差异扣分，各项独立封顶。"""
    losses = {}
    for key, rule in SCORING_RULES.items():
        delta = rule["direction"] * (current[key] - base[key])
        losses[key] = round(rule["cap"] * min(1, max(0, delta / rule["span"])), 2)
    return losses, round(100 - sum(losses.values()), 2)


def preview_score(base, current):
    """平滑试算使用相对基线变化，弱化小波动并逐步逼近上下限。"""
    losses = {}
    for key, rule in SCORING_RULES.items():
        # 冠层变化还会受到取景和拍摄距离影响，因此使用较宽的变化尺度。
        scale = 40 if key == "cover" else rule["span"]
        change = rule["direction"] * (current[key] - base[key]) / scale
        fraction = change**2 / (1 + change**2)
        ratio = 0.95 - (0.85 if change >= 0 else -0.04) * fraction
        losses[key] = round(rule["cap"] * (1 - ratio), 2)
    return {
        "metrics": current,
        "deductions": losses,
        "score": round(100 - sum(losses.values()), 2),
    }
