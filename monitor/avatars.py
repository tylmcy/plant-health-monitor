"""将上传的头像规范为小尺寸图像，然后保存到账号。"""

from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError


def encode_avatar(upload):
    """检查实际图片格式与尺寸，去除元数据并裁成正方形。"""
    if not upload or not 0 < upload.size <= 5 * 1024 * 1024:
        raise ValueError("请选择 5 MB 以内的 JPEG、PNG 或 WebP 图片。")
    try:
        with Image.open(upload) as image:
            if (
                image.format not in {"JPEG", "PNG", "WEBP"}
                or image.width * image.height > 18_000_000
            ):
                raise ValueError("请选择 1800 万像素以内的 JPEG、PNG 或 WebP 图片。")
            square = ImageOps.fit(
                ImageOps.exif_transpose(image).convert("RGBA"),
                (256, 256),
                method=Image.Resampling.LANCZOS,
            )
            output = BytesIO()
            square.save(output, "WEBP", quality=85)
    except (OSError, UnidentifiedImageError, Image.DecompressionBombError) as exc:
        raise ValueError("图片无法读取，请重新选择。") from exc
    return output.getvalue()
