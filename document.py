# -*- coding: utf-8 -*-
"""文档填充引擎：导入 PDF / Word(docx)，在页面上管理多个文字框，把增强手写笔迹合成回文档并导出。

坐标体系：所有文字框的 x / y / w / h 都使用「页面逻辑像素」（96 DPI），与 A4 纵向 794×1123 同一体系，
因此文字框位置与文档缩放倍率无关；预览与导出时按 scale 放大即可。
"""
from __future__ import annotations

import json
import time
import zlib
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable

from PIL import Image

from core import DEFAULT_PARAMS
from docx_render import extract_docx_text, parse_docx, render_docx_document, render_docx_pages
from handwriting import count_fitting_lines, measure_lines, render_handwriting
from tools import BasicTools

PREVIEW_SCALE = 2.5  # 预览底图倍率（放大查看文档时保持清晰）
SUPPORTED_KINDS = ("pdf", "docx")


class DocumentError(Exception):
    """文档导入 / 渲染相关的友好错误。"""


@dataclass
class TextBox:
    """文档页面上的一个手写文字框（坐标单位为页面逻辑像素 96 DPI）。"""

    id: str
    name: str
    page: int
    x: float
    y: float
    w: float
    h: float
    text: str = ""
    font: str = ""  # 字体显示名（ttf_library 中的文件名去后缀），空则用默认字体
    font_size: int = 22
    line_spacing: int = 34
    word_spacing: int = 0
    paragraph_indent: int = 2
    align: str = "left"  # left / center / right
    text_color: str = "蓝黑"
    seed: int | None = None
    padding: int = 4
    auto_fit: bool = True

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "TextBox":
        allowed = {f for f in cls.__dataclass_fields__}
        clean = {k: v for k, v in data.items() if k in allowed}
        clean["page"] = int(clean.get("page", 0))
        clean["x"] = float(clean.get("x", 0))
        clean["y"] = float(clean.get("y", 0))
        clean["w"] = float(clean.get("w", 100))
        clean["h"] = float(clean.get("h", 60))
        clean["text"] = str(clean.get("text", ""))
        clean["id"] = str(clean.get("id", "box1"))
        clean["name"] = str(clean.get("name", "文本框"))
        return cls(**clean)


@dataclass
class BoxRenderInfo:
    image: Image.Image
    font_size: int
    line_spacing: int
    fits: bool
    pages_needed: int


def resolve_font_path(font_name: str, style_params: dict | None = None) -> str:
    """把字体显示名解析成字体文件路径；找不到时回退到全局默认字体。"""
    names, paths = BasicTools.get_ttf_file_path()
    wanted = (font_name or "").strip()
    if wanted and paths:
        for i, name in enumerate(names):
            if name == wanted:
                return paths[i]
        for i, name in enumerate(names):
            if wanted.lower() in name.lower() or name.lower() in wanted.lower():
                return paths[i]
    params = style_params or DEFAULT_PARAMS
    default_font = str(params.get("default_font") or "")
    if default_font and Path(default_font).is_file():
        return default_font
    if paths:
        return paths[0]
    raise DocumentError("字体库为空：请在 ttf_library 目录中放入 .ttf 或 .otf 字体")


def _box_color(box: TextBox, style_params: dict | None = None) -> tuple[int, int, int, int]:
    basic = BasicTools()
    if box.text_color in basic.font_color_dict:
        return tuple(basic.font_color_dict[box.text_color])
    params = style_params or {}
    fill = params.get("default_fill", (28, 38, 72, 255))
    return tuple(fill)


