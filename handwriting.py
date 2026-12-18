# -*- coding: utf-8 -*-
"""增强手写渲染引擎。

在 handright 的“逐字扰动”思路上重新实现并增强，让笔迹更像真人手写，同时更清晰：

- 逐字：字号抖动、字距抖动、位置抖动、旋转抖动、墨色浓淡变化
- 逐行：整行基线上下漂移、整行轻微倾斜（斜率随机，模拟换行后手的位置变化）
- 逐字倾斜（slant）：模拟自然右倾的书写习惯
- 笔画粗细（ink_weight）：加粗笔画，模拟中性笔/钢笔出墨
- 清晰度（clarity）：低倍率时自动超采样渲染再高质量缩小，并做轻度锐化
- 支持对齐方式（左 / 居中 / 右）、段落首行缩进、透明背景（用于文档文本框）
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import Iterable

from PIL import Image, ImageDraw, ImageFilter, ImageFont

DEFAULT_START_CHARS = "“（[<"
DEFAULT_END_CHARS = "，。"

_FONT_CACHE: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}


def _get_font(font_path: str, size: int) -> ImageFont.FreeTypeFont:
    size = max(int(size), 4)
    key = (str(font_path), size)
    font = _FONT_CACHE.get(key)
    if font is None:
        font = ImageFont.truetype(str(font_path), size=size)
        if len(_FONT_CACHE) > 256:
            _FONT_CACHE.clear()
        _FONT_CACHE[key] = font
    return font


def _gauss(rand: random.Random, mu: float, sigma: float) -> float:
    if not sigma:
        return mu
    return rand.gauss(mu, sigma)


def _char_advance(font: ImageFont.FreeTypeFont, ch: str) -> float:
    try:
        left, _, right, _ = font.getbbox(ch)
        return float(max(right - left, 0))
    except Exception:  # noqa: BLE001
        return float(font.size)


def measure_lines(
    text: str,
    *,
    width: int,
    font_path: str,
    font_size: int,
    word_spacing: int = 0,
    margins: tuple[int, int, int, int] = (10, 10, 10, 10),
    start_chars: str = DEFAULT_START_CHARS,
    end_chars: str = DEFAULT_END_CHARS,
) -> list[list[str]]:
    """按 handright 的换行规则把文本拆成行（用于排版测量与对齐）。"""
    font = _get_font(font_path, int(font_size))
    _, _, _, left_margin = margins  # placeholder to keep signature explicit
    top, right, bottom, left = margins
    avail = width - left - right
    fs = font.size
    lines: list[list[str]] = []
    for raw in str(text).replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if raw == "":
            lines.append([])
            continue
        current: list[str] = []
        x = 0.0
        for ch in raw:
            if ch == "\t":
                ch = "　"
            # 与 handright 一致的断行规则：行首禁排标点、行尾禁排标点
            if current:
                if x > avail - 2 * fs and ch in start_chars:
                    lines.append(current)
                    current = []
                    x = 0.0
                elif x > avail - fs and ch not in end_chars:
                    lines.append(current)
                    current = []
                    x = 0.0
                    if ch == " ":
                        continue
            if not current and ch == " ":
                # 行首普通空格忽略，避免空行偏移
                continue
            current.append(ch)
            x += _char_advance(font, ch) + word_spacing
        lines.append(current)
    return lines


def count_fitting_lines(height: int, font_size: int, line_spacing: int, margins: tuple[int, int, int, int]) -> int:
    """计算一页能容纳的行数（与 handright 的纵向规则一致）。"""
    top, _, bottom, _ = margins
    fs = int(font_size)
    ls = int(line_spacing)
    if height < top + ls + bottom:
        return 0
    y = top + ls - fs
    count = 0
    while y <= height - bottom - fs:
        count += 1
        y += ls
    return count


def _paste_rgba(canvas: Image.Image, tile: Image.Image, dx: int, dy: int) -> None:
    """把 RGBA 小图 tile 以 alpha 合成方式贴到 canvas 的 (dx, dy) 位置，自动裁剪越界部分。"""
    cw, ch = canvas.size
    tw, th = tile.size
    x0, y0 = max(dx, 0), max(dy, 0)
    x1, y1 = min(dx + tw, cw), min(dy + th, ch)
    if x0 >= x1 or y0 >= y1:
        return
    crop = tile.crop((x0 - dx, y0 - dy, x1 - dx, y1 - dy))
    canvas.alpha_composite(crop, dest=(x0, y0))


@dataclass
class RenderResult:
    images: list[Image.Image]
    seed: int
    lines: list[list[str]]
    used_font_size: int
    used_line_spacing: int


def render_handwriting(
    text: str,
    *,
    width: int,
    height: int,
    font_path: str,
    font_size: int,
    line_spacing: int,
    fill: tuple[int, int, int, int] = (0, 0, 0, 255),
    word_spacing: int = 0,
    rate: int = 1,
    seed: int | None = None,
    margins: tuple[int, int, int, int] = (10, 10, 10, 10),
    line_spacing_sigma: float = 1.0,
    font_size_sigma: float = 1.0,
    word_spacing_sigma: float = 1.0,
    perturb_x_sigma: float = 1.0,
    perturb_y_sigma: float = 1.0,
    perturb_theta_sigma: float = 0.05,
    slant: float = 0.10,
    baseline_sigma: float = 1.5,
    line_theta_sigma: float = 0.004,
    ink_variation: float = 0.08,
    ink_weight: float = 0.15,
    clarity: float = 1.0,
    align: str = "left",
    start_chars: str = DEFAULT_START_CHARS,
    end_chars: str = DEFAULT_END_CHARS,
    background_image: Image.Image | None = None,
) -> RenderResult:
    """渲染手写文本，返回每页 PIL 图像。

    - ``rate``：输出缩放倍率，输出尺寸为 ``(width*rate, height*rate)``
    - ``background_image``：可选的已绘制好的背景（尺寸需为 width*rate × height*rate）；
      为 None 时生成透明背景（用于把笔迹叠加到文档页面上）
    """
    if not str(text).strip():
        raise ValueError("请输入需要生成的文字内容")
    width = int(width)
    height = int(height)
    font_size = int(font_size)
    line_spacing = int(line_spacing)
    rate = float(rate)
    top, right, bottom, left = margins
    if line_spacing < font_size:
        raise ValueError("字体大小不能超过行距，请调小字体或调大行距")
    if height < top + line_spacing + bottom:
        raise ValueError("纸张高度不足：高度必须大于 顶部留白 + 行距 + 底部留白")
    if width < left + font_size + right:
        raise ValueError("纸张宽度不足：宽度必须大于 左留白 + 字体大小 + 右留白")
    if word_spacing <= -(font_size // 2):
        raise ValueError("字距过小：字距必须大于负的半个字体大小")

    lines = measure_lines(
        text,
        width=width,
        font_path=font_path,
        font_size=font_size,
        word_spacing=word_spacing,
        margins=margins,
        start_chars=start_chars,
        end_chars=end_chars,
    )
    capacity = count_fitting_lines(height, font_size, line_spacing, margins)
    if capacity <= 0:
        raise ValueError("纸张高度不足：高度必须大于 顶部留白 + 行距 + 底部留白")

    if seed is None:
        seed = random.SystemRandom().randrange(0, 2**31)
    seed = int(seed)
    rand = random.Random(seed)

    # 输出尺寸与内部超采样尺寸：低倍率时用 2 倍超采样再缩小，笔画边缘更干净清晰
    out_w, out_h = max(1, int(round(width * rate))), max(1, int(round(height * rate)))
    supersample = 2 if rate <= 2 else 1
    S = rate * supersample  # 逻辑像素 -> 内部像素
    layer_w, layer_h = max(1, int(round(width * S))), max(1, int(round(height * S)))
    base_font = _get_font(font_path, int(round(font_size * S)))

    layer = Image.new("RGBA", (layer_w, layer_h), (0, 0, 0, 0))
    base_fill = tuple(int(v) for v in fill)
    fill_rgb = base_fill[:3]
    fill_alpha = base_fill[3] if len(base_fill) > 3 else 255
    stroke_px = int(round(max(0.0, ink_weight) * S))

    # 逐页渲染
    pages: list[Image.Image] = []
    total_pages = max(1, math.ceil(len(lines) / capacity)) if lines else 1
    line_index = 0

    for _page_idx in range(total_pages):
        page_lines = lines[line_index: line_index + capacity]
        line_index += len(page_lines)
        layer = Image.new("RGBA", (layer_w, layer_h), (0, 0, 0, 0))
        y_line = (top + line_spacing - font_size) * S

        for row_index, line_chars in enumerate(page_lines):
            line_fs = font_size
            # 整行基线漂移 + 行倾角
            line_shift = _gauss(rand, 0.0, baseline_sigma)
            slope = _gauss(rand, 0.0, line_theta_sigma)

            # 计算该行在逻辑坐标下的起点（支持居中 / 右对齐）
            line_draw_w = 0.0
            if line_chars:
                for ch in line_chars:
                    line_draw_w += _char_advance(base_font, ch) / S + word_spacing
                line_draw_w -= word_spacing
            avail = width - left - right
            if align == "center":
                pen_x = left + max(0.0, (avail - line_draw_w) / 2.0)
            elif align == "right":
                pen_x = left + max(0.0, avail - line_draw_w)
            else:
                pen_x = float(left)
            line_start_x = pen_x

            for ch in line_chars:
                # 字号扰动
                actual_fs = int(round(max(4.0, _gauss(rand, line_fs, font_size_sigma))))
                font = _get_font(font_path, int(round(actual_fs * S)))
                adv_logical = _char_advance(base_font, ch) / S
                adv_actual = _char_advance(font, ch) / S

                # 位置扰动：逐字基线抖动 + 横向扰动 + 行基线漂移 + 行斜率
                char_dy = (
                    _gauss(rand, 0.0, line_spacing_sigma)
                    + _gauss(rand, 0.0, perturb_y_sigma)
                    + line_shift
                    + (pen_x - line_start_x) * math.tan(slope)
                )
                char_dx = _gauss(rand, 0.0, perturb_x_sigma)

                glyph_w = adv_actual * S
                glyph_h = actual_fs * S
                pad = 8
                tile_size = int(max(glyph_w, glyph_h) * 1.9) + pad * 2
                tile = Image.new("RGBA", (tile_size, tile_size), (0, 0, 0, 0))
                tdraw = ImageDraw.Draw(tile)

                # 墨色浓淡：轻微透明度起伏，模拟笔压变化
                alpha_scale = 1.0 - min(0.45, abs(_gauss(rand, 0.0, ink_variation))) if ink_variation else 1.0
                char_alpha = max(0, min(255, int(round(fill_alpha * max(0.45, alpha_scale)))))
                color = (fill_rgb[0], fill_rgb[1], fill_rgb[2], char_alpha)

                base_x = tile_size / 2.0 - glyph_w / 2.0
                base_y = tile_size / 2.0 + glyph_h * 0.36
                tdraw.text(
                    (base_x, base_y),
                    ch,
                    font=font,
                    fill=color,
                    anchor="ls",
                    stroke_width=stroke_px,
                    stroke_fill=color if stroke_px > 0 else None,
                )

                # 逐字倾斜（切变）——顶部向右倾斜
                if abs(slant) > 1e-4:
                    t = math.tan(slant)
                    cy = tile_size / 2.0
                    tile = tile.transform(
                        tile.size,
                        Image.Transform.AFFINE,
                        (1.0, t, -t * cy, 0.0, 1.0, 0.0),
                        resample=Image.Resampling.BICUBIC,
                    )

                # 逐字旋转
                theta = _gauss(rand, 0.0, perturb_theta_sigma)
                if abs(theta) > 1e-5:
                    tile = tile.rotate(
                        math.degrees(theta),
                        resample=Image.Resampling.BICUBIC,
                        center=(tile_size / 2.0, tile_size / 2.0),
                    )

                # 字符中心在页面上的位置（内部像素）
                cx = (pen_x + adv_logical / 2.0 + char_dx) * S
                cy = y_line + (font_size / 2.0) * S + char_dy * S
                dx = int(round(cx - tile_size / 2.0))
                dy = int(round(cy - tile_size / 2.0))
                _paste_rgba(layer, tile, dx, dy)

                # 推进笔位（字距 + 字距扰动）
                pen_x += adv_logical + word_spacing + _gauss(rand, 0.0, word_spacing_sigma)

            y_line += line_spacing * S

        # 缩小到输出尺寸
        if layer.size != (out_w, out_h):
            layer = layer.resize((out_w, out_h), Image.Resampling.LANCZOS)

        # 清晰度增强（仅作用于笔迹层：轻度锐化 alpha/颜色边缘，不改变背景）
        if clarity and clarity > 0:
            radius = max(0.8, 0.55 * rate)
            percent = int(round(55 * float(clarity)))
            if percent > 0:
                layer = layer.filter(ImageFilter.UnsharpMask(radius=radius, percent=percent, threshold=2))

        # 背景
        if background_image is not None and background_image.size == (out_w, out_h):
            canvas = background_image.copy().convert("RGBA")
        else:
            canvas = Image.new("RGBA", (out_w, out_h), (0, 0, 0, 0))
        canvas.alpha_composite(layer)
        pages.append(canvas)

    return RenderResult(
        images=pages,
        seed=seed,
        lines=lines,
        used_font_size=font_size,
        used_line_spacing=line_spacing,
    )