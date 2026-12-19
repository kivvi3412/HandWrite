# -*- coding: utf-8 -*-
"""轻量 DOCX 页面渲染器（基于 PySide6 的 QPainter / QTextLayout，无需安装 Office / LibreOffice）。

支持常见排版结构：段落（对齐、首行缩进、加粗/斜体/字号/字体/颜色、混合 run）、
表格（网格列宽、行高、合并单元格 gridSpan/vMerge、单元格底纹、边框、垂直居中、分页续排）、
页面尺寸与页边距、简单页脚页码。用于把 Word 文档渲染成页面图片，供“文档填充”模式在其上框选文字框。
"""
from __future__ import annotations

import os
import sys
import zipfile
from dataclasses import dataclass, field
from typing import Any

from PIL import Image
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QGuiApplication,
    QImage,
    QPainter,
    QPen,
    QTextCharFormat,
    QTextLayout,
    QTextOption,
)

_FONT_ALIASES = {
    "宋体": ("SimSun", "NSimSun", "Microsoft YaHei", "微软雅黑"),
    "新宋体": ("NSimSun", "SimSun", "Microsoft YaHei"),
    "黑体": ("SimHei", "Microsoft YaHei"),
    "微软雅黑": ("Microsoft YaHei", "Microsoft YaHei UI", "SimSun"),
    "楷体": ("KaiTi", "STKaiti", "SimSun"),
    "仿宋": ("FangSong", "STFangsong", "SimSun"),
    "等线": ("DengXian", "Microsoft YaHei", "SimSun"),
    "华文中宋": ("STZhongsong", "SimSun"),
    "华文楷体": ("STKaiti", "KaiTi", "SimSun"),
    "华文仿宋": ("STFangsong", "FangSong", "SimSun"),
    "Arial": ("Arial", "Microsoft YaHei", "SimSun"),
    "Calibri": ("Calibri", "Microsoft YaHei", "SimSun"),
    "Times New Roman": ("Times New Roman", "SimSun"),
    "Cambria": ("Cambria", "SimSun"),
}
_font_env_cache: dict | None = None


def _font_environment() -> dict:
    """探测系统可用字体（仅在 GUI 线程/QGuiApplication 创建后缓存一次）。"""
    global _font_env_cache
    if _font_env_cache is not None:
        return _font_env_cache
    try:
        families = list(QFontDatabase.families())
    except Exception:  # noqa: BLE001
        families = []
    lookup: dict[str, str] = {}
    for name in families:
        lookup.setdefault(name.lower(), name)
    fallback = ""
    for cand in ("Microsoft YaHei", "微软雅黑", "SimSun", "宋体", "DengXian", "等线"):
        hit = lookup.get(cand.lower())
        if hit:
            fallback = hit
            break
    if not fallback:
        # 找任意支持简体中文的字体
        for name in families:
            try:
                systems = QFontDatabase.writingSystems(name) or []
                if QFontDatabase.WritingSystem.SimplifiedChinese in systems:
                    fallback = name
                    break
            except Exception:  # noqa: BLE001
                break
    _font_env_cache = {"families": lookup, "fallback": fallback}
    return _font_env_cache


def resolve_font_family(family: str) -> str:
    """把 Word 中的字体名（含中文别名）解析为系统实际安装的字体，避免显示方块/乱码。"""
    env = _font_environment()
    lookup = env["families"]
    name = (family or "").strip()
    if name:
        hit = lookup.get(name.lower())
        if hit:
            return hit
        for alias in _FONT_ALIASES.get(name, ()):
            hit = lookup.get(alias.lower())
            if hit:
                return hit
        # 去空格/大小写尝试一次，例如 "Microsoft YaHei UI"
        squeezed = name.replace(" ", "").lower()
        for key, hit in lookup.items():
            if key.replace(" ", "") == squeezed:
                return hit
    return env["fallback"] or name or "SimSun"

EMU_PER_PX = 914400.0 / 96.0  # 96 DPI 下 1px 对应的 EMU
TWIPS_PER_PX = 15.0  # 96 DPI 下 1px 对应的 twips


def ensure_qt_app():
    """确保存在 QGuiApplication（无界面渲染时也可工作）。"""
    app = QGuiApplication.instance()
    if app is None:
        if sys.platform.startswith("linux") and not os.environ.get("DISPLAY"):
            os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        app = QGuiApplication(sys.argv[:1])
    return app


