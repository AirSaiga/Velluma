# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
WIDTH, HEIGHT = 2480, 1460
MARGIN, GAP = 56, 32
CARD_W, IMAGE_H = 768, 480

canvas = Image.new("RGB", (WIDTH, HEIGHT), "#eef2f2").convert("RGBA")
draw = ImageDraw.Draw(canvas)
regular = r"C:\Windows\Fonts\msyh.ttc"
bold = r"C:\Windows\Fonts\msyhbd.ttc"
title = ImageFont.truetype(bold, 34)
subtitle = ImageFont.truetype(regular, 17)
row_title = ImageFont.truetype(bold, 19)
state_title = ImageFont.truetype(bold, 22)
body = ImageFont.truetype(regular, 16)

# Neutral board with a very restrained cool ambient light.
glow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
glow_draw = ImageDraw.Draw(glow)
glow_draw.ellipse((-300, -400, 1050, 360), fill=(70, 165, 177, 22))
glow_draw.ellipse((1650, -420, 2700, 260), fill=(202, 165, 105, 14))
glow = glow.filter(ImageFilter.GaussianBlur(120))
canvas = Image.alpha_composite(canvas, glow)
draw = ImageDraw.Draw(canvas)

draw.text((MARGIN, 40), "世界舆图 · 双主题与编年史重设计", font=title, fill="#20343c")
draw.text(
    (MARGIN, 100),
    "不是简单反色：浅色采用瓷白与珠光，深色采用石墨与冷光；编年史由事件节点和叙事轨迹构成。",
    font=subtitle,
    fill="#687f88",
)

states = [
    ("default", "01  默认舆图", "地图主舞台，时间坞只保留关键事件。"),
    ("timeline", "02  编年展开", "时间长河串联事件、人物与地点轨迹。"),
    ("ai", "03  AI 共创展开", "按需协作，提案确认前不写入世界。"),
]
rows = [
    ("light", "浅色主题 · 瓷白地形 / 珠光浮层", 150, "#287f8f"),
    ("dark", "深色主题 · 石墨地形 / 冷光浮层", 800, "#486c7d"),
]

for theme, row_label, label_y, accent in rows:
    card_y = label_y + 40
    draw.text((MARGIN, label_y), row_label, font=row_title, fill=accent)
    for index, (state, heading, caption) in enumerate(states):
        x = MARGIN + index * (CARD_W + GAP)
        shadow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        shadow_draw = ImageDraw.Draw(shadow)
        shadow_draw.rounded_rectangle((x, card_y + 9, x + CARD_W, card_y + IMAGE_H + 17), 20, fill=(31, 52, 60, 52))
        shadow = shadow.filter(ImageFilter.GaussianBlur(19))
        canvas = Image.alpha_composite(canvas, shadow)

        filename = ROOT / f"{theme}-{state}.png"
        image = Image.open(filename).convert("RGB").resize((CARD_W, IMAGE_H), Image.Resampling.LANCZOS)
        mask = Image.new("L", (CARD_W, IMAGE_H), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, CARD_W, IMAGE_H), 16, fill=255)
        canvas.paste(image, (x, card_y), mask)
        draw = ImageDraw.Draw(canvas)
        draw.rounded_rectangle((x, card_y, x + CARD_W, card_y + IMAGE_H), 16, outline="#c3d0d3", width=1)
        draw.text((x, card_y + IMAGE_H + 24), heading, font=state_title, fill="#2a4049")
        draw.text((x, card_y + IMAGE_H + 63), caption, font=body, fill="#71868e")

output = ROOT / "overview.png"
canvas.convert("RGB").save(output, quality=95)
print(output)
