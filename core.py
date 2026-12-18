# -*- coding: utf-8 -*-
"""手写渲染核心：模板构建、文本预处理、渲染、导出（PNG / PDF / 长图）。"""
from __future__ import annotations

import random
import time
from pathlib import Path

from PIL import Image, ImageDraw
from handright import LayoutError

from handwriting import render_handwriting
from tools import BasicTools

DEFAULT_PARAMS = {
    "rate": 4,  # 图片缩放比例
    "default_paper_x": 667,  # 默认纸张宽度 px
    "default_paper_y": 945,  # 默认纸张高度 px
    "default_font": "",  # 默认字体文件路径（初始化时取字体库第一个）
    "default_output_dir": "outputs",  # 默认图片输出根目录
    "default_font_size": 30,  # 默认字体大小
    "default_line_spacing": 70,  # 默认行间距 px
    "default_top_margin": 10,  # 默认顶部留白 px
    "default_bottom_margin": 10,  # 默认底部留白 px
    "default_left_margin": 10,  # 默认左边留白 px
    "default_right_margin": 10,  # 默认右边留白 px
    "default_word_spacing": 1,  # 默认字间距 px
    "default_line_spacing_sigma": 1,  # 默认行间距随机扰动 px
    "default_font_size_sigma": 1,  # 默认字体大小随机扰动 px
    "default_word_spacing_sigma": 1,  # 默认字间距随机扰动 px
    "default_perturb_x_sigma": 1,  # 默认笔画横向偏移随机扰动 px
    "default_perturb_y_sigma": 1,  # 默认笔画纵向偏移随机扰动 px
    "default_perturb_theta_sigma": 0.05,  # 默认笔画旋转偏移随机扰动 rad
    # ---- v2.2 真人笔迹增强 ----
    "default_slant": 0.10,  # 逐字右倾程度（弧度，0 为直立，0.10 约 5.7°）
    "default_baseline_sigma": 1.5,  # 整行基线上下漂移（px）
    "default_line_theta_sigma": 0.004,  # 整行倾斜斜率扰动（弧度）
    "default_ink_variation": 0.08,  # 墨色浓淡变化（0~0.45）
    "default_ink_weight": 0.15,  # 笔画加粗（逻辑 px，0 为原始粗细）
    "default_clarity": 1.0,  # 清晰度增强强度（0~2，0 为关闭锐化）
    "default_start_chars": "“（[<《「『【",  # 特定字符提前换行，防止出现在行尾
    "default_end_chars": "，。、；：？！）】》」』”’…—",  # 防止特定字符因排版算法的自动换行而出现在行首
    "default_background": (0, 0, 0, 0),  # 默认背景颜色 (透明)
    "default_fill": (0, 0, 0, 255),  # 默认字体填充颜色 (黑色)
    "default_seed": None,  # 随机种子：None 表示每次随机；整数表示可复现
    "default_paragraph_indent": 0,  # 段落首行缩进（全角字符数）
    "default_background_style": "空白",  # 背景样式：空白 / 横线
}

# 配置文件字段名 -> 渲染参数名
CONFIG_TO_PARAM = {
    "width": "default_paper_x",
    "height": "default_paper_y",
    "ttf_selector": "default_font",
    "font_size": "default_font_size",
    "line_spacing": "default_line_spacing",
    "char_distance": "default_word_spacing",
    "margin_top": "default_top_margin",
    "margin_bottom": "default_bottom_margin",
    "margin_left": "default_left_margin",
    "margin_right": "default_right_margin",
    "char_color": "default_fill",
    "background_color": "default_background",
    "resolution": "rate",
    "line_spacing_sigma": "default_line_spacing_sigma",
    "font_size_sigma": "default_font_size_sigma",
    "word_spacing_sigma": "default_word_spacing_sigma",
    "perturb_x_sigma": "default_perturb_x_sigma",
    "perturb_y_sigma": "default_perturb_y_sigma",
    "perturb_theta_sigma": "default_perturb_theta_sigma",
    "seed": "default_seed",
    "paragraph_indent": "default_paragraph_indent",
    "background_style": "default_background_style",
    # v2.2 真人笔迹增强
    "slant": "default_slant",
    "baseline_sigma": "default_baseline_sigma",
    "line_theta_sigma": "default_line_theta_sigma",
    "ink_variation": "default_ink_variation",
    "ink_weight": "default_ink_weight",
    "clarity": "default_clarity",
}