# --------------------------------------------------------------------------- 数据结构
@dataclass
class Run:
    text: str
    font_family: str = "宋体"
    font_size: float = 10.5  # pt
    bold: bool = False
    italic: bool = False
    underline: bool = False
    color: str = "#000000"


@dataclass
class Paragraph:
    runs: list[Run] = field(default_factory=list)
    align: str = "left"  # left / center / right / justify
    first_line_indent: float = 0.0  # 逻辑 px
    space_before: float = 0.0
    space_after: float = 0.0
    hard_breaks: bool = False

    @property
    def text(self) -> str:
        return "".join(r.text for r in self.runs)


@dataclass
class Cell:
    paragraphs: list[Paragraph] = field(default_factory=list)
    grid_span: int = 1
    v_merge: str = ""  # "" / "restart" / "continue"
    v_align: str = "top"  # top / center / bottom
    shading: str | None = None


@dataclass
class Row:
    cells: list[Cell] = field(default_factory=list)
    min_height: float = 0.0  # 逻辑 px


@dataclass
class Table:
    grid_cols: list[float] = field(default_factory=list)  # 逻辑 px
    rows: list[Row] = field(default_factory=list)
    borders: bool = True
    cell_margin_lr: float = 7.2
    cell_margin_tb: float = 2.4
    align: str = "left"


@dataclass
class PageSetup:
    width: float = 794.0
    height: float = 1123.0
    top: float = 94.0
    bottom: float = 94.0
    left: float = 121.0
    right: float = 121.0


@dataclass
class DocxDocument:
    blocks: list[Any] = field(default_factory=list)
    page: PageSetup = field(default_factory=PageSetup)
    default_font: str = "宋体"
    default_size: float = 10.5


# --------------------------------------------------------------------------- 解析
def _w(tag: str) -> str:
    return "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}" + tag


def _attr(el, name: str, default=None):
    if el is None:
        return default
    return el.get(_w(name), default)


def _child(el, tag: str):
    if el is None:
        return None
    return el.find(_w(tag))


def _children(el, tag: str):
    if el is None:
        return []
    return el.findall(_w(tag))


def _parse_rpr(rpr, defaults: DocxDocument) -> dict:
    info = {
        "font_family": defaults.default_font,
        "font_size": defaults.default_size,
        "bold": False,
        "italic": False,
        "underline": False,
        "color": "#000000",
    }
    if rpr is None:
        return info
    rfonts = _child(rpr, "rFonts")
    if rfonts is not None:
        east = _attr(rfonts, "eastAsia") or _attr(rfonts, "ascii")
        if east:
            info["font_family"] = east
    sz = _child(rpr, "sz")
    if sz is not None and _attr(sz, "val"):
        try:
            info["font_size"] = float(_attr(sz, "val")) / 2.0
        except (TypeError, ValueError):
            pass
    for tag, key in (("b", "bold"), ("i", "italic"), ("u", "underline")):
        el = _child(rpr, tag)
        if el is not None:
            val = _attr(el, "val")
            info[key] = val not in ("0", "false", "none")
    color = _child(rpr, "color")
    if color is not None and _attr(color, "val") and _attr(color, "val") != "auto":
        val = _attr(color, "val")
        if len(val) == 6:
            info["color"] = "#" + val
    return info


