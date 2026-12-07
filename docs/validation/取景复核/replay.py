"""运行方式见同目录说明。直接比较上传算法在两种取景框下的点分类结果。"""

import json
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps

from monitor.vision import crown_mask

HERE = Path(__file__).resolve().parent


def compare(folder):
    """相对坐标来自对原始照片的目视复核；同一张图两次使用同一随机种子。"""
    labels = json.loads((HERE / "标记.json").read_text())
    for plant, samples in labels.items():
        for day, (bounds, inside, outside) in samples.items():
            with Image.open(folder / plant / (day + ".jpg")) as source:
                img = ImageOps.exif_transpose(source).convert("RGB")
                img.thumbnail((800, 800))
            bgr = cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2BGR)
            x, y, right, bottom = bounds
            crop = (x / 140, y / 100, (right - x) / 140, (bottom - y) / 100)
            results = []
            for box in ((0.025, 0.025, 0.95, 0.95), crop):
                cv2.setRNGSeed(0)
                mask = crown_mask(bgr, box)
                h, w = mask.shape
                for points in (inside, outside):
                    results.append(
                        sum(
                            int(mask[int(py * h / 100), int(px * w / 140)])
                            for px, py in points
                        )
                    )
            print(plant, day, *results, sep="\t", flush=True)


if __name__ == "__main__":
    compare(Path(sys.argv[1]))
