# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
WIDTH, HEIGHT = 2480, 900
MARGIN, GAP = 56, 32
CARD_W, IMAGE_H = 768, 480
CARD_Y = 172

canvas = Image.new("RGB", (WIDTH, HEIGHT), "#080e15")
draw = ImageDraw.Draw(canvas)

font_regular = r"C:\Windows\Fonts\msyh.ttc"
font_bold = r"C:\Windows\Fonts\msyhbd.ttc"
title = ImageFont.truetype(font_bold, 34)
subtitle = ImageFont.truetype(font_regular, 17)
state_title = ImageFont.truetype(font_bold, 23)
body = ImageFont.truetype(font_regular, 16)
small = ImageFont.truetype(font_regular, 14)

# Background atmosphere: restrained cool light rather than decorative neon.
glow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
glow_draw = ImageDraw.Draw(glow)
glow_draw.ellipse((-250, -430, 1150, 440), fill=(66, 174, 194, 30))
glow_draw.ellipse((1550, -500, 2750, 260), fill=(67, 112, 153, 20))
glow = glow.filter(ImageFilter.GaussianBlur(110))
canvas = Image.alpha_composite(canvas.convert("RGBA"), glow)
draw = ImageDraw.Draw(canvas)

draw.text((MARGIN, 42), "世界舆图 · 次世代视觉设计稿", font=title, fill="#edf4f7")
draw.text(
    (MARGIN, 101),
    "三态同源 · 地图主舞台 / 时间状态轴 / 按需协作层 · 冷色系统，暖色叙事",
    font=subtitle,
    fill="#8196a4",
)

states = [
    ("default.png", "01  默认舆图", "收起低频入口，让世界本身成为首屏主角。"),
    ("timeline.png", "02  编年展开", "事件密度与三条泳道联动当前地图时间切片。"),
    ("ai.png", "03  AI 共创展开", "提案进入对话流，确认前不落库，采纳后可追溯。"),
]

for index, (filename, heading, caption) in enumerate(states):
    x = MARGIN + index * (CARD_W + GAP)
    # Soft card shadow and a single foreground surface level.
    shadow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    shadow_draw = ImageDraw.Draw(shadow)
    shadow_draw.rounded_rectangle((x, CARD_Y + 10, x + CARD_W, CARD_Y + IMAGE_H + 18), 20, fill=(0, 0, 0, 150))
    shadow = shadow.filter(ImageFilter.GaussianBlur(20))
    canvas = Image.alpha_composite(canvas, shadow)

    image = Image.open(ROOT / filename).convert("RGB").resize((CARD_W, IMAGE_H), Image.Resampling.LANCZOS)
    mask = Image.new("L", (CARD_W, IMAGE_H), 0)
    mask_draw = ImageDraw.Draw(mask)
    mask_draw.rounded_rectangle((0, 0, CARD_W, IMAGE_H), 16, fill=255)
    canvas.paste(image, (x, CARD_Y), mask)
    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle((x, CARD_Y, x + CARD_W, CARD_Y + IMAGE_H), 16, outline="#263946", width=1)
    draw.text((x, CARD_Y + IMAGE_H + 25), heading, font=state_title, fill="#dce8ed")
    draw.text((x, CARD_Y + IMAGE_H + 67), caption, font=body, fill="#8297a4")

# Palette footer documents the visual hierarchy at a glance.
footer_y = 838
draw.text((MARGIN, footer_y), "色彩角色", font=small, fill="#607684")
palette = [
    ("深空背景", "#080e15"),
    ("石墨浮层", "#162432"),
    ("系统冷光", "#72dbe7"),
    ("叙事暖光", "#e7b66d"),
    ("主文字", "#edf4f7"),
]
px = MARGIN + 92
for label, color in palette:
    draw.ellipse((px, footer_y + 2, px + 13, footer_y + 15), fill=color, outline="#354853")
    draw.text((px + 22, footer_y - 1), label, font=small, fill="#8599a5")
    px += 176

output = ROOT / "overview.png"
canvas.convert("RGB").save(output, quality=95)
print(output)
