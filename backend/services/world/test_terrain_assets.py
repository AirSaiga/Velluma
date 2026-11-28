# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""世界地形生成物像素契约：无损 WebP 的 alpha 仍是可信陆地蒙版。

Pillow 是离线生成器 scripts/make_terrain_relief.py 的可选依赖；未安装时跳过，
避免给只运行后端测试的环境新增图像依赖。几何判据与 2026-11-24 事故回归一致。
"""
from pathlib import Path

import pytest

Image = pytest.importorskip("PIL.Image", reason="地形生成器的可选依赖 Pillow 未安装")

ROOT = Path(__file__).resolve().parents[3]
ALBEDO = ROOT / "frontend" / "src" / "features" / "world" / "containers" / "terrain" / "albedo-neutral.webp"


def test_albedo_lossless_webp_land_mask():
    """实际解码 albedo，防止假陆地横带、接缝断裂与南极回流。"""
    with Image.open(ALBEDO) as image:
        assert image.format == "WEBP"
        assert image.size == (4096, 2048)
        alpha = image.convert("RGBA").getchannel("A")

    width, height = alpha.size

    def alpha_at(lon: float, lat: float) -> int:
        x = int(((lon - 40 + 540) % 360) / 360 * width)
        y = int((90 - lat) / 180 * height)
        return alpha.getpixel((x, y))

    def row_land_share(lat: float) -> float:
        y = int((90 - lat) / 180 * height)
        row = alpha.crop((0, y, width, y + 1)).tobytes()
        return sum(value > 128 for value in row) / width

    # 大洋中心必须是海，不能因闭合环被取模撕开而出现假陆地。
    for lon, lat in [(-30, 62), (-5, 66), (-38, 62), (-175, 62)]:
        assert alpha_at(lon, lat) == 0, f"大洋（{lon}°, {lat}°）不得是陆地"

    # 66°N 附近是陆地占比最高的一行；接近整行即意味着海上出现横带。
    for index in range(21):
        lat = 60 + index * 0.5
        assert row_land_share(lat) < 0.95, f"{lat}°N 陆地占比异常"

    # 画布边缘 140°W 两侧的育空 / 阿拉斯加必须连续。
    for lon, lat in [(-139.9, 64), (-140.1, 64), (-140, 69), (-150, 65)]:
        assert alpha_at(lon, lat) == 255, f"（{lon}°, {lat}°）应是陆地"

    # 南极与矢量线稿同规则退场，北冰洋中心仍是海。
    assert row_land_share(-70) == 0
    assert row_land_share(-85) == 0
    assert row_land_share(87) == 0
