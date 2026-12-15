"""固定分割随机性后的评分稳定性回归，使用可控纹理而不是实拍隐私照片。"""

from concurrent.futures import ThreadPoolExecutor
from io import BytesIO

import cv2
import numpy as np
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase
from PIL import Image

from .services import score_level
from .vision import crown_mask, evaluate, inspect_photo

BOX = (0.025, 0.025, 0.95, 0.95)


def textured_bgr(seed, yellow=False):
    """生成有纹理、有遮挡的确定性叶冠，足以触发 GrabCut 的随机初始化。"""
    rng = np.random.default_rng(seed)
    height, width = 240, 320
    yy, xx = np.mgrid[0:height, 0:width]
    bgr = np.zeros((height, width, 3), np.uint8)
    bgr[..., 0] = (150 + 40 * np.sin(xx / 17) + 20 * np.cos(yy / 13)).clip(0, 255)
    bgr[..., 1] = (155 + 35 * np.sin(yy / 19) + 20 * np.cos(xx / 11)).clip(0, 255)
    bgr[..., 2] = (160 + 30 * np.sin((xx + yy) / 23)).clip(0, 255)
    for index in range(60):
        cx, cy = rng.integers(40, width - 40), rng.integers(40, height - 40)
        ax, ay = rng.integers(8, 28), rng.integers(8, 24)
        angle = float(rng.integers(0, 180))
        color = (
            (30, 180, 60)
            if yellow and index % 5 == 0
            else tuple(int(v) for v in rng.integers(30, 220, 3))
        )
        cv2.ellipse(
            bgr, (int(cx), int(cy)), (int(ax), int(ay)), angle, 0, 360, color, -1
        )
    noise = rng.integers(-18, 19, (height, width, 3), dtype=np.int16)
    return np.clip(bgr.astype(np.int16) + noise, 0, 255).astype(np.uint8)


def upload(bgr):
    buffer = BytesIO()
    Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)).save(buffer, format="PNG")
    return SimpleUploadedFile("textured.png", buffer.getvalue(), "image/png")


class ScoringStabilityTests(SimpleTestCase):
    def test_grabcut_is_deterministic_for_same_pixels(self):
        """同一像素输入连续 10 次必须得到同一掩膜。"""
        bgr = textured_bgr(7)
        masks = [crown_mask(bgr, BOX) for _ in range(10)]
        self.assertGreater(int(masks[0].sum()), 0)
        for mask in masks[1:]:
            self.assertTrue(np.array_equal(masks[0], mask))

    def test_metrics_and_score_are_repeatable(self):
        """同一基线/当前图各分析 10 次，指标、扣分和总分完全一致。"""
        expected_base = inspect_photo(upload(textured_bgr(7)), BOX)
        expected_current = inspect_photo(upload(textured_bgr(8, yellow=True)), BOX)
        expected_score = evaluate(expected_base["metrics"], expected_current["metrics"])
        for _ in range(10):
            base = inspect_photo(upload(textured_bgr(7)), BOX)
            current = inspect_photo(upload(textured_bgr(8, yellow=True)), BOX)
            self.assertEqual(base["metrics"], expected_base["metrics"])
            self.assertEqual(current["metrics"], expected_current["metrics"])
            score, value = evaluate(base["metrics"], current["metrics"])
            self.assertEqual((score, value), expected_score)
            self.assertEqual(score_level(value), score_level(expected_score[1]))

    def test_concurrent_calls_do_not_change_result(self):
        """两个调用方共享进程 RNG 时，锁与固定种子仍给出同一掩膜。"""
        bgr = textured_bgr(7)
        with ThreadPoolExecutor(max_workers=2) as pool:
            masks = list(pool.map(lambda _: crown_mask(bgr, BOX), range(4)))
        for mask in masks[1:]:
            self.assertTrue(np.array_equal(masks[0], mask))