def _parse_paragraph(p_el, defaults: DocxDocument) -> Paragraph:
    para = Paragraph()
    ppr = _child(p_el, "pPr")
    if ppr is not None:
        jc = _child(ppr, "jc")
        jc_val = _attr(jc, "val") if jc is not None else ""
        if jc_val == "center":
            para.align = "center"
        elif jc_val == "right":
            para.align = "right"
        elif jc_val in ("both", "distribute"):
            para.align = "justify"
        ind = _child(ppr, "ind")
        if ind is not None:
            chars = _attr(ind, "firstLineChars")
            first = _attr(ind, "firstLine")
            try:
                if chars:
                    para.first_line_indent = float(chars) / 100.0 * defaults.default_size * 96 / 72
                elif first:
                    para.first_line_indent = float(first) / TWIPS_PER_PX
            except (TypeError, ValueError):
                pass
        spacing = _child(ppr, "spacing")
        if spacing is not None:
            try:
                if _attr(spacing, "before"):
                    para.space_before = float(_attr(spacing, "before")) / TWIPS_PER_PX
                if _attr(spacing, "after"):
                    para.space_after = float(_attr(spacing, "after")) / TWIPS_PER_PX
            except (TypeError, ValueError):
                pass

    # 段落默认 run 样式
    default_info = _parse_rpr(_child(ppr, "rPr") if ppr is not None else None, defaults)

    def handle_run(r_el):
        rpr = _child(r_el, "rPr")
        info = _parse_rpr(rpr, defaults) if rpr is not None else dict(default_info)
        if rpr is not None:
            # 未显式指定的属性沿用段落默认
            if _child(rpr, "rFonts") is None:
                info["font_family"] = default_info["font_family"]
            if _child(rpr, "sz") is None:
                info["font_size"] = default_info["font_size"]
            if _child(rpr, "b") is None:
                info["bold"] = default_info["bold"]
            if _child(rpr, "i") is None:
                info["italic"] = default_info["italic"]
        pieces: list[str] = []
        for child in list(r_el):
            tag = child.tag
            if tag == _w("t"):
                pieces.append(child.text or "")
            elif tag == _w("tab"):
                pieces.append("    ")
            elif tag in (_w("br"), _w("cr")):
                pieces.append("\n")
        text = "".join(pieces)
        if text:
            para.runs.append(Run(text=text, **info))

    def walk(container):
        for child in list(container):
            if child.tag == _w("r"):
                handle_run(child)
            elif child.tag == _w("hyperlink"):
                walk(child)
            elif child.tag == _w("ins"):
                walk(child)

    walk(p_el)
    return para


def _parse_table(tbl_el, defaults: DocxDocument) -> Table:
    table = Table()
    tbl_pr = _child(tbl_el, "tblPr")
    if tbl_pr is not None:
        borders = _child(tbl_pr, "tblBorders")
        has_border = False
        if borders is not None:
            for b in list(borders):
                if _attr(b, "val") not in (None, "nil", "none"):
                    has_border = True
                    break
        table.borders = has_border
        mar = _child(tbl_pr, "tblCellMar")
        if mar is not None:
            left = _child(mar, "left")
            right = _child(mar, "right")
            top = _child(mar, "top")
            bottom = _child(mar, "bottom")
            try:
                if left is not None and _attr(left, "w"):
                    table.cell_margin_lr = max(table.cell_margin_lr, float(_attr(left, "w")) / TWIPS_PER_PX)
                if right is not None and _attr(right, "w"):
                    table.cell_margin_lr = max(table.cell_margin_lr, float(_attr(right, "w")) / TWIPS_PER_PX)
                if top is not None and _attr(top, "w"):
                    table.cell_margin_tb = max(table.cell_margin_tb, float(_attr(top, "w")) / TWIPS_PER_PX)
                if bottom is not None and _attr(bottom, "w"):
                    table.cell_margin_tb = max(table.cell_margin_tb, float(_attr(bottom, "w")) / TWIPS_PER_PX)
            except (TypeError, ValueError):
                pass
        jc = _child(tbl_pr, "jc")
        if jc is not None and _attr(jc, "val") == "center":
            table.align = "center"

    grid = _child(tbl_el, "tblGrid")
    if grid is not None:
        for col in _children(grid, "gridCol"):
            try:
                table.grid_cols.append(float(_attr(col, "w", "0")) / TWIPS_PER_PX)
            except (TypeError, ValueError):
                table.grid_cols.append(0.0)

    for tr_el in _children(tbl_el, "tr"):
        row = Row()
        tr_pr = _child(tr_el, "trPr")
        if tr_pr is not None:
            height = _child(tr_pr, "trHeight")
            if height is not None and _attr(height, "val"):
                try:
                    row.min_height = float(_attr(height, "val")) / TWIPS_PER_PX
                except (TypeError, ValueError):
                    pass
        for tc_el in _children(tr_el, "tc"):
            cell = Cell()
            tc_pr = _child(tc_el, "tcPr")
            if tc_pr is not None:
                span = _child(tc_pr, "gridSpan")
                if span is not None and _attr(span, "val"):
                    try:
                        cell.grid_span = max(1, int(_attr(span, "val")))
                    except (TypeError, ValueError):
                        pass
                vm = _child(tc_pr, "vMerge")
                if vm is not None:
                    cell.v_merge = _attr(vm, "val") or "continue"
                va = _child(tc_pr, "vAlign")
                if va is not None and _attr(va, "val"):
                    cell.v_align = _attr(va, "val")
                shd = _child(tc_pr, "shd")
                if shd is not None and _attr(shd, "fill") not in (None, "auto", "FFFFFF"):
                    cell.shading = "#" + _attr(shd, "fill")
            for child in list(tc_el):
                if child.tag == _w("p"):
                    cell.paragraphs.append(_parse_paragraph(child, defaults))
                elif child.tag == _w("tbl"):
                    # 嵌套表格简化处理：把其中的段落按顺序取出
                    for nested_p in child.iter(_w("p")):
                        cell.paragraphs.append(_parse_paragraph(nested_p, defaults))
            row.cells.append(cell)
        table.rows.append(row)
    return table