_LAYOUT_ERROR_HINTS = {
    "font.size > line_spacing": "字体大小不能超过行距，请调小字体或调大行距",
    "height < top_margin + line_spacing + bottom_margin": "纸张高度不足：高度必须大于 顶部留白 + 行距 + 底部留白",
    "width < left_margin + font.size + right_margin": "纸张宽度不足：宽度必须大于 左留白 + 字体大小 + 右留白",
    "word_spacing <= -font.size // 2": "字距过小：字距必须大于负的半个字体大小",
}


def _friendly_layout_error(exc: Exception) -> str:
    text = str(exc)
    for key, hint in _LAYOUT_ERROR_HINTS.items():
        if key in text:
            return hint
    return f"排版失败：{text}"


def _flatten(image: Image.Image, background=(255, 255, 255, 255)) -> Image.Image:
    """把带透明通道的图片合成到纯色背景上并转为 RGB。"""
    if image.mode == "RGBA":
        canvas = Image.new("RGBA", image.size, background)
        canvas.alpha_composite(image)
        return canvas.convert("RGB")
    return image.convert("RGB")


def validate_params(p) -> list[str]:
    """检查参数字典合法性，返回中文错误列表（为空表示通过）。"""
    errors: list[str] = []
    try:
        rate = int(p["rate"])
        width = int(p["default_paper_x"])
        height = int(p["default_paper_y"])
        font_size = int(p["default_font_size"])
        line_spacing = int(p["default_line_spacing"])
        word_spacing = int(p["default_word_spacing"])
        top = int(p["default_top_margin"])
        bottom = int(p["default_bottom_margin"])
        left = int(p["default_left_margin"])
        right = int(p["default_right_margin"])
    except (TypeError, ValueError):
        return ["存在无法解析的数字参数，请检查输入"]

    if rate < 1 or rate > 64:
        errors.append("渲染精度必须在 x1 ~ x64 之间")
    if width < 1 or height < 1:
        errors.append("纸张宽度和高度必须大于 0")
        return errors
    if rate >= 1 and (width * rate > 12000 or height * rate > 12000):
        errors.append(
            f"渲染精度过高：输出尺寸将达到 {width * rate}×{height * rate} 像素（上限 12000），请降低倍率或缩小纸张"
        )
    if font_size < 1:
        errors.append("字体大小必须大于 0")
    if line_spacing < font_size:
        errors.append("字体大小不能超过行距，请调小字体或调大行距")
    if height <= top + line_spacing + bottom:
        errors.append("纸张高度不足：高度必须大于 顶部留白 + 行距 + 底部留白")
    if width <= left + font_size + right:
        errors.append("纸张宽度不足：宽度必须大于 左留白 + 字体大小 + 右留白")
    if top < 0 or bottom < 0 or left < 0 or right < 0:
        errors.append("留白不能为负数")
    if word_spacing <= -(font_size // 2):
        errors.append("字距过小：字距必须大于负的半个字体大小")
    for key in (
        "default_line_spacing_sigma",
        "default_font_size_sigma",
        "default_word_spacing_sigma",
        "default_perturb_x_sigma",
        "default_perturb_y_sigma",
        "default_perturb_theta_sigma",
        "default_baseline_sigma",
        "default_line_theta_sigma",
    ):
        try:
            if float(p[key]) < 0:
                errors.append("扰动参数不能为负数")
                break
        except (TypeError, ValueError):
            errors.append("扰动参数必须是数字")
            break
    try:
        slant = float(p["default_slant"])
        if not -0.5 <= slant <= 0.5:
            errors.append("倾斜度超出范围（-0.5 ~ 0.5 弧度）")
    except (TypeError, ValueError, KeyError):
        errors.append("倾斜度必须是数字")
    try:
        ink_variation = float(p["default_ink_variation"])
        if not 0 <= ink_variation <= 0.45:
            errors.append("墨色变化超出范围（0 ~ 0.45）")
    except (TypeError, ValueError, KeyError):
        errors.append("墨色变化必须是数字")
    try:
        ink_weight = float(p["default_ink_weight"])
        if not 0 <= ink_weight <= 3:
            errors.append("笔画粗细超出范围（0 ~ 3 px）")
    except (TypeError, ValueError, KeyError):
        errors.append("笔画粗细必须是数字")
    try:
        clarity = float(p["default_clarity"])
        if not 0 <= clarity <= 2:
            errors.append("清晰度增强超出范围（0 ~ 2）")
    except (TypeError, ValueError, KeyError):
        errors.append("清晰度增强必须是数字")
    try:
        if float(p["default_font_size_sigma"]) * 4 >= font_size:
            errors.append("字体大小扰动过大（应小于字体大小的 1/4），请调小扰动或调大字体")
    except (TypeError, ValueError):
        pass
    font_path = str(p.get("default_font") or "")
    if not font_path or not Path(font_path).is_file():
        errors.append(f"找不到字体文件：{font_path or '（未选择字体）'}")
    try:
        if int(p["default_paragraph_indent"]) < 0:
            errors.append("段落缩进不能为负数")
    except (TypeError, ValueError):
        errors.append("段落缩进必须是整数")
    return errors


class handwrite_generator(object):
    def __init__(self):
        self.template_params = dict(DEFAULT_PARAMS)
        fonts = BasicTools.get_ttf_file_path()
        if fonts[1]:
            self.template_params["default_font"] = fonts[1][0]
        self.template = None  # 模板
        self.last_seed = None  # 最近一次渲染实际使用的随机种子

    # ------------------------------------------------------------------ 参数
    def modify_template_params(self, **kwargs):
        unknown = [k for k in kwargs if k not in self.template_params]
        if unknown:
            raise KeyError(f"未知参数: {', '.join(unknown)}")
        for key, value in kwargs.items():
            self.template_params[key] = value
        self.generate_template()

    def validate_params(self) -> list[str]:
        return validate_params(self.template_params)

    # ------------------------------------------------------------------ 模板
    def _build_background(self, rate: int) -> Image.Image:
        p = self.template_params
        width = int(p["default_paper_x"]) * rate
        height = int(p["default_paper_y"]) * rate
        background = Image.new(mode="RGBA", size=(width, height), color=tuple(p["default_background"]))
        if p.get("default_background_style") == "横线":
            draw = ImageDraw.Draw(background)
            alpha = tuple(p["default_background"])[3]
            line_color = (140, 160, 190, 200) if alpha == 0 else (150, 170, 200, 255)
            line_width = max(1, round(rate * 0.8))
            top = int(p["default_top_margin"])
            bottom = int(p["default_bottom_margin"])
            left = int(p["default_left_margin"])
            right = int(p["default_right_margin"])
            line_spacing = int(p["default_line_spacing"])
            y = top + line_spacing
            while y <= int(p["default_paper_y"]) - bottom:
                draw.line(
                    [(left * rate, y * rate), ((int(p["default_paper_x"]) - right) * rate, y * rate)],
                    fill=line_color,
                    width=line_width,
                )
                y += line_spacing
        return background

    def generate_template(self):
        errors = self.validate_params()
        if errors:
            raise ValueError("；".join(errors))
        # 增强引擎不再需要 handright 的 Template 对象；保留属性以兼容旧代码
        self.template = self.template_params
        return self.template

    # ------------------------------------------------------------------ 文本
    @staticmethod
    def preprocess_text(text: str, paragraph_indent: int = 0) -> str:
        """规范化换行/行尾空白，并按需为段落添加全角首行缩进。"""
        text = str(text).replace("\r\n", "\n").replace("\r", "\n")
        lines = [line.rstrip() for line in text.split("\n")]
        while lines and not lines[-1].strip():
            lines.pop()
        indent = "　" * int(paragraph_indent)
        if indent:
            lines = [
                (indent + line) if (line.strip() and not line[0].isspace()) else line
                for line in lines
            ]
        return "\n".join(lines)

    # ------------------------------------------------------------------ 渲染
    def render(self, text: str, seed=None, progress=None) -> list[Image.Image]:
        """将文本渲染为 PIL 图像列表（每页一张）。"""
        if self.template is None:
            self.generate_template()
        processed = self.preprocess_text(text, self.template_params["default_paragraph_indent"])
        if not processed.strip():
            raise ValueError("请输入需要生成的文字内容")
        if seed is None:
            seed = self.template_params.get("default_seed")
        if isinstance(seed, str):
            seed = seed.strip()
            if seed == "":
                seed = None
            else:
                try:
                    seed = int(seed)
                except ValueError:
                    raise ValueError("随机种子必须是整数（留空表示每次随机）") from None
        if seed is None:
            # 显式生成一个整数种子并记录下来，方便复现某一次的结果
            seed = random.SystemRandom().randrange(0, 2**31)
        seed = int(seed)
        self.last_seed = seed
        p = self.template_params
        rate = int(p["rate"])
        try:
            result = render_handwriting(
                processed,
                width=int(p["default_paper_x"]),
                height=int(p["default_paper_y"]),
                font_path=str(p["default_font"]),
                font_size=int(p["default_font_size"]),
                line_spacing=int(p["default_line_spacing"]),
                fill=tuple(p["default_fill"]),
                word_spacing=int(p["default_word_spacing"]),
                rate=rate,
                seed=seed,
                margins=(
                    int(p["default_top_margin"]),
                    int(p["default_right_margin"]),
                    int(p["default_bottom_margin"]),
                    int(p["default_left_margin"]),
                ),
                line_spacing_sigma=float(p["default_line_spacing_sigma"]),
                font_size_sigma=float(p["default_font_size_sigma"]),
                word_spacing_sigma=float(p["default_word_spacing_sigma"]),
                perturb_x_sigma=float(p["default_perturb_x_sigma"]),
                perturb_y_sigma=float(p["default_perturb_y_sigma"]),
                perturb_theta_sigma=float(p["default_perturb_theta_sigma"]),
                slant=float(p.get("default_slant", 0.10)),
                baseline_sigma=float(p.get("default_baseline_sigma", 1.5)),
                line_theta_sigma=float(p.get("default_line_theta_sigma", 0.004)),
                ink_variation=float(p.get("default_ink_variation", 0.08)),
                ink_weight=float(p.get("default_ink_weight", 0.15)),
                clarity=float(p.get("default_clarity", 1.0)),
                start_chars=str(p["default_start_chars"]),
                end_chars=str(p["default_end_chars"]),
                background_image=self._build_background(rate),
            )
        except LayoutError as exc:
            raise ValueError(_friendly_layout_error(exc)) from exc
        images = result.images
        for page_index in range(len(images)):
            if progress is not None:
                progress(page_index + 1)
        if not images:
            raise ValueError("未生成任何页面，请检查文字内容与参数")
        return images

    # ------------------------------------------------------------------ 导出
    @staticmethod
    def _unique_output_dir(root: Path) -> Path:
        root.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        out_dir = root / stamp
        index = 1
        while out_dir.exists():
            out_dir = root / f"{stamp}-{index}"
            index += 1
        out_dir.mkdir(parents=True, exist_ok=True)
        return out_dir

    @staticmethod
    def save_pdf(images: list[Image.Image], path: Path, dpi: float = 96.0) -> None:
        rgb_pages = [_flatten(image) for image in images]
        rgb_pages[0].save(
            str(path), "PDF", save_all=True, append_images=rgb_pages[1:], resolution=float(dpi)
        )

    @staticmethod
    def save_long_image(images: list[Image.Image], path: Path) -> None:
        pages = [image.convert("RGBA") for image in images]
        width = max(page.width for page in pages)
        total_height = sum(page.height for page in pages)
        canvas = Image.new("RGBA", (width, total_height), (0, 0, 0, 0))
        y = 0
        for page in pages:
            canvas.paste(page, (0, y))
            y += page.height
        canvas.save(str(path), "PNG")

    def export(
        self,
        text: str,
        formats=("png",),
        output_root=None,
        seed=None,
        prefix: str = "handwrite",
        progress=None,
    ) -> dict:
        """渲染并导出到 output_root/<时间戳>/ 目录。

        返回 {"dir": Path, "seed": int, "pages": int, "png": [...], "pdf": Path|None, "long_image": Path|None}
        """
        images = self.render(text, seed=seed, progress=progress)
        root = Path(output_root or self.template_params["default_output_dir"])
        out_dir = self._unique_output_dir(root)
        formats = {str(f).lower() for f in formats}
        result = {"dir": out_dir, "seed": self.last_seed, "pages": len(images), "png": [], "pdf": None, "long_image": None}
        if "png" in formats:
            for index, image in enumerate(images):
                save_path = out_dir / f"{prefix}_{index + 1:02d}.png"
                image.save(save_path)
                result["png"].append(save_path)
        if "pdf" in formats:
            pdf_path = out_dir / f"{prefix}.pdf"
            self.save_pdf(images, pdf_path, dpi=96.0 * int(self.template_params["rate"]))
            result["pdf"] = pdf_path
        if "long" in formats or "long_image" in formats:
            long_path = out_dir / f"{prefix}_long.png"
            self.save_long_image(images, long_path)
            result["long_image"] = long_path
        return result

    def generate_image(self, text: str):
        """兼容旧接口：渲染并保存 PNG，返回 {页码: 路径}。"""
        result = self.export(text, formats=("png",), output_root=self.template_params["default_output_dir"])
        return {index: path for index, path in enumerate(result["png"])}