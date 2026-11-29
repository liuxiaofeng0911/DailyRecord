"""生成 PWA 图标：以 `scripts/assets/app-icon.png` 这张照片卡片为唯一素材。

处理方式：
- 按最长边补成正方形，背景取素材四角颜色的均值，不拉伸画面；
- 正方形外再留 5% 内边距，避免素材（卡片与投影）贴边被系统遮罩切掉；
- 输出 icon-192 / icon-512 / icon-maskable-512 / apple-touch-icon-180；
- maskable 版把画面缩到 78% 安全区，避免 Android 圆形遮罩切掉卡片。

用法：python scripts/gen_icons.py [源图路径]
依赖：pillow（仅生成时使用，不进后端依赖）
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = ROOT / "scripts" / "assets" / "app-icon.png"
OUT = ROOT / "frontend" / "public" / "icons"
MASTER = 1024
SAFE_RATIO = 0.78
# 素材四周留白比例：源图内容几乎贴边（下边距 0px），直接输出会被系统圆角遮罩切到卡片
PAD_RATIO = 0.05


def corner_background(image: Image.Image) -> tuple[int, int, int]:
    width, height = image.size
    points = [(1, 1), (width - 2, 1), (1, height - 2), (width - 2, height - 2)]
    colors = [image.getpixel(point) for point in points]
    return tuple(round(sum(color[index] for color in colors) / len(colors)) for index in range(3))


def to_square(image: Image.Image, background: tuple[int, int, int]) -> Image.Image:
    inner = max(image.size)
    side = round(inner * (1 + 2 * PAD_RATIO))
    canvas = Image.new("RGB", (side, side), background)
    canvas.paste(image, ((side - image.width) // 2, (side - image.height) // 2))
    return canvas


def to_maskable(artwork: Image.Image, background: tuple[int, int, int]) -> Image.Image:
    side = artwork.width
    canvas = Image.new("RGB", (side, side), background)
    inner_side = int(side * SAFE_RATIO)
    inner = artwork.resize((inner_side, inner_side), Image.LANCZOS)
    offset = (side - inner_side) // 2
    canvas.paste(inner, (offset, offset))
    return canvas


def main() -> None:
    source = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_SOURCE
    if not source.exists():
        raise SystemExit(f"找不到图标素材：{source}")

    image = Image.open(source).convert("RGB")
    background = corner_background(image)
    artwork = to_square(image, background).resize((MASTER, MASTER), Image.LANCZOS)

    OUT.mkdir(parents=True, exist_ok=True)
    artwork.resize((512, 512), Image.LANCZOS).save(OUT / "icon-512.png", optimize=True)
    artwork.resize((192, 192), Image.LANCZOS).save(OUT / "icon-192.png", optimize=True)
    artwork.resize((180, 180), Image.LANCZOS).save(
        OUT / "apple-touch-icon-180.png", optimize=True
    )
    to_maskable(artwork, background).resize((512, 512), Image.LANCZOS).save(
        OUT / "icon-maskable-512.png", optimize=True
    )

    print(f"图标已生成：{OUT}（素材：{source.name}）")


if __name__ == "__main__":
    main()