def parse_docx(path: str) -> DocxDocument:
    from docx import Document as _DocxDocument

    doc = _DocxDocument(path)
    result = DocxDocument()

    # 默认字体/字号
    try:
        styles = doc.styles.element
        rpr_default = styles.find(_w("docDefaults"))
        if rpr_default is not None:
            rpr = next(rpr_default.iter(_w("rPr")), None)
            if rpr is not None:
                sz = _child(rpr, "sz")
                if sz is not None and _attr(sz, "val"):
                    result.default_size = float(_attr(sz, "val")) / 2.0
                rfonts = _child(rpr, "rFonts")
                if rfonts is not None and _attr(rfonts, "eastAsia"):
                    result.default_font = _attr(rfonts, "eastAsia")
    except Exception:  # noqa: BLE001
        pass

    if doc.sections:
        sec = doc.sections[0]
        ps = PageSetup()
        if sec.page_width:
            ps.width = float(sec.page_width) / EMU_PER_PX
        if sec.page_height:
            ps.height = float(sec.page_height) / EMU_PER_PX
        if sec.top_margin is not None:
            ps.top = float(sec.top_margin) / EMU_PER_PX
        if sec.bottom_margin is not None:
            ps.bottom = float(sec.bottom_margin) / EMU_PER_PX
        if sec.left_margin is not None:
            ps.left = float(sec.left_margin) / EMU_PER_PX
        if sec.right_margin is not None:
            ps.right = float(sec.right_margin) / EMU_PER_PX
        result.page = ps

    body = doc.element.body
    for child in list(body):
        if child.tag == _w("p"):
            result.blocks.append(_parse_paragraph(child, result))
        elif child.tag == _w("tbl"):
            result.blocks.append(_parse_table(child, result))
    return result


def extract_docx_text(path: str) -> str:
    try:
        from docx import Document

        doc = Document(path)
        parts = [p.text for p in doc.paragraphs if p.text.strip()]
        for table in doc.tables:
            seen = set()
            for row in table.rows:
                for cell in row.cells:
                    if id(cell._tc) in seen:
                        continue
                    seen.add(id(cell._tc))
                    text = cell.text.strip()
                    if text:
                        parts.append(text)
        return "\n".join(parts)
    except Exception:  # noqa: BLE001
        return ""


# --------------------------------------------------------------------------- 渲染
def _qfont(run_or_default, size_px: float, bold=False, italic=False) -> QFont:
    family = resolve_font_family(str(run_or_default))
    fallback = _font_environment().get("fallback") or ""
    families = [family] if family else []
    for extra in ("Microsoft YaHei", "微软雅黑", "SimSun", "宋体", fallback):
        if extra and extra not in families:
            hit = (_font_environment()["families"].get(extra.lower()))
            if hit and hit not in families:
                families.append(hit)
    font = QFont(family)
    if families and hasattr(font, "setFamilies"):
        font.setFamilies(families)
    font.setPixelSize(max(1, int(round(size_px))))
    font.setBold(bold)
    font.setItalic(italic)
    return font