def fit_box_font(
    box: TextBox,
    style_params: dict | None = None,
) -> tuple[int, int, bool]:
    """计算让文本完整放进文字框的字号与行距，返回 (font_size, line_spacing, fits)。"""
    font_path = resolve_font_path(box.font, style_params)
    fs = max(6, int(box.font_size))
    ls = max(fs, int(box.line_spacing))
    pad = max(0, int(box.padding))
    margins = (pad, pad, pad, pad)
    width = max(1, int(round(box.w)))
    height = max(1, int(round(box.h)))
    start_chars = str((style_params or DEFAULT_PARAMS).get("default_start_chars", DEFAULT_PARAMS["default_start_chars"]))
    end_chars = str((style_params or DEFAULT_PARAMS).get("default_end_chars", DEFAULT_PARAMS["default_end_chars"]))
    if not box.auto_fit:
        lines = measure_lines(
            box.text or "占",
            width=width,
            font_path=font_path,
            font_size=fs,
            word_spacing=int(box.word_spacing),
            margins=margins,
            start_chars=start_chars,
            end_chars=end_chars,
        )
        capacity = count_fitting_lines(height, fs, ls, margins)
        return fs, ls, len(lines) <= max(1, capacity)
    # 自动缩放：逐级尝试更小字号，保持行距比例
    user_fs = fs
    for _ in range(80):
        if fs < 6:
            break
        lines = measure_lines(
            box.text or "占",
            width=width,
            font_path=font_path,
            font_size=fs,
            word_spacing=int(box.word_spacing),
            margins=margins,
            start_chars=start_chars,
            end_chars=end_chars,
        )
        capacity = count_fitting_lines(height, fs, ls, margins)
        if capacity > 0 and len(lines) <= capacity:
            return fs, ls, True
        ratio = ls / max(user_fs, 1)
        fs -= 1
        if fs < 6:
            break
        ls = max(fs, int(round(fs * ratio)))
    fs = max(6, fs)
    ls = max(fs, int(box.line_spacing))
    return fs, ls, False


def render_box(box: TextBox, style_params: dict | None = None, scale: float = PREVIEW_SCALE) -> BoxRenderInfo:
    """把单个文字框的文本渲染成透明背景 RGBA 图像（尺寸为框大小 * scale）。"""
    if not (box.text or "").strip():
        empty = Image.new("RGBA", (max(1, int(round(box.w * scale))), max(1, int(round(box.h * scale)))), (0, 0, 0, 0))
        return BoxRenderInfo(image=empty, font_size=int(box.font_size), line_spacing=int(box.line_spacing), fits=True, pages_needed=0)
    params = style_params or DEFAULT_PARAMS
    font_path = resolve_font_path(box.font, params)
    fs, ls, fits = fit_box_font(box, params)
    pad = max(0, int(box.padding))
    width = max(1, int(round(box.w)))
    height = max(1, int(round(box.h)))
    # 防止极端小框导致渲染引擎的参数校验失败：必要时去掉内边距并收缩字号/行距
    if width < pad * 2 + 8 or height < pad * 2 + 8:
        pad = 0
    margins = (pad, pad, pad, pad)
    available_w = max(1, width - pad * 2)
    available_h = max(1, height - pad * 2)
    max_fs = max(1, min(available_w - 1, available_h - 1))
    if fs > max_fs:
        fs = max_fs
        fits = False
    max_ls = max(1, available_h - 1)
    ls = max(fs, min(max(ls, fs), max_ls))
    if fs < 6 or ls < fs:
        fits = False
    seed = box.seed if box.seed is not None else (zlib.crc32(box.id.encode("utf-8")) % (2**31))
    result = render_handwriting(
        box.text,
        width=width,
        height=height,
        font_path=font_path,
        font_size=fs,
        line_spacing=max(ls, fs),
        fill=_box_color(box, params),
        word_spacing=int(box.word_spacing),
        rate=scale,
        seed=int(seed),
        margins=margins,
        line_spacing_sigma=float(params.get("default_line_spacing_sigma", 1.0)),
        font_size_sigma=float(params.get("default_font_size_sigma", 1.0)),
        word_spacing_sigma=float(params.get("default_word_spacing_sigma", 1.0)),
        perturb_x_sigma=float(params.get("default_perturb_x_sigma", 1.0)),
        perturb_y_sigma=float(params.get("default_perturb_y_sigma", 1.0)),
        perturb_theta_sigma=float(params.get("default_perturb_theta_sigma", 0.05)),
        slant=float(params.get("default_slant", 0.10)),
        baseline_sigma=float(params.get("default_baseline_sigma", 1.5)),
        line_theta_sigma=float(params.get("default_line_theta_sigma", 0.004)),
        ink_variation=float(params.get("default_ink_variation", 0.08)),
        ink_weight=float(params.get("default_ink_weight", 0.15)),
        clarity=float(params.get("default_clarity", 1.0)),
        align=box.align if box.align in ("left", "center", "right") else "left",
        start_chars=str(params.get("default_start_chars", DEFAULT_PARAMS["default_start_chars"])),
        end_chars=str(params.get("default_end_chars", DEFAULT_PARAMS["default_end_chars"])),
        background_image=None,
    )
    pages_needed = len(result.images)
    image = result.images[0]
    if pages_needed > 1:
        fits = False
    return BoxRenderInfo(image=image, font_size=fs, line_spacing=result.used_line_spacing, fits=fits, pages_needed=pages_needed)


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


