# -*- coding: utf-8 -*-
# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
# Velluma - AI novel writing assistant
# Copyright (C) 2026 Velluma contributors
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published
# by the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# Along with this program. If not, see <https://www.gnu.org/licenses/>.

"""生成活舆图的「雕塑地形」——陆地轮廓内的瓷白晕渲（明暗两套）。

====================================================================
用途
----
世界页 2.5D 模式下，地形平面的陆地不再用平涂渐变，而是填一张与舆图**同一投影**的
晕渲图：真实海拔的起伏感（山脊受光、谷地落影），颜色退成瓷白/石墨两种材质。

输出（生成物，手改会被覆盖）：
    frontend/src/features/world/containers/terrain/relief-light.webp   4096×2048 RGBA（有损 WebP，各约 400 KB）
    frontend/src/features/world/containers/terrain/relief-dark.webp
    frontend/src/features/world/containers/terrain/height.png          1024×512 L（真实 R 通道高度）
    frontend/src/features/world/containers/terrain/albedo-neutral.webp 4096×2048 RGBA（无损 WebP：云白陆地 + 精细海岸 alpha）
    frontend/src/features/world/containers/terrain/normal.webp         4096×2048 RGB（真实海拔细尺度法线）
晕渲在活舆图里作 SVG pattern 的陆地填充（WorldMap.vue 的 ATLAS_RELIEF_DEFS），海面透明。
height.png 直接由源图 R 通道重采样/回卷得到，绝不从晕渲亮度反推；供 worldTerrainScene 做真实网格位移。

原料（都在 data/atlas-src/，目录已 gitignore，不入库）：
    earth_bump_roughness_clouds_4096.jpg  全球海拔（取 R 通道）
        来源：Solar System Scope 地球贴图 https://www.solarsystemscope.com/textures/
        许可：CC BY 4.0（署名见上；经 three.js 示例仓库取得并再缩放/合并）
        https://raw.githubusercontent.com/mrdoob/three.js/dev/examples/textures/planets/earth_bump_roughness_clouds_4096.jpg
    ne_50m_land.geojson                   陆地多边形（Natural Earth，公共领域）
        https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_50m_land.geojson

投影
----
与 scripts/make_blank_atlas.py 生成的 blankAtlas.ts 逐像素一致——等距圆柱、中央经线 40°E：
    x = (wrap(lon - 40) + 180) / 360 * W        y = (90 - lat) / 180 * H
源图中央经线是 0°，这里整体左移 40/360 个图宽；极点方向不重采样（比例本就是 2:1）。
⚠ 改 blankAtlas 的投影/中央经线必须同步改这里并重跑，否则浮雕与海岸线错位。
⚠ 上面的取模式只用于查单点位置。陆地**多边形**不能按它栅格化（取模会把环在画布边缘撕开）——
掩膜在源数据自带的 ±180° 坐标系里画完再整体平移同样的 40/360 图宽，见 land_mask()。

用法
----
    python scripts/make_terrain_relief.py              # 生成晕渲/无损 albedo WebP + 高度 PNG + 细尺度法线
    python scripts/make_terrain_relief.py --preview    # 另出一张调色预览拼图到 data/acceptance/
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "atlas-src"
OUT_DIR = ROOT / "frontend" / "src" / "features" / "world" / "containers" / "terrain"
PREVIEW = ROOT / "data" / "acceptance" / "world-reshape-2026-11-23" / "relief-preview.png"

CENTER_LON = 40.0
W, H = 4096, 2048
HEIGHT_W, HEIGHT_H = 1024, 512
# 与 terrainMesh.TERRAIN_HEIGHT_SCALE 同步；高分辨率法线只补细尺度光照，不抬高网格遮挡标记。
DETAIL_HEIGHT_SCALE = 5.0
DETAIL_NORMAL_EXAGGERATION = 1.4

# 石膏材质：阴影与受光两端色（明/暗两套，0..255 书写、内部归一）。冷青只留给系统色，这里保持中性瓷白与石墨。
# t0/t1/gamma 把亮度 lum 映射成「阴影色→受光色」的插值：平原 lum≈0.93。浅色让平原落在瓷白；
# 深色把平原压回石墨（t≈0.24），只有真正受光的坡面才泛冷光——否则整片陆地会亮成月面。
THEMES = {
    "light": {"shadow": (212, 221, 227), "light": (253, 254, 255), "sea": (228, 236, 240), "t0": 0.74, "t1": 1.0, "gamma": 1.0},
    "dark": {
        "mode": "relief", "shadow": (15, 22, 28), "base": (30, 40, 48), "light": (78, 92, 104), "sea": (24, 34, 43),
        "lit": 0.26, "lit_gamma": 1.8, "dark": 0.26, "dark_gamma": 1.2,
    },
}
# 高度夸张（两档尺度各一）：细尺度出山脊肌理，粗尺度出山脉/高原的大形态——石膏感主要靠后者。
# 这是地图底衬而不是地形图（2026-11-23 视觉复核：第一版「皱锡纸」抢标记的戏）——细尺度只留一成权重，
# 粗尺度放宽模糊半径、压低夸张，让山系成为柔和的大块面而不是成片的白灰团。
EXAG_FINE, EXAG_COARSE = 40.0, 125.0
SIGMA_FINE, SIGMA_COARSE = 1.3, 9.0
SHADE_FINE_WEIGHT = 0.12
AZIMUTH_DEG = 315.0  # 光来自西北（地图晕渲惯例：左上受光，右下落影）
ALTITUDE_DEG = 42.0


# ---------------------------------------------------------------- 几何 ----

def project(lon: float, lat: float) -> tuple[float, float]:
    """单点经纬度 → 图上位置（经度取模回 [-180, 180)，x ∈ [0, W)）。与 make_blank_atlas.project 同式。

    ⚠ 只用于查「某个点落在图上哪里」，不可用于多边形栅格化——取模会把连续的环在画布边缘
    撕成两半（事故见 land_mask()）。
    """
    r = (lon - CENTER_LON + 540.0) % 360.0 - 180.0
    return (r + 180.0) / 360.0 * W, (90.0 - lat) / 180.0 * H


def _box(mask: np.ndarray, lon: float, lat: float) -> float:
    """某个经纬度处 3×3 像素窗口的平均陆地覆盖率（经度方向首尾相接，接缝两侧的探针取得到值）。"""
    x, y = project(lon, lat)
    window = np.take(mask, [int(y) - 1, int(y), int(y) + 1], axis=0, mode="clip")
    return float(np.take(window, [int(x) - 1, int(x), int(x) + 1], axis=1, mode="wrap").mean())


def _signed_area(ring: list[tuple[float, float]]) -> float:
    """经纬度环的有向面积（平方度）；等距圆柱下与像素面积成正比。"""
    return 0.5 * sum(
        ring[i][0] * ring[(i + 1) % len(ring)][1] - ring[(i + 1) % len(ring)][0] * ring[i][1]
        for i in range(len(ring))
    )


ANTARCTICA_MEAN_LAT = -63.0  # 与 make_blank_atlas.build_land 同一规则：平均纬度低于此的环 = 南极大陆及其陆缘


def assert_mask_sane(mask: np.ndarray, expected_share: float) -> None:
    """掩膜自检：专防「环被画布边缘撕开后裂口横拉成弦」这一类静默坏图（2026-11-24 事故）。

    坏图的特征是成片的海变陆、成片的陆变海，所以查的是不依赖细节的硬事实：几处大洋中心
    必须是海、画布接缝两侧的陆地必须连续、60°N–70°N 不得出现横贯全图的陆地、南极整片退场、
    栅格总面积必须与源多边形面积吻合。⚠ 面积基准只能来自数据本身——等距圆柱会把极区拉大，
    不能拿「地球陆地 29%」来对（去掉南极后全图陆地约 24%）。
    """
    problems: list[str] = []
    for lon, lat, name in [(-5.0, 66.0, "挪威海"), (-38.0, 62.0, "拉布拉多海"), (-175.0, 62.0, "北太平洋"),
                           (170.0, 71.0, "东西伯利亚海"), (-40.0, -55.0, "南大西洋"), (170.0, -50.0, "南太平洋")]:
        if _box(mask, lon, lat) > 0.05:
            problems.append(f"{name}（{lon:.0f}°, {lat:.0f}°）被画成了陆地")
    rows = lambda lat: mask[int((90.0 - lat) / 180.0 * H)]
    if rows(87.0).mean() > 0.02:
        problems.append("北冰洋 87°N 整行应是海")
    # 66°N 是全球陆地占比最高的一行（约八成），正常不会到 98%——到了就是有弦横在海上。
    if max(rows(lat).mean() for lat in np.arange(60.0, 70.01, 0.5)) > 0.98:
        problems.append("60°N–70°N 之间出现横贯全图的陆地")
    if rows(-70.0).mean() > 0.02 or rows(-85.0).mean() > 0.02:
        problems.append("南极大陆应整片退场（与线稿同一规则）")
    for lon, lat, name in [(-139.5, 64.0, "育空"), (-140.5, 64.0, "阿拉斯加"), (-139.0, 69.0, "马更些三角洲东"), (-141.0, 69.0, "阿拉斯加北坡")]:
        if _box(mask, lon, lat) < 0.9:
            problems.append(f"{name}（{lon:.1f}°, {lat:.0f}°）应是陆地——画布边缘两侧必须连续")
    share = float((mask > 0.5).mean())
    if abs(share - expected_share) > 0.015:
        problems.append(f"陆地占全图 {share:.1%}，与源多边形面积 {expected_share:.1%} 对不上（相差超过 1.5 个百分点）")
    if problems:
        raise ValueError("陆地掩膜自检失败：\n  - " + "\n  - ".join(problems))


def land_mask() -> np.ndarray:
    """陆地掩膜（0..1，抗锯齿）。南极大陆不进掩膜——线稿层早已摘除它，立体档沿用同一规则。

    做法：直接在源数据自带的坐标系里画（中央经线 0°，-180° 在左缘、+180° 在右缘），画完
    整幅再平移到中央经线 40°E。Natural Earth 的陆地环在这个坐标系里本就是平面简单环——
    跨 ±180° 的多边形已被数据集切成两片、各自沿画布边缘闭合；贴出画布的部分由 ImageDraw
    裁掉，所以不需要任何解卷或回卷。

    ⚠ 事故（2026-11-24，用户截图抓获）：首版先「解卷」经度再调 project()，而 project() 里的
    `% 360` 把解卷结果又卷了回去——凡是跨过画布边缘（140°W：阿拉斯加/育空、南极）的环都被
    撕成两半，填充时裂口处横拉一条弦：60°N–70°N 横贯全图的假陆地横带（首屏 60°N 处一条
    横穿整个舞台的直线）、南极只剩一圈边缘加一条阶梯状尾巴、阿拉斯加西半侧被切掉。
    修完由 assert_mask_sane() 把关，坏图不再静默产出。
    """
    ss = 2  # 超采样倍数
    canvas = Image.new("L", (W * ss, H * ss), 0)
    draw = ImageDraw.Draw(canvas)
    gj = json.loads((SRC / "ne_50m_land.geojson").read_text(encoding="utf-8"))
    expected_area = 0.0  # 实际画下去的多边形面积（平方度），供自检对账
    for feat in gj["features"]:
        geom = feat["geometry"]
        polys = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]
        for rings in polys:
            if not rings or len(rings[0]) < 3:
                continue
            if sum(lat for _, lat in rings[0]) / len(rings[0]) < ANTARCTICA_MEAN_LAT:
                continue  # 南极大陆及其陆缘：等距圆柱下被拉成横贯全图的一条，且线稿层不画它
            for index, ring in enumerate(rings):
                # 警示：环内若出现 >180° 的经度跳变，说明源数据没在 ±180° 处切开——直接画会横拉假直线。
                if any(abs(ring[i][0] - ring[i - 1][0]) > 180.0 for i in range(1, len(ring))):
                    raise ValueError("陆地环跨 ±180° 处未被切开，需先在源数据按切线切分")
                pts = [((lon + 180.0) / 360.0 * W * ss, (90.0 - lat) / 180.0 * H * ss) for lon, lat in ring]
                if len(pts) >= 3:
                    draw.polygon(pts, fill=255 if index == 0 else 0)  # 外环填实，内环（湖泊）挖空
                    expected_area += abs(_signed_area(ring)) * (1.0 if index == 0 else -1.0)
    big = np.asarray(canvas, dtype=np.uint8)
    # 平移到中央经线 40°E：整体左移 40/360 图宽，与 project() 及 build() 里 elev 的 np.roll 同向同量。
    big = np.roll(big, -int(round(CENTER_LON / 360.0 * W * ss)), axis=1)
    small = Image.fromarray(big, "L").resize((W, H), Image.LANCZOS)
    mask = np.asarray(small, dtype=np.float32) / 255.0
    assert_mask_sane(mask, expected_area / (360.0 * 180.0))
    return mask


# ---------------------------------------------------------------- 滤波 ----

def gaussian_blur(a: np.ndarray, sigma: float) -> np.ndarray:
    """可分离高斯模糊（FFT 实现，零额外依赖）。经度方向天然周期；纬度方向先镜像再裁回。"""
    if sigma <= 0:
        return a
    pad = int(math.ceil(3 * sigma))
    v = np.pad(a, ((pad, pad), (0, 0)), mode="reflect")
    fy = np.fft.fftfreq(v.shape[0])[:, None]
    fx = np.fft.rfftfreq(v.shape[1])[None, :]
    kern = np.exp(-2 * (math.pi ** 2) * (sigma ** 2) * (fx ** 2 + fy ** 2))
    v = np.fft.irfft2(np.fft.rfft2(v) * kern, s=v.shape)
    return v[pad:-pad, :]


def hillshade(elev: np.ndarray, sigma: float, exaggeration: float) -> np.ndarray:
    """以平滑后的高程场算法线，返回 0..1 的受光量（朗伯）。"""
    z = gaussian_blur(elev, sigma)
    # 像素→真实尺度：源图海拔 0..1 约对应 0..9000 m，赤道 1px ≈ 360/W 度 ≈ 9.8 km，
    # 故 坡度 ≈ (d海拔/px)·(9000/9800)·夸张系数
    scale = exaggeration * (9000.0 / 9800.0)
    dy, dx = np.gradient(z)
    nx, ny = -dx * scale, dy * scale  # 屏幕 y 向下，法线 y 分量取反
    nz = np.ones_like(z)
    norm = np.sqrt(nx * nx + ny * ny + nz * nz)
    az, alt = math.radians(AZIMUTH_DEG), math.radians(ALTITUDE_DEG)
    lx, ly = math.sin(az) * math.cos(alt), -math.cos(az) * math.cos(alt)  # 西北：x 负 y 负
    lz = math.sin(alt)
    dot = (nx * lx + ny * ly + nz * lz) / norm
    return np.clip(dot, 0.0, 1.0)


# ---------------------------------------------------------------- 主流程 ----

def build() -> dict[str, np.ndarray]:
    src = Image.open(SRC / "earth_bump_roughness_clouds_4096.jpg").convert("RGB")
    if src.size != (W, H):
        src = src.resize((W, H), Image.LANCZOS)
    rgb = np.asarray(src, dtype=np.float32) / 255.0
    elev = rgb[..., 0]  # R = 海拔
    # 源图中央经线 0° → 本图 40°E：左移 40/360 个图宽
    elev = np.roll(elev, -int(round(CENTER_LON / 360.0 * W)), axis=1)

    mask = land_mask()

    # 只在陆地内取海拔；海面置零后再模糊，海岸处自然过渡到低地
    z = elev * mask
    fine = hillshade(z, SIGMA_FINE, EXAG_FINE)          # 山脊肌理
    coarse = hillshade(z, SIGMA_COARSE, EXAG_COARSE)    # 山脉 / 高原的大形态
    shade = SHADE_FINE_WEIGHT * fine + (1.0 - SHADE_FINE_WEIGHT) * coarse

    # 高地整体略亮（高原抬升感）；海岸向内数像素做倒角，免得浮雕在岸线处生硬截断
    plateau = gaussian_blur(z, 9.0)
    plateau = plateau / (plateau.max() or 1.0)
    inner = np.clip(gaussian_blur(mask, 3.0) * 1.6, 0.0, 1.0)
    # 压低明暗幅度（平原≈0.95 落瓷白，只有真正背光的坡面才沉到阴影端），最后整体再平滑一次去碎斑
    lum = 0.70 + 0.36 * shade + 0.05 * plateau
    lum = gaussian_blur(lum, 1.0)
    lum = 1.0 - (1.0 - lum) * (0.35 + 0.65 * inner)  # 岸线处阴影强度收回，留一圈柔光边
    lum = np.clip(lum, 0.0, 1.0)

    # height 是真实源图 R 通道（仅做投影回卷），与 lum/shade 完全分离。
    # 警示：Three.js 网格必须消费这个字段，不能从晕渲亮度反推海拔。
    out = {
        "height": elev,
        "lum": lum,
        "mask": mask,
        "rel": gaussian_blur(shade, 1.0) - math.sin(math.radians(ALTITUDE_DEG)),
    }
    for name, pal in THEMES.items():
        sh = np.array(pal["shadow"], dtype=np.float32) / 255.0
        li = np.array(pal["light"], dtype=np.float32) / 255.0
        if pal.get("mode") == "relief":
            # 深色按「相对平地的起伏」取光。朗伯光照下平地本就是全亮（lum≈1），按绝对亮度取高光会把
            # 整片平坦陆地点亮成月面；这里以平地受光量为零点——平地石墨、迎光坡面泛冷光、背光坡面压暗。
            base = np.array(pal["base"], dtype=np.float32) / 255.0
            relax = (0.35 + 0.65 * inner)[..., None]
            h = (np.clip(out["rel"] / pal["lit"], 0.0, 1.0) ** pal.get("lit_gamma", 1.6))[..., None] * relax
            s = (np.clip(-out["rel"] / pal["dark"], 0.0, 1.0) ** pal.get("dark_gamma", 1.2))[..., None] * relax
            color = base * (1.0 - h) + li * h - (base - sh) * s * 0.7
        else:
            t = np.clip((lum - pal["t0"]) / (pal["t1"] - pal["t0"]), 0.0, 1.0) ** pal["gamma"]
            t = t[..., None]
            color = sh * (1.0 - t) + li * t
        rgba = np.concatenate([color, mask[..., None]], axis=2)
        out[name] = rgba
    return out


def save(name: str, rgba: np.ndarray) -> Path:
    """存 WebP（有损 q84 + alpha）：平滑晕渲压到几百 KB；PNG 母版不进仓库（需要时重跑即得）。"""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / f"relief-{name}.webp"
    Image.fromarray((np.clip(rgba, 0, 1) * 255).astype(np.uint8), "RGBA").save(
        path, "WEBP", quality=84, method=6
    )
    return path


def save_height_and_albedo(height: np.ndarray, mask: np.ndarray) -> tuple[Path, Path, Path]:
    """保存真实高度场、瓷白 albedo 与高分辨率法线。

    高度只取 build() 从源图 R 通道读出的 elev，不混入 hillshade/lum。
    albedo 用明亮的冷调瓷白色提供海陆明度差，alpha 来自 Natural Earth 陆地掩膜；
    法线直接从 4096×2048 真实海拔求梯度，补回低分辨率网格无法表达的细山脊。
    几何位移、法线细节与 albedo 三者同源，绝不从晕渲亮度反推海拔。
    """
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    height_img = Image.fromarray(np.rint(np.clip(height, 0, 1) * 255).astype(np.uint8), "L").resize(
        (HEIGHT_W, HEIGHT_H), Image.LANCZOS
    )
    height_path = OUT_DIR / "height.png"
    height_img.save(height_path, "PNG", optimize=True)

    h = np.clip(height, 0, 1)
    a = np.clip(mask, 0, 1)
    # 新版冷蓝现代舆图：低地淡云蓝、高地云白，沿海岸收一圈窄瓷光；不引入任何暖沙色。
    low = np.array((207, 222, 228), dtype=np.float32)
    high = np.array((250, 252, 253), dtype=np.float32)
    t = np.sqrt(h)[..., None]
    rgb = low * (1.0 - t) + high * t
    inner = gaussian_blur(mask, 5.0)
    coast = np.clip((mask - inner) * 3.2, 0.0, 0.55)[..., None]
    rgb = rgb * (1.0 - coast) + 255.0 * coast
    rgba = np.concatenate([rgb, a[..., None] * 255.0], axis=2)
    albedo_path = OUT_DIR / "albedo-neutral.webp"
    albedo_rgba = np.rint(rgba).astype(np.uint8)
    Image.fromarray(albedo_rgba, "RGBA").save(
        albedo_path, "WEBP", lossless=True, quality=100, method=6
    )
    # 无损不只是编码参数：保存后重解码逐像素对拍，确保 alpha 蒙版与颜色都零漂移。
    with Image.open(albedo_path) as saved_albedo:
        if not np.array_equal(np.asarray(saved_albedo.convert("RGBA")), albedo_rgba):
            raise RuntimeError("无损 albedo WebP 保存前后 RGBA 不一致")

    # PlaneGeometry 的 v 轴向上，而图片行向下，因此 G 使用 +dy（与 hillshade 的法线约定一致）。
    # 梯度乘回每图像素对应的世界尺度，保留真实细山脊；只轻模糊去 JPEG 碎噪，不做大尺度平滑。
    detail = gaussian_blur(height, 0.75)
    dy, dx = np.gradient(detail)
    gradient_scale = DETAIL_HEIGHT_SCALE * (W / 900.0) * DETAIL_NORMAL_EXAGGERATION
    nx = -dx * gradient_scale
    ny = dy * gradient_scale
    # 平原微小坡度归零，山脉保留细节：避免整幅地图像皱纸，故事标记才有安静的底衬。
    relief_weight = np.clip((np.sqrt(nx * nx + ny * ny) - 0.025) / 0.18, 0.0, 1.0)
    relief_weight = relief_weight * relief_weight * (3.0 - 2.0 * relief_weight)
    nx *= relief_weight
    ny *= relief_weight
    nz = np.ones_like(detail)
    length = np.sqrt(nx * nx + ny * ny + nz * nz)
    normal = np.stack((nx / length, ny / length, nz / length), axis=2)
    normal_rgb = np.rint((normal * 0.5 + 0.5) * 255).astype(np.uint8)
    normal_path = OUT_DIR / "normal.webp"
    Image.fromarray(normal_rgb, "RGB").save(normal_path, "WEBP", quality=98, method=6)
    return height_path, albedo_path, normal_path


def preview(fields: dict[str, np.ndarray]) -> None:
    """调色预览：明暗各一张（叠在海色上）——东西亚半幅 + 日本海—朝鲜半岛原尺寸裁片。"""
    PREVIEW.parent.mkdir(parents=True, exist_ok=True)
    tiles = []
    for name in ("light", "dark"):
        pal = THEMES[name]
        img = Image.fromarray((np.clip(fields[name], 0, 1) * 255).astype(np.uint8), "RGBA")
        bg = Image.new("RGBA", img.size, tuple(pal["sea"]) + (255,))
        bg.alpha_composite(img)
        full = bg.convert("RGB")
        x0, x1 = int(round((60 - 40 + 180) / 360 * W)), int(round((150 - 40 + 180) / 360 * W))
        y0, y1 = int(round((90 - 58) / 180 * H)), int(round((90 - 5) / 180 * H))
        tiles.append(full.crop((x0, y0, x1, y1)).resize((1200, int(1200 * (y1 - y0) / (x1 - x0))), Image.LANCZOS))
        jx0, jy0 = int(round((122 - 40 + 180) / 360 * W)), int(round((90 - 48) / 180 * H))
        tiles.append(full.crop((jx0, jy0, jx0 + 600, jy0 + 340)).resize((1200, 680), Image.LANCZOS))
    sheet = Image.new("RGB", (1200, sum(t.height for t in tiles) + 12 * (len(tiles) - 1)), (255, 255, 255))
    y = 0
    for t in tiles:
        sheet.paste(t, (0, y))
        y += t.height + 12
    sheet.save(PREVIEW)
    print(f"预览：{PREVIEW}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview", action="store_true", help="另出一张调色预览拼图")
    args = ap.parse_args()
    fields = build()
    for name in THEMES:
        path = save(name, fields[name])
        print(f"{path.relative_to(ROOT)}  {path.stat().st_size / 1024:.0f} KB")
    for path in save_height_and_albedo(fields["height"], fields["mask"]):
        print(f"{path.relative_to(ROOT)}  {path.stat().st_size / 1024:.0f} KB")
    if args.preview:
        preview(fields)


if __name__ == "__main__":
    main()