def _layout_paragraph(para: Paragraph, width: float) -> tuple[QTextLayout, float, list[tuple[Run, int, int]]]:
    """对一个段落做文字排版，返回 (QTextLayout, 高度, 文本区间→Run 映射)。"""
    text = para.text
    if text == "":
        font = _qfont("宋体", 10.5 * 96 / 72)
        layout = QTextLayout("", font)
        return layout, font.pixelSize() * 1.35, []

    base = para.runs[0] if para.runs else Run(text="")
    base_px = base.font_size * 96 / 72
    font = _qfont(base.font_family, base_px, bold=base.bold, italic=base.italic)
    layout = QTextLayout(text, font)
    option = QTextOption()
    alignment = {
        "center": Qt.AlignmentFlag.AlignHCenter,
        "right": Qt.AlignmentFlag.AlignRight,
        "justify": Qt.AlignmentFlag.AlignJustify,
    }.get(para.align, Qt.AlignmentFlag.AlignLeft)
    option.setAlignment(alignment | Qt.AlignmentFlag.AlignAbsolute)
    option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    layout.setTextOption(option)
    # 首行缩进通过额外空格模拟会改变换行，这里用 QTextLayout 的 setPosition 手动处理不做全局缩进；
    # 为保持简单，仅在首行起始处向右偏移（通过 formats? 不便于换行）。采用缩进空格方案：
    if para.first_line_indent > 0 and text:
        full_width_space_px = base_px
        count = max(1, int(round(para.first_line_indent / full_width_space_px)))
        # 段落文本前加全角空格（与 Word 首行缩进视觉一致）
        text = "\u3000" * count + text
        layout = QTextLayout(text, font)
        layout.setTextOption(option)

    formats: list[QTextLayout.FormatRange] = []
    pos = 0
    spans: list[tuple[Run, int, int]] = []
    offset_extra = len(text) - len(para.text)
    for idx, run in enumerate(para.runs):
        start = pos
        pos += len(run.text)
        end = pos
        fmt = QTextCharFormat()
        fmt.setFont(_qfont(run.font_family, run.font_size * 96 / 72, bold=run.bold, italic=run.italic))
        fmt.setForeground(QColor(run.color))
        if run.underline:
            fmt.setFontUnderline(True)
        fr = QTextLayout.FormatRange()
        fr.start = start + offset_extra
        fr.length = len(run.text)
        fr.format = fmt
        formats.append(fr)
        spans.append((run, start + offset_extra, end + offset_extra))
    if offset_extra:
        indent_run = Run(text="\u3000" * offset_extra, font_family=base.font_family, font_size=base.font_size,
                         bold=base.bold, italic=base.italic, color=base.color)
        spans.insert(0, (indent_run, 0, offset_extra))
    if formats:
        layout.setFormats(formats)

    y = 0.0
    layout.beginLayout()
    while True:
        line = layout.createLine()
        if not line.isValid():
            break
        line.setLineWidth(width)
        line.setPosition(QPointF(0, y))
        y += line.height()
        if y > 100000:  # 防止异常文档死循环
            break
    layout.endLayout()
    return layout, y, spans


def _draw_paragraph(painter: QPainter, para: Paragraph, x: float, y: float, width: float) -> float:
    layout, height, _spans = _layout_paragraph(para, width)
    layout.draw(painter, QPointF(x, y))
    return height


def _paragraph_runs_text_height(para: Paragraph, width: float) -> float:
    _layout, height, _spans = _layout_paragraph(para, width)
    return height