class DocumentProject:
    """导入后的文档项目：页面渲染缓存 + 文字框列表 + 合成导出。"""

    def __init__(self, path: str, kind: str):
        self.path = str(Path(path).resolve())
        self.kind = kind  # "pdf" / "docx"
        self.pages: list[tuple[float, float]] = []  # 每页逻辑尺寸 (w, h)
        self.boxes: list[TextBox] = []
        self.document_text: str = ""
        self._preview_pages: list[Image.Image] | None = None
        self._cache: dict[tuple[int, float], Image.Image] = {}
        self._docx_doc = None
        self._pdf_doc = None
        self._box_counter = 0

    # ------------------------------------------------------------------ 导入
    @classmethod
    def load(cls, path: str, progress=None) -> "DocumentProject":
        file_path = Path(path)
        if not file_path.is_file():
            raise DocumentError(f"文件不存在：{path}")
        suffix = file_path.suffix.lower()
        if suffix == ".pdf":
            project = cls(str(file_path), "pdf")
            if progress:
                try:
                    progress("正在解析 PDF 文档…")
                except Exception:  # noqa: BLE001
                    pass
            project._load_pdf()
            return project
        if suffix == ".docx":
            project = cls(str(file_path), "docx")
            project._load_docx(progress=progress)
            return project
        if suffix == ".doc":
            raise DocumentError("暂不支持旧版 .doc 格式，请先在 Word / WPS 中另存为 .docx 后再导入")
        raise DocumentError(f"不支持的文件类型：{suffix or '未知'}（仅支持 .pdf 和 .docx）")

    def _load_pdf(self):
        try:
            import fitz  # PyMuPDF
        except Exception as exc:  # noqa: BLE001
            raise DocumentError(f"缺少 PDF 解析库 PyMuPDF：{exc}") from exc
        try:
            doc = fitz.open(self.path)
        except Exception as exc:  # noqa: BLE001
            raise DocumentError(f"无法打开 PDF：{exc}") from exc
        if doc.page_count == 0:
            doc.close()
            raise DocumentError("PDF 中没有任何页面")
        self._pdf_doc = doc
        texts: list[str] = []
        for page in doc:
            rect = page.rect
            self.pages.append((rect.width * 96.0 / 72.0, rect.height * 96.0 / 72.0))
            try:
                texts.append(page.get_text("text") or "")
            except Exception:  # noqa: BLE001
                pass
        self.document_text = "\n".join(texts).strip()

    def _load_docx(self, progress=None):
        if not Path(self.path).is_file():
            raise DocumentError(f"文件不存在：{self.path}")
        if progress:
            try:
                progress("正在解析 Word 文档…")
            except Exception:  # noqa: BLE001
                pass
        try:
            self._docx_doc = parse_docx(self.path)
        except Exception as exc:  # noqa: BLE001
            raise DocumentError(f"无法解析 Word 文档：{exc}") from exc
        try:
            def _report(n: int):
                if progress:
                    progress(f"正在排版 Word 文档：已生成 {n} 页…")

            preview_pages = render_docx_document(self._docx_doc, scale=PREVIEW_SCALE, progress=_report)
        except Exception as exc:  # noqa: BLE001
            raise DocumentError(f"渲染 Word 文档失败：{exc}") from exc
        self._preview_pages = preview_pages
        logical_w = self._docx_doc.page.width
        logical_h = self._docx_doc.page.height
        self.pages = [(logical_w, logical_h) for _ in preview_pages]
        self.document_text = extract_docx_text(self.path)

    # ------------------------------------------------------------------ 页面渲染
    def page_count(self) -> int:
        return len(self.pages)

    def page_size(self, index: int) -> tuple[float, float]:
        if index < 0 or index >= len(self.pages):
            return (794.0, 1123.0)
        return self.pages[index]

    def render_base_page(self, index: int, scale: float = PREVIEW_SCALE) -> Image.Image:
        """渲染第 index 页的原始底图（不含文字框），返回 RGB 图像。"""
        key = (index, round(float(scale), 4))
        if key in self._cache:
            return self._cache[key].copy()
        if index < 0 or index >= self.page_count():
            raise DocumentError(f"页码超出范围：{index}")
        if self.kind == "pdf":
            if self._pdf_doc is None:
                import fitz

                self._pdf_doc = fitz.open(self.path)
            page = self._pdf_doc[index]
            zoom = (96.0 / 72.0) * float(scale)
            matrix = None
            try:
                import fitz as _fitz

                matrix = _fitz.Matrix(zoom, zoom)
            except Exception:  # noqa: BLE001
                matrix = None
            pix = page.get_pixmap(matrix=matrix, alpha=False)
            image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        else:
            if self._docx_doc is None:
                self._docx_doc = parse_docx(self.path)
            if self._preview_pages is not None and abs(float(scale) - PREVIEW_SCALE) < 1e-6 and index < len(self._preview_pages):
                image = self._preview_pages[index].copy()
            else:
                pages = render_docx_document(self._docx_doc, scale=float(scale))
                if index >= len(pages):
                    raise DocumentError(f"页码超出范围：{index}")
                image = pages[index]
        self._cache[key] = image.copy()
        return image

    def render_page(self, index: int, scale: float = PREVIEW_SCALE, with_boxes: bool = True,
                    style_params: dict | None = None) -> Image.Image:
        """渲染页面（可选把该页所有文字框的手写笔迹合成上去），返回 RGB 图像。"""
        base = self.render_base_page(index, scale)
        if not with_boxes:
            return base.convert("RGB")
        canvas = base.convert("RGBA")
        changed = False
        for box in self.boxes:
            if box.page != index or not box.text.strip():
                continue
            try:
                info = render_box(box, style_params, scale)
            except Exception:  # noqa: BLE001
                # 单个文字框渲染失败不应影响整页预览
                continue
            canvas.alpha_composite(info.image, dest=(int(round(box.x * scale)), int(round(box.y * scale))))
            changed = True
        _ = changed
        return canvas.convert("RGB")

    # ------------------------------------------------------------------ 文字框管理
    def next_box_name(self) -> str:
        self._box_counter += 1
        return f"文本框 {self._box_counter}"

    def add_box(self, page: int, x: float, y: float, w: float, h: float, **kwargs) -> TextBox:
        page = max(0, min(int(page), max(0, self.page_count() - 1)))
        pw, ph = self.page_size(page)
        # 规范化：保证在页面范围内
        x = max(0.0, min(float(x), pw - 8.0))
        y = max(0.0, min(float(y), ph - 8.0))
        w = max(8.0, min(float(w), pw - x))
        h = max(8.0, min(float(h), ph - y))
        self._box_counter += 1
        box_id = kwargs.pop("id", f"box{self._box_counter}")
        name = kwargs.pop("name", f"文本框 {self._box_counter}")
        seed = kwargs.pop("seed", None)
        if seed is None:
            seed = int(time.time_ns() % (2**31))
        existing_ids = {b.id for b in self.boxes}
        base_id = box_id
        suffix = 1
        while box_id in existing_ids:
            suffix += 1
            box_id = f"{base_id}_{suffix}"
        box = TextBox(id=box_id, name=name, page=page, x=x, y=y, w=w, h=h, seed=seed, **kwargs)
        self.boxes.append(box)
        return box

    def find_box(self, key: str) -> TextBox | None:
        key = str(key or "").strip()
        if not key:
            return None
        for box in self.boxes:
            if box.id == key or box.name == key:
                return box
        # 支持 "box1"/"文本框1"/数字编号
        normalized = key.lower().replace(" ", "")
        for box in self.boxes:
            if box.id.lower() == normalized or box.name.replace(" ", "").lower() == normalized:
                return box
        for box in self.boxes:
            if normalized in (box.id.lower(), box.name.replace(" ", "").lower()):
                return box
        return None

    def remove_box(self, key: str) -> bool:
        box = self.find_box(key)
        if box is None:
            return False
        self.boxes.remove(box)
        return True

    def boxes_on_page(self, page: int) -> list[TextBox]:
        return [b for b in self.boxes if b.page == page]

    # ------------------------------------------------------------------ 状态保存 / 加载
    def to_state(self) -> dict:
        return {
            "version": 1,
            "source": self.path,
            "kind": self.kind,
            "pages": [list(p) for p in self.pages],
            "boxes": [b.to_dict() for b in self.boxes],
        }

    def save_state(self, path: str) -> None:
        Path(path).write_text(json.dumps(self.to_state(), ensure_ascii=False, indent=2), encoding="utf-8")

    def load_state(self, path: str) -> None:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        boxes = [TextBox.from_dict(item) for item in data.get("boxes", [])]
        self.boxes = []
        max_id = 0
        for box in boxes:
            box.page = max(0, min(int(box.page), max(0, self.page_count() - 1)))
            pw, ph = self.page_size(box.page)
            box.x = max(0.0, min(box.x, pw - 8.0))
            box.y = max(0.0, min(box.y, ph - 8.0))
            box.w = max(8.0, min(box.w, pw - box.x))
            box.h = max(8.0, min(box.h, ph - box.y))
            self.boxes.append(box)
            try:
                num = int("".join(ch for ch in box.id if ch.isdigit()) or "0")
                max_id = max(max_id, num)
            except ValueError:
                pass
        self._box_counter = max(max_id, len(self.boxes))

    # ------------------------------------------------------------------ 导出
    def export(
        self,
        output_root: str | Path,
        formats: tuple[str, ...] | list[str] = ("png", "pdf"),
        scale: float = 2.0,
        style_params: dict | None = None,
        prefix: str = "document",
        progress: Callable[[int], None] | None = None,
    ) -> dict:
        """导出合成后的文档页面（PNG / PDF）。"""
        formats = {str(f).lower() for f in formats}
        if not formats:
            raise ValueError("请至少选择一种导出格式（PNG / PDF）")
        out_dir = _unique_output_dir(Path(output_root))
        images: list[Image.Image] = []
        warnings: list[str] = []
        for index in range(self.page_count()):
            if progress is not None:
                progress(index + 1)
            page_image = self.render_page(index, scale=scale, with_boxes=True, style_params=style_params)
            images.append(page_image)
        for box in self.boxes:
            if not box.text.strip():
                continue
            _info = render_box(box, style_params, scale=1.0)
            if not _info.fits:
                warnings.append(f"「{box.name}」文字较多，已自动缩小字号；如仍显示不全请扩大文字框或精简文字")
        result: dict[str, Any] = {
            "dir": out_dir,
            "pages": len(images),
            "png": [],
            "pdf": None,
            "long_image": None,
            "boxes": len(self.boxes),
            "warnings": warnings,
        }
        if "png" in formats:
            for index, image in enumerate(images):
                save_path = out_dir / f"{prefix}_{index + 1:02d}.png"
                image.convert("RGB").save(save_path)
                result["png"].append(save_path)
        if "pdf" in formats:
            pdf_path = out_dir / f"{prefix}.pdf"
            rgb_pages = [img.convert("RGB") for img in images]
            rgb_pages[0].save(
                str(pdf_path), "PDF", save_all=True, append_images=rgb_pages[1:], resolution=float(96.0 * scale)
            )
            result["pdf"] = pdf_path
        if "long" in formats:
            long_path = out_dir / f"{prefix}_long.png"
            width = max(img.width for img in images)
            total_height = sum(img.height for img in images)
            canvas = Image.new("RGB", (width, total_height), (255, 255, 255))
            y = 0
            for img in images:
                canvas.paste(img.convert("RGB"), (0, y))
                y += img.height
            canvas.save(long_path)
            result["long_image"] = long_path
        return result

    def close(self):
        if self._pdf_doc is not None:
            try:
                self._pdf_doc.close()
            except Exception:  # noqa: BLE001
                pass
            self._pdf_doc = None