def render_docx_document(doc: DocxDocument, scale: float = 1.0, progress=None) -> list[Image.Image]:
    """把解析后的文档按页渲染为 PIL 图像，逻辑坐标 96 DPI，输出尺寸 = 逻辑尺寸 * scale。

    progress: 可选回调 progress(pages_done)，每完成一页调用一次（用于后台线程进度提示）。
    """
    ensure_qt_app()
    ps = doc.page
    out_w = max(1, int(round(ps.width * scale)))
    out_h = max(1, int(round(ps.height * scale)))

    layout_cache: dict[tuple[int, int], tuple[QTextLayout, float, list[tuple[Run, int, int]]]] = {}

    def _get_layout(para: Paragraph, width: float):
        key = (id(para), int(round(float(width) * 100)))
        cached = layout_cache.get(key)
        if cached is None:
            cached = _layout_paragraph(para, width)
            layout_cache[key] = cached
        return cached

    def _draw_paragraph_cached(painter: QPainter, para: Paragraph, x: float, y: float, width: float) -> float:
        layout, height, _spans = _get_layout(para, width)
        layout.draw(painter, QPointF(x, y))
        return height

    def _text_height_cached(para: Paragraph, width: float) -> float:
        _layout, height, _spans = _get_layout(para, width)
        return height

    pages: list[Image.Image] = []
    qimage = QImage(out_w, out_h, QImage.Format.Format_ARGB32)
    qimage.fill(QColor("#ffffff"))
    painter = QPainter(qimage)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
    painter.scale(scale, scale)

    content_x = ps.left
    content_w = max(10.0, ps.width - ps.left - ps.right)
    bottom_limit = ps.height - ps.bottom
    page_no = 1
    y = ps.top

    def finish_page():
        nonlocal qimage, painter, page_no
        # 页脚页码
        footer_font = _qfont("宋体", 9 * 96 / 72)
        painter.setFont(footer_font)
        painter.setPen(QPen(QColor("#333333")))
        painter.drawText(
            QRectF(0, ps.height - max(28.0, ps.bottom * 0.55), ps.width, 20),
            int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter),
            str(page_no),
        )
        painter.end()
        img = qimage.convertToFormat(QImage.Format.Format_RGB888)
        ptr = img.constBits()
        pil = Image.frombuffer("RGB", (img.width(), img.height()), bytes(ptr), "raw", "RGB", img.bytesPerLine(), 1).copy()
        pages.append(pil)
        page_no += 1
        if progress is not None:
            try:
                progress(len(pages))
            except Exception:  # noqa: BLE001
                pass
        qimage = QImage(out_w, out_h, QImage.Format.Format_ARGB32)
        qimage.fill(QColor("#ffffff"))
        painter = QPainter(qimage)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.scale(scale, scale)

    def new_page_if_needed(needed: float):
        nonlocal y
        if y + needed > bottom_limit + 0.5 and y > ps.top + 0.5:
            finish_page()
            y = ps.top

    def has_table_borders(tbl: Table) -> bool:
        return tbl.borders

    # 预计算每个单元格的文本行渲染高度（用于确定行高）
    def cell_inner_width(tbl: Table, cell: Cell, col_width: float) -> float:
        return max(8.0, col_width - 2 * tbl.cell_margin_lr)

    def cell_text_height(tbl: Table, cell: Cell, col_width: float) -> float:
        inner = cell_inner_width(tbl, cell, col_width)
        h = 0.0
        for para in cell.paragraphs:
            h += _text_height_cached(para, inner)
            h += para.space_before + para.space_after
        return max(h, 0.0)

    def draw_cell_paragraphs(painter: QPainter, tbl: Table, cell: Cell, x: float, y: float, w: float, h: float):
        inner = cell_inner_width(tbl, cell, w)
        total_h = cell_text_height(tbl, cell, w)
        if cell.v_align == "center":
            cy = y + max(0.0, (h - total_h) / 2.0)
        elif cell.v_align == "bottom":
            cy = y + max(0.0, h - total_h - tbl.cell_margin_tb)
        else:
            cy = y + tbl.cell_margin_tb
        for para in cell.paragraphs:
            cy += para.space_before
            drew = _draw_paragraph_cached(painter, para, x + tbl.cell_margin_lr, cy, inner)
            cy += drew + para.space_after

    def draw_table(tbl: Table):
        nonlocal y
        cols = list(tbl.grid_cols) or [content_w]
        total_w = sum(cols)
        if total_w <= 0:
            return
        # 按比例缩放到内容宽度以内（如果 exceed 则按实际宽度，向左对齐防止超出页面）
        if total_w > content_w + 1:
            scale_f = content_w / total_w
            cols = [c * scale_f for c in cols]
            total_w = sum(cols)
        table_x = content_x
        if tbl.align == "center":
            table_x = content_x + max(0.0, (content_w - total_w) / 2.0)

        # 处理 vMerge：记录每个 (row, col) 的合并起点
        row_heights: list[float] = []
        row_grid: list[list[tuple[int, Cell]]] = []
        for row in tbl.rows:
            col_idx = 0
            entries: list[tuple[int, Cell]] = []
            for cell in row.cells:
                entries.append((col_idx, cell))
                col_idx += max(1, cell.grid_span)
            row_grid.append(entries)

        for r_idx, row in enumerate(tbl.rows):
            entries = row_grid[r_idx]
            max_h = row.min_height
            for col_idx, cell in entries:
                span = max(1, cell.grid_span)
                cw = sum(cols[col_idx: col_idx + span]) if col_idx < len(cols) else cols[-1]
                if cell.v_merge == "continue":
                    continue
                # 向下合并的续行高度
                if cell.v_merge == "restart":
                    continue
                max_h = max(max_h, cell_text_height(tbl, cell, cw) + 2 * tbl.cell_margin_tb)
            row_heights.append(max_h)
        # 为纵向合并的单元格累计高度（简单：起点行高叠加后续 continue 行高）
        for r_idx, entries in enumerate(row_grid):
            for col_idx, cell in entries:
                if cell.v_merge == "restart":
                    span_h = 0.0
                    for rr in range(r_idx, len(row_grid)):
                        span_h += row_heights[rr]
                        if rr + 1 >= len(row_grid):
                            break
                        # 下一行同列是否为 continue
                        cont = False
                        for ci, c2 in row_grid[rr + 1]:
                            if ci == col_idx and c2.v_merge == "continue":
                                cont = True
                                break
                        if not cont:
                            break
                    span = max(1, cell.grid_span)
                    cw = sum(cols[col_idx: col_idx + span]) if col_idx < len(cols) else cols[-1]
                    needed = cell_text_height(tbl, cell, cw) + 2 * tbl.cell_margin_tb
                    extra = needed - span_h
                    if extra > 0:
                        row_heights[r_idx] += extra

        r_idx = 0
        while r_idx < len(tbl.rows):
            row = tbl.rows[r_idx]
            entries = row_grid[r_idx]
            row_h = row_heights[r_idx]
            # 分页：整行放不下且当前页已有内容则换页
            new_page_if_needed(row_h)
            y_top = y

            # 先计算纵向合并单元格的跨越高度（只考虑同一页内的续行；跨页则截断）
            for col_idx, cell in entries:
                span = max(1, cell.grid_span)
                cw = sum(cols[col_idx: col_idx + span]) if col_idx < len(cols) else cols[-1]
                cell_x = table_x + sum(cols[:col_idx])
                cell_h = row_h
                if cell.v_merge == "restart":
                    span_h = row_h
                    rr = r_idx + 1
                    while rr < len(tbl.rows):
                        cont = any(ci == col_idx and c2.v_merge == "continue" for ci, c2 in row_grid[rr])
                        if not cont:
                            break
                        if y_top + span_h + row_heights[rr] > bottom_limit + 0.5:
                            break
                        span_h += row_heights[rr]
                        rr += 1
                    cell_h = span_h

                # 单元格底纹
                if cell.shading:
                    painter.fillRect(QRectF(cell_x, y_top, cw, cell_h), QColor(cell.shading))
                # 单元格边框
                if has_table_borders(tbl):
                    painter.setPen(QPen(QColor("#000000"), 0.9))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawRect(QRectF(cell_x, y_top, cw, cell_h))
                if cell.v_merge == "continue":
                    continue
                draw_cell_paragraphs(painter, tbl, cell, cell_x, y_top, cw, cell_h)

            # 推进 y：处理 continue 行的行高不重复叠加的问题：
            y = y_top + row_h
            # 若下一行是 continue（属于上面 vMerge restart 的延伸），我们不重复累加高度？为简化，continue 行也占用自身高度
            r_idx += 1

        y += 2.0

    for block in doc.blocks:
        if isinstance(block, Paragraph):
            if block.text == "" and not block.runs:
                # 空段落高度
                height = _text_height_cached(block, content_w)
                new_page_if_needed(height)
                y += height + block.space_before + block.space_after
                continue
            height = _text_height_cached(block, content_w)
            new_page_if_needed(height + block.space_before + block.space_after)
            y += block.space_before
            _draw_paragraph_cached(painter, block, content_x, y, content_w)
            y += height + block.space_after
        elif isinstance(block, Table):
            draw_table(block)

    finish_page()
    return pages


def render_docx_pages(path: str, scale: float = 1.0, progress=None) -> list[Image.Image]:
    return render_docx_document(parse_docx(path), scale=scale, progress=progress)


if __name__ == "__main__":  # pragma: no cover
    if len(sys.argv) < 3:
        print("usage: python docx_render.py input.docx output_dir")
        sys.exit(1)
    out = sys.argv[2]
    os.makedirs(out, exist_ok=True)
    for i, page in enumerate(render_docx_pages(sys.argv[1], scale=1.5), 1):
        page.save(os.path.join(out, f"page_{i:02d}.png"))
    print("done")