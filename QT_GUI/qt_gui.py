# -*- coding: utf-8 -*-
"""HandWrite Generator 2.2 主界面（PySide6，纯代码构建，无需 Qt Designer）。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGraphicsView,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from doc_canvas import DocumentCanvas

STYLE_SHEET = """
QDialog {
    background: #eef1f8;
    font-family: "Microsoft YaHei UI", "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", sans-serif;
    font-size: 13px;
    color: #1e293b;
}
QFrame#hero_frame {
    border-radius: 18px;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #17214a, stop:0.45 #233a8f, stop:1 #4f46e5);
    border: 1px solid rgba(255, 255, 255, 0.14);
}
QLabel#label_app_logo {
    background: rgba(255, 255, 255, 0.16);
    border: 1px solid rgba(255, 255, 255, 0.28);
    border-radius: 14px;
    font-size: 24px;
    color: #ffffff;
}
QLabel#label_app_title { font-size: 22px; font-weight: 800; color: #ffffff; letter-spacing: 0.5px; }
QLabel#label_app_subtitle { color: #c7d2fe; font-size: 12px; }
QLabel#label_version_pill {
    background: rgba(255, 255, 255, 0.14);
    border: 1px solid rgba(255, 255, 255, 0.26);
    border-radius: 11px;
    padding: 4px 12px;
    color: #e0e7ff;
    font-size: 12px;
    font-weight: 700;
}
QPushButton#pushButton_mode_handwrite, QPushButton#pushButton_mode_document {
    background: rgba(255, 255, 255, 0.10);
    border: 1px solid rgba(255, 255, 255, 0.30);
    border-radius: 11px;
    color: #eef2ff;
    padding: 6px 14px;
    font-weight: 700;
    font-size: 13px;
}
QPushButton#pushButton_mode_handwrite:hover, QPushButton#pushButton_mode_document:hover {
    background: rgba(255, 255, 255, 0.22);
    color: #ffffff;
    border-color: rgba(255, 255, 255, 0.55);
}
QPushButton#pushButton_mode_handwrite:checked, QPushButton#pushButton_mode_document:checked {
    background: #ffffff;
    color: #1e3a8a;
    border: 1px solid #ffffff;
}
QFrame#preview_card {
    background: #ffffff;
    border: 1px solid #dfe5f1;
    border-radius: 16px;
}
QLabel#label_section { color: #334155; font-weight: 700; }
QLabel#label_hint { color: #8a94a6; font-size: 12px; }
QLabel#label_doc_tip { color: #6b7280; font-size: 12px; }
QLabel#label_doc_name { font-weight: 700; color: #1e3a8a; }
QLabel#label_doc_pages {
    background: #eef2ff; color: #4338ca; border-radius: 9px; padding: 2px 8px; font-size: 12px;
}
QLabel#label_doc_box_count { color: #64748b; font-size: 12px; }
QGraphicsView#img_preview {
    border: none;
    border-radius: 12px;
    background: #e9edf7;
}
QGraphicsView#doc_view {
    border: none;
    border-radius: 12px;
    background: #e9edf7;
}
QTabWidget::pane {
    border: 1px solid #e2e8f3;
    border-radius: 12px;
    background: #ffffff;
    top: -1px;
}
QTabBar::tab {
    padding: 5px 12px;
    margin-right: 3px;
    border: 1px solid transparent;
    border-radius: 9px;
    color: #64748b;
    background: transparent;
    font-weight: 600;
}
QTabBar::tab:selected {
    color: #ffffff;
    font-weight: 700;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #4f46e5, stop:1 #6366f1);
    border-color: transparent;
}
QTabBar::tab:hover:!selected { color: #4f46e5; background: #eef2ff; }
QPlainTextEdit, QTextBrowser, QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {
    border: 1px solid #d5dcea;
    border-radius: 8px;
    padding: 4px 8px;
    background: #ffffff;
    selection-background-color: #c7d2fe;
    selection-color: #1e1b4b;
    min-height: 22px;
}
QPlainTextEdit:focus, QTextBrowser:focus, QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {
    border: 1px solid #6366f1;
    background: #fdfdff;
}
QPlainTextEdit:hover, QLineEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover, QComboBox:hover {
    border-color: #a5b4fc;
}
QTextBrowser#textBrowser_ai_log {
    background: #f8faff;
    font-size: 12px;
    border: 1px solid #e0e7ff;
}
QPushButton#pushButton_ai_send {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #4f46e5, stop:1 #7c3aed);
    color: #ffffff;
    border: none;
    border-radius: 9px;
    padding: 8px 16px;
    font-weight: 700;
}
QPushButton#pushButton_ai_send:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #4338ca, stop:1 #6d28d9);
    color: #ffffff;
}
QPushButton#pushButton_ai_send:disabled { background: #c7d2fe; }
QComboBox::drop-down { border: none; width: 22px; }
QComboBox QAbstractItemView {
    border: 1px solid #cbd5e1;
    border-radius: 8px;
    background: #ffffff;
    selection-background-color: #e0e7ff;
    selection-color: #1e293b;
    outline: 0;
    padding: 4px;
}
QPushButton {
    background: #ffffff;
    border: 1px solid #d5dcea;
    border-radius: 8px;
    padding: 5px 10px;
    color: #1e293b;
    font-weight: 600;
}
QPushButton:hover { border-color: #818cf8; color: #4338ca; background: #f5f6ff; }
QPushButton:pressed { background: #eef2ff; }
QPushButton:disabled { color: #a3aab8; background: #f1f4f9; border-color: #e2e8f0; }
QPushButton#pushButton_export {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #4f46e5, stop:1 #9333ea);
    color: #ffffff;
    border: none;
    border-radius: 11px;
    padding: 8px 16px;
    font-size: 15px;
    font-weight: 800;
    letter-spacing: 1px;
}
QPushButton#pushButton_export:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #4338ca, stop:1 #7e22ce);
    color: #ffffff;
}
QPushButton#pushButton_export:pressed { background: #3730a3; }
QPushButton#pushButton_export:disabled { background: #c7d2fe; color: #ffffff; }
QPushButton#pushButton_doc_export {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0ea5e9, stop:1 #6366f1);
    color: #ffffff;
    border: none;
    border-radius: 11px;
    padding: 8px 16px;
    font-size: 15px;
    font-weight: 800;
    letter-spacing: 1px;
}
QPushButton#pushButton_doc_export:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0284c7, stop:1 #4f46e5);
    color: #ffffff;
}
QPushButton#pushButton_doc_export:disabled { background: #bfdbfe; color: #ffffff; }
QPushButton#pushButton_import_doc {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #6366f1, stop:1 #8b5cf6);
    color: #ffffff;
    border: none;
    border-radius: 9px;
    padding: 7px 14px;
    font-weight: 700;
}
QPushButton#pushButton_import_doc:hover { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #4f46e5, stop:1 #7c3aed); color: #ffffff; }
QPushButton#pushButton_prev, QPushButton#pushButton_next { padding: 5px 12px; border-radius: 9px; }
QPushButton#pushButton_box_delete { color: #b91c1c; }
QPushButton#pushButton_box_delete:hover { border-color: #fca5a5; background: #fef2f2; color: #b91c1c; }
QFrame#frame_nav {
    background: #ffffff;
    border: 1px solid #dfe5f1;
    border-radius: 12px;
}
QListWidget#listWidget_boxes {
    background: #fbfcff;
    border: 1px solid #e0e7ff;
    border-radius: 10px;
    padding: 4px;
    outline: 0;
}
QListWidget#listWidget_boxes::item {
    padding: 5px 8px;
    border-radius: 7px;
    color: #334155;
}
QListWidget#listWidget_boxes::item:selected {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #e0e7ff, stop:1 #ede9fe);
    color: #3730a3;
    font-weight: 700;
}
QListWidget#listWidget_boxes::item:hover:!selected { background: #eef2ff; }
QFrame#box_editor_frame {
    background: #fbfcff;
    border: 1px solid #e2e8f3;
    border-radius: 10px;
}
QLabel#label_main_status {
    padding: 5px 10px;
    border-radius: 9px;
    background: #eef2ff;
    color: #4338ca;
    border: 1px solid #e0e7ff;
    font-weight: 600;
}
QLabel#label_main_status[kind="error"] { background: #fef2f2; color: #b91c1c; border-color: #fecaca; }
QLabel#label_main_status[kind="success"] { background: #ecfdf5; color: #047857; border-color: #a7f3d0; }
QLabel#label_main_status[kind="busy"] { background: #fffbeb; color: #b45309; border-color: #fde68a; }
QLabel#label_current_config { color: #64748b; font-size: 12px; }
QScrollBar:vertical { background: transparent; width: 8px; margin: 2px; }
QScrollBar::handle:vertical { background: #c7d2fe; border-radius: 4px; min-height: 24px; }
QScrollBar::handle:vertical:hover { background: #a5b4fc; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QCheckBox { spacing: 6px; color: #334155; }
QCheckBox::indicator { width: 16px; height: 16px; }
QToolTip {
    background: #1e293b;
    color: #f8fafc;
    border: 1px solid #334155;
    padding: 5px 8px;
    border-radius: 6px;
}
"""


def _spin(minimum: int, maximum: int, suffix: str = "", step: int = 1) -> QSpinBox:
    box = QSpinBox()
    box.setRange(minimum, maximum)
    box.setSingleStep(step)
    if suffix:
        box.setSuffix(suffix)
    return box


def _dspin(maximum: float, step: float, decimals: int = 2, minimum: float = 0.0) -> QDoubleSpinBox:
    box = QDoubleSpinBox()
    box.setRange(minimum, maximum)
    box.setDecimals(decimals)
    box.setSingleStep(step)
    return box


class Ui_Form(object):
    """构建界面并暴露所有控件属性（沿用原 Ui_Form 命名习惯）。"""

    def setupUi(self, Form: QDialog):
        Form.setObjectName("Form")
        Form.setWindowTitle("HandWrite Studio · 手写与文档填充工作台")
        Form.resize(1320, 680)
        Form.setMinimumSize(1080, 560)
        Form.setStyleSheet(STYLE_SHEET)
        Form.setAcceptDrops(True)

        self.root_layout = QVBoxLayout(Form)
        self.root_layout.setContentsMargins(14, 8, 14, 8)
        self.root_layout.setSpacing(8)

        # ============================ 顶部 Hero 区 ============================
        self.hero_frame = QFrame()
        self.hero_frame.setObjectName("hero_frame")
        self.hero_layout = QHBoxLayout(self.hero_frame)
        self.hero_layout.setContentsMargins(16, 7, 16, 7)
        self.hero_layout.setSpacing(10)

        self.label_app_logo = QLabel("✒")
        self.label_app_logo.setObjectName("label_app_logo")
        self.label_app_logo.setFixedSize(40, 40)
        self.label_app_logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hero_layout.addWidget(self.label_app_logo)

        self.hero_text_layout = QVBoxLayout()
        self.hero_text_layout.setSpacing(2)
        self.label_app_title = QLabel("HandWrite Studio")
        self.label_app_title.setObjectName("label_app_title")
        self.label_app_subtitle = QLabel("AI 手写工作台 · 真人笔迹渲染 · PDF / Word 多文字框填充 · 一键导出")
        self.label_app_subtitle.setObjectName("label_app_subtitle")
        self.hero_text_layout.addWidget(self.label_app_title)
        self.hero_text_layout.addWidget(self.label_app_subtitle)
        self.hero_layout.addLayout(self.hero_text_layout)
        self.hero_layout.addStretch(1)

        self.label_version_pill = QLabel("v2.2 · 真人笔迹 · 文档填充")
        self.label_version_pill.setObjectName("label_version_pill")
        self.hero_layout.addWidget(self.label_version_pill)

        self.pushButton_mode_handwrite = QPushButton("✍ 手写纸张")
        self.pushButton_mode_handwrite.setObjectName("pushButton_mode_handwrite")
        self.pushButton_mode_handwrite.setCheckable(True)
        self.pushButton_mode_handwrite.setChecked(True)
        self.pushButton_mode_handwrite.setToolTip("在空白纸张或稿纸上自由生成多页手写内容")
        self.pushButton_mode_document = QPushButton("📄 文档填充")
        self.pushButton_mode_document.setObjectName("pushButton_mode_document")
        self.pushButton_mode_document.setCheckable(True)
        self.pushButton_mode_document.setToolTip("导入 PDF / Word，在页面上框选多个文字框并填入手写文字")
        self.hero_layout.addWidget(self.pushButton_mode_handwrite)
        self.hero_layout.addWidget(self.pushButton_mode_document)
        self.root_layout.addWidget(self.hero_frame)

        # ============================ 主体：左预览 + 右面板 ============================
        self.body_layout = QHBoxLayout()
        self.body_layout.setSpacing(14)
        self.root_layout.addLayout(self.body_layout, 1)

        # ---------------------------- 左侧：预览区 ----------------------------
        self.left_layout = QVBoxLayout()
        self.left_layout.setSpacing(10)
        self.left_layout.setContentsMargins(0, 0, 0, 0)

        self.preview_card = QFrame()
        self.preview_card.setObjectName("preview_card")
        self.preview_card_layout = QVBoxLayout(self.preview_card)
        self.preview_card_layout.setContentsMargins(10, 10, 10, 10)
        self.preview_card_layout.setSpacing(8)

        self.preview_stack = QStackedWidget()
        self.preview_stack.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        self.img_preview = QGraphicsView()
        self.img_preview.setObjectName("img_preview")
        self.img_preview.setRenderHints(
            QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
        )
        self.img_preview.setMinimumHeight(300)
        self.img_preview.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.img_preview.setFrameShape(QFrame.Shape.NoFrame)
        self.preview_stack.addWidget(self.img_preview)

        self.doc_view = DocumentCanvas()
        self.doc_view.setObjectName("doc_view")
        self.doc_view.setMinimumHeight(300)
        self.doc_view.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.preview_stack.addWidget(self.doc_view)
        self.preview_card_layout.addWidget(self.preview_stack, 1)

        self.left_layout.addWidget(self.preview_card, 1)

        self.frame_nav = QFrame()
        self.frame_nav.setObjectName("frame_nav")
        self.nav_layout = QHBoxLayout(self.frame_nav)
        self.nav_layout.setContentsMargins(10, 7, 10, 7)
        self.nav_layout.setSpacing(8)
        self.pushButton_prev = QPushButton("◀ 上一页")
        self.pushButton_prev.setObjectName("pushButton_prev")
        self.page_label = QLabel("页码")
        self.page_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.page_number = QComboBox()
        self.page_number.setMinimumWidth(76)
        self.page_number.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.label_page_count = QLabel("共 1 页")
        self.label_page_count.setObjectName("label_hint")
        self.pushButton_next = QPushButton("下一页 ▶")
        self.pushButton_next.setObjectName("pushButton_next")
        self.label_preview_info = QLabel("")
        self.label_preview_info.setObjectName("label_hint")
        self.label_preview_info.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.nav_layout.addWidget(self.pushButton_prev)
        self.nav_layout.addWidget(self.page_label)
        self.nav_layout.addWidget(self.page_number)
        self.nav_layout.addWidget(self.label_page_count)
        self.nav_layout.addWidget(self.pushButton_next)
        self.nav_layout.addStretch(1)
        self.pushButton_doc_zoom_out = QPushButton("－")
        self.pushButton_doc_zoom_out.setObjectName("pushButton_doc_zoom_out")
        self.pushButton_doc_zoom_out.setToolTip("缩小文档（Ctrl + 滚轮）")
        self.pushButton_doc_zoom_out.setFixedWidth(34)
        self.label_doc_zoom = QLabel("100%")
        self.label_doc_zoom.setObjectName("label_doc_zoom")
        self.label_doc_zoom.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label_doc_zoom.setMinimumWidth(48)
        self.label_doc_zoom.setToolTip("当前缩放比例（100% = 适应窗口），Ctrl + 滚轮也可缩放")
        self.pushButton_doc_zoom_in = QPushButton("＋")
        self.pushButton_doc_zoom_in.setObjectName("pushButton_doc_zoom_in")
        self.pushButton_doc_zoom_in.setToolTip("放大文档，文字框与手写内容一起放大（Ctrl + 滚轮）")
        self.pushButton_doc_zoom_in.setFixedWidth(34)
        self.pushButton_doc_zoom_fit = QPushButton("适应窗口")
        self.pushButton_doc_zoom_fit.setObjectName("pushButton_doc_zoom_fit")
        self.pushButton_doc_zoom_fit.setToolTip("恢复适应窗口大小（重置缩放）")
        self.nav_layout.addWidget(self.pushButton_doc_zoom_out)
        self.nav_layout.addWidget(self.label_doc_zoom)
        self.nav_layout.addWidget(self.pushButton_doc_zoom_in)
        self.nav_layout.addWidget(self.pushButton_doc_zoom_fit)
        self.nav_layout.addSpacing(6)
        self.label_preview_info = QLabel("")
        self.label_preview_info.setObjectName("label_hint")
        self.label_preview_info.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.nav_layout.addWidget(self.label_preview_info)
        for _w in (self.pushButton_doc_zoom_out, self.label_doc_zoom,
                   self.pushButton_doc_zoom_in, self.pushButton_doc_zoom_fit):
            _w.setVisible(False)
        self.left_layout.addWidget(self.frame_nav)

        self.body_layout.addLayout(self.left_layout, 1)

        # ---------------------------- 右侧：设置面板 ----------------------------
        self.panel = QWidget()
        self.panel.setFixedWidth(470)
        self.Info = QVBoxLayout(self.panel)
        self.Info.setSpacing(10)
        self.Info.setContentsMargins(0, 0, 0, 0)

        self.panel_stack = QStackedWidget()
        self.Info.addWidget(self.panel_stack, 1)

        # ===================== 面板页 1：手写纸张（五页签） =====================
        self.handwrite_page = QWidget()
        self.handwrite_page_layout = QVBoxLayout(self.handwrite_page)
        self.handwrite_page_layout.setContentsMargins(0, 0, 0, 0)
        self.handwrite_page_layout.setSpacing(8)

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.handwrite_page_layout.addWidget(self.tabs, 1)

        # ---------------------------- Tab 1: 内容 ----------------------------
        self.tab_content = QWidget()
        self.content_layout = QVBoxLayout(self.tab_content)
        self.content_layout.setContentsMargins(12, 12, 12, 12)
        self.content_layout.setSpacing(8)

        self.label_text_hint = QLabel("输入需要生成的手写文字。支持多段落，超出页面会自动分页。")
        self.label_text_hint.setObjectName("label_hint")
        self.label_text_hint.setWordWrap(True)
        self.content_layout.addWidget(self.label_text_hint)

        self.textEdit_main = QPlainTextEdit()
        self.textEdit_main.setPlaceholderText("在这里粘贴或输入文字…")
        self.textEdit_main.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.content_layout.addWidget(self.textEdit_main, 1)

        self.content_tools_layout = QHBoxLayout()
        self.content_tools_layout.setSpacing(8)
        self.label_char_count = QLabel("字数：0")
        self.label_char_count.setObjectName("label_hint")
        self.pushButton_import_text = QPushButton("导入文本")
        self.pushButton_import_text.setToolTip("从 .txt / .md 文件导入文字（UTF-8 或 GBK）")
        self.pushButton_clear_text = QPushButton("清空")
        self.content_tools_layout.addWidget(self.label_char_count)
        self.content_tools_layout.addStretch(1)
        self.content_tools_layout.addWidget(self.pushButton_import_text)
        self.content_tools_layout.addWidget(self.pushButton_clear_text)
        self.content_layout.addLayout(self.content_tools_layout)

        self.indent_layout = QHBoxLayout()
        self.indent_layout.setSpacing(8)
        self.label_paragraph_indent = QLabel("段落首行缩进")
        self.spin_paragraph_indent = _spin(0, 8, " 字")
        self.spin_paragraph_indent.setToolTip("每个自然段首行自动空出的全角字符数（常见为 2）")
        self.indent_layout.addWidget(self.label_paragraph_indent)
        self.indent_layout.addStretch(1)
        self.indent_layout.addWidget(self.spin_paragraph_indent)
        self.content_layout.addLayout(self.indent_layout)
        self.tabs.addTab(self.tab_content, "内容")

        # ---------------------------- Tab 2: 排版 ----------------------------
        self.tab_layout = QWidget()
        self.layout_layout = QVBoxLayout(self.tab_layout)
        self.layout_layout.setContentsMargins(12, 12, 12, 12)
        self.layout_layout.setSpacing(8)

        self.paper_form = QFormLayout()
        self.paper_form.setHorizontalSpacing(14)
        self.paper_form.setVerticalSpacing(8)
        self.paper_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self.combo_paper_preset = QComboBox()
        self.paper_form.addRow("纸张预设", self.combo_paper_preset)

        self.size_layout = QHBoxLayout()
        self.size_layout.setSpacing(6)
        self.spin_width = _spin(50, 5000, " px")
        self.resolution_x = QLabel("×")
        self.spin_height = _spin(50, 8000, " px")
        self.size_layout.addWidget(self.spin_width)
        self.size_layout.addWidget(self.resolution_x)
        self.size_layout.addWidget(self.spin_height)
        self.paper_form.addRow("纸张宽高", self.size_layout)

        self.combo_ttf = QComboBox()
        self.combo_ttf.setMinimumWidth(210)
        self.paper_form.addRow("字体", self.combo_ttf)

        self.font_size_layout = QHBoxLayout()
        self.font_size_layout.setSpacing(6)
        self.spin_font_size = _spin(5, 500, " px")
        self.spin_line_spacing = _spin(5, 1000, " px")
        self.font_size_layout.addWidget(self.spin_font_size)
        self.font_size_layout.addWidget(QLabel("行距"))
        self.font_size_layout.addWidget(self.spin_line_spacing)
        self.paper_form.addRow("字体大小", self.font_size_layout)

        self.word_spacing_layout = QHBoxLayout()
        self.word_spacing_layout.setSpacing(6)
        self.spin_word_spacing = _spin(-100, 500, " px")
        self.word_spacing_layout.addWidget(self.spin_word_spacing)
        self.word_spacing_layout.addStretch(1)
        self.paper_form.addRow("字距", self.word_spacing_layout)

        self.layout_layout.addLayout(self.paper_form)

        self.label_margin = QLabel("留白（像素）")
        self.label_margin.setObjectName("label_section")
        self.layout_layout.addWidget(self.label_margin)
        self.margin_layout = QGridLayout()
        self.margin_layout.setHorizontalSpacing(8)
        self.margin_layout.setVerticalSpacing(6)
        self.spin_margin_top = _spin(0, 2000, " px")
        self.spin_margin_bottom = _spin(0, 2000, " px")
        self.spin_margin_left = _spin(0, 2000, " px")
        self.spin_margin_right = _spin(0, 2000, " px")
        for col, (text, widget) in enumerate(
            [("上", self.spin_margin_top), ("下", self.spin_margin_bottom), ("左", self.spin_margin_left), ("右", self.spin_margin_right)]
        ):
            cell = QVBoxLayout()
            cell.setSpacing(2)
            lab = QLabel(text)
            lab.setObjectName("label_hint")
            lab.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cell.addWidget(lab)
            cell.addWidget(widget)
            self.margin_layout.addLayout(cell, 0, col)
        self.layout_layout.addLayout(self.margin_layout)

        self.label_layout_tip = QLabel("提示：字体大小不能超过行距；纸张高度需大于「上留白 + 行距 + 下留白」。")
        self.label_layout_tip.setObjectName("label_hint")
        self.label_layout_tip.setWordWrap(True)
        self.layout_layout.addWidget(self.label_layout_tip)
        self.layout_layout.addStretch(1)
        self.tabs.addTab(self.tab_layout, "排版")

        # ---------------------------- Tab 3: 风格 ----------------------------
        self.tab_style = QWidget()
        self.style_layout = QVBoxLayout(self.tab_style)
        self.style_layout.setContentsMargins(12, 12, 12, 12)
        self.style_layout.setSpacing(8)

        self.preset_row = QHBoxLayout()
        self.preset_row.setSpacing(8)
        self.label_style_preset = QLabel("扰动预设")
        self.combo_style_preset = QComboBox()
        self.preset_row.addWidget(self.label_style_preset)
        self.preset_row.addWidget(self.combo_style_preset, 1)
        self.style_layout.addLayout(self.preset_row)

        self.label_sigma_title = QLabel("扰动强度（0 表示完全工整，越大越随意）")
        self.label_sigma_title.setObjectName("label_section")
        self.style_layout.addWidget(self.label_sigma_title)

        self.sigma_grid = QGridLayout()
        self.sigma_grid.setHorizontalSpacing(10)
        self.sigma_grid.setVerticalSpacing(6)
        self.spin_line_spacing_sigma = _dspin(20.0, 0.1)
        self.spin_font_size_sigma = _dspin(20.0, 0.1)
        self.spin_word_spacing_sigma = _dspin(20.0, 0.1)
        self.spin_perturb_x_sigma = _dspin(20.0, 0.1)
        self.spin_perturb_y_sigma = _dspin(20.0, 0.1)
        self.spin_perturb_theta_sigma = _dspin(1.0, 0.01, 3)
        sigma_items = [
            ("行间距扰动", self.spin_line_spacing_sigma),
            ("字体大小扰动", self.spin_font_size_sigma),
            ("字间距扰动", self.spin_word_spacing_sigma),
            ("横向笔画扰动", self.spin_perturb_x_sigma),
            ("纵向笔画扰动", self.spin_perturb_y_sigma),
            ("旋转笔画扰动", self.spin_perturb_theta_sigma),
        ]
        for index, (text, widget) in enumerate(sigma_items):
            row, col = divmod(index, 2)
            cell = QVBoxLayout()
            cell.setSpacing(2)
            lab = QLabel(text)
            lab.setObjectName("label_hint")
            cell.addWidget(lab)
            cell.addWidget(widget)
            self.sigma_grid.addLayout(cell, row, col)
        self.style_layout.addLayout(self.sigma_grid)

        self.label_realism_title = QLabel("真人笔迹与清晰度（让字更像手写、更锐利）")
        self.label_realism_title.setObjectName("label_section")
        self.style_layout.addWidget(self.label_realism_title)

        self.realism_grid = QGridLayout()
        self.realism_grid.setHorizontalSpacing(10)
        self.realism_grid.setVerticalSpacing(6)
        self.spin_slant = _dspin(0.5, 0.01, 2, minimum=-0.5)
        self.spin_slant.setToolTip("整体字迹倾斜度：0 为直立，正数向右倾斜")
        self.spin_baseline_sigma = _dspin(20.0, 0.1, 2)
        self.spin_baseline_sigma.setToolTip("每行整体的上下基线漂移，贴近真人手写行不完全平直")
        self.spin_line_theta_sigma = _dspin(0.05, 0.001, 3)
        self.spin_line_theta_sigma.setToolTip("整行轻微倾斜角度的随机波动")
        self.spin_ink_variation = _dspin(0.45, 0.01, 2)
        self.spin_ink_variation.setToolTip("每个字墨水深浅的变化，模拟运笔轻重")
        self.spin_ink_weight = _dspin(3.0, 0.05, 2)
        self.spin_ink_weight.setToolTip("笔画加粗程度，让细笔画字体更有手写笔触感")
        self.spin_clarity = _dspin(2.0, 0.05, 2)
        self.spin_clarity.setToolTip("笔迹锐化清晰度增强，避免低倍率导出发虚")
        realism_items = [
            ("字迹倾斜", self.spin_slant),
            ("基线漂移", self.spin_baseline_sigma),
            ("行倾角", self.spin_line_theta_sigma),
            ("墨色变化", self.spin_ink_variation),
            ("笔触加粗", self.spin_ink_weight),
            ("清晰增强", self.spin_clarity),
        ]
        for index, (text, widget) in enumerate(realism_items):
            row, col = divmod(index, 2)
            cell = QVBoxLayout()
            cell.setSpacing(2)
            lab = QLabel(text)
            lab.setObjectName("label_hint")
            cell.addWidget(lab)
            cell.addWidget(widget)
            self.realism_grid.addLayout(cell, row, col)
        self.style_layout.addLayout(self.realism_grid)

        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setStyleSheet("color: #e5e7eb;")
        self.style_layout.addWidget(line)

        self.color_form = QFormLayout()
        self.color_form.setHorizontalSpacing(14)
        self.color_form.setVerticalSpacing(8)
        self.color_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.combo_char_color = QComboBox()
        self.combo_background_color = QComboBox()
        self.combo_background_style = QComboBox()
        self.color_form.addRow("字体颜色", self.combo_char_color)
        self.color_form.addRow("背景颜色", self.combo_background_color)
        self.color_form.addRow("背景样式", self.combo_background_style)
        self.style_layout.addLayout(self.color_form)

        self.seed_layout = QHBoxLayout()
        self.seed_layout.setSpacing(8)
        self.label_seed = QLabel("随机种子")
        self.lineEdit_seed = QLineEdit()
        self.lineEdit_seed.setPlaceholderText("留空 = 自动随机")
        self.lineEdit_seed.setToolTip("填写整数后，同一组参数可生成完全相同的排版结果")
        self.pushButton_reroll = QPushButton("🎲 换一种排版")
        self.pushButton_reroll.setToolTip("使用新的随机种子重新排列笔画")
        self.seed_layout.addWidget(self.label_seed)
        self.seed_layout.addWidget(self.lineEdit_seed, 1)
        self.seed_layout.addWidget(self.pushButton_reroll)
        self.style_layout.addLayout(self.seed_layout)
        self.style_layout.addStretch(1)
        style_scroll = QScrollArea()
        style_scroll.setObjectName("style_scroll")
        style_scroll.setWidgetResizable(True)
        style_scroll.setFrameShape(QFrame.Shape.NoFrame)
        style_scroll.setWidget(self.tab_style)
        self.tabs.addTab(style_scroll, "风格")

        # ---------------------------- Tab 4: 导出 ----------------------------
        self.tab_export = QWidget()
        self.export_layout = QVBoxLayout(self.tab_export)
        self.export_layout.setContentsMargins(12, 12, 12, 12)
        self.export_layout.setSpacing(10)

        self.export_form = QFormLayout()
        self.export_form.setHorizontalSpacing(14)
        self.export_form.setVerticalSpacing(10)
        self.export_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.combo_resolution = QComboBox()
        self.combo_resolution.setToolTip("倍率越高越清晰，渲染也越慢；预览始终使用低倍率以保证流畅")
        self.export_form.addRow("渲染精度", self.combo_resolution)

        self.formats_layout = QHBoxLayout()
        self.formats_layout.setSpacing(12)
        self.checkBox_png = QCheckBox("PNG 分页图片")
        self.checkBox_png.setChecked(True)
        self.checkBox_pdf = QCheckBox("PDF 多页文档")
        self.checkBox_long = QCheckBox("长图（纵向拼接）")
        self.formats_layout.addWidget(self.checkBox_png)
        self.formats_layout.addWidget(self.checkBox_pdf)
        self.formats_layout.addWidget(self.checkBox_long)
        self.formats_layout.addStretch(1)
        self.export_form.addRow("导出格式", self.formats_layout)
        self.export_layout.addLayout(self.export_form)

        self.output_layout = QHBoxLayout()
        self.output_layout.setSpacing(8)
        self.label_output_dir = QLabel("outputs")
        self.label_output_dir.setObjectName("label_hint")
        self.label_output_dir.setWordWrap(True)
        self.pushButton_choose_output = QPushButton("更改目录")
        self.pushButton_open_output = QPushButton("打开目录")
        self.output_layout.addWidget(QLabel("输出目录"))
        self.output_layout.addWidget(self.label_output_dir, 1)
        self.output_layout.addWidget(self.pushButton_choose_output)
        self.output_layout.addWidget(self.pushButton_open_output)
        self.export_layout.addLayout(self.output_layout)

        self.pushButton_export = QPushButton("✨ 生成手写稿")
        self.pushButton_export.setObjectName("pushButton_export")
        self.pushButton_export.setMinimumHeight(44)
        self.pushButton_export.setToolTip("按当前参数渲染并导出（Ctrl+E）")
        self.export_layout.addWidget(self.pushButton_export)

        self.export_layout.addStretch(1)
        self.tabs.addTab(self.tab_export, "导出")

        # ---------------------------- Tab 5: AI ----------------------------
        self.tab_ai = QWidget()
        self.ai_layout = QVBoxLayout(self.tab_ai)
        self.ai_layout.setContentsMargins(12, 12, 12, 12)
        self.ai_layout.setSpacing(8)

        self.label_ai_hint = QLabel(
            "连接 OpenAI 兼容接口（DeepSeek 优先 / 通义千问 / 智谱 / Kimi / OpenAI / Ollama 等），"
            "用自然语言让 AI 直接改写正文、排版、填写文档文字框并导出。"
        )
        self.label_ai_hint.setObjectName("label_hint")
        self.label_ai_hint.setWordWrap(True)
        self.ai_layout.addWidget(self.label_ai_hint)

        self.ai_form = QFormLayout()
        self.ai_form.setHorizontalSpacing(10)
        self.ai_form.setVerticalSpacing(7)
        self.ai_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.combo_ai_provider = QComboBox()
        self.ai_form.addRow("服务商", self.combo_ai_provider)

        self.lineEdit_ai_base_url = QLineEdit()
        self.lineEdit_ai_base_url.setPlaceholderText("https://api.deepseek.com/v1")
        self.lineEdit_ai_base_url.setToolTip("OpenAI 兼容接口的 Base URL（通常以 /v1 结尾）")
        self.ai_form.addRow("API 地址", self.lineEdit_ai_base_url)

        self.lineEdit_ai_key = QLineEdit()
        self.lineEdit_ai_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.lineEdit_ai_key.setPlaceholderText("留空则读取环境变量或项目 .env")
        self.lineEdit_ai_key.setToolTip("API Key 仅保存在内存中，不写入配置文件与日志")
        self.ai_form.addRow("API Key", self.lineEdit_ai_key)

        self.combo_ai_model = QComboBox()
        self.combo_ai_model.setEditable(True)
        self.combo_ai_model.setToolTip("可直接输入服务商支持的任意模型名称")
        self.ai_form.addRow("模型", self.combo_ai_model)
        self.ai_layout.addLayout(self.ai_form)

        self.textBrowser_ai_log = QTextBrowser()
        self.textBrowser_ai_log.setObjectName("textBrowser_ai_log")
        self.textBrowser_ai_log.setOpenExternalLinks(False)
        self.textBrowser_ai_log.setPlaceholderText("AI 对话与操作记录会显示在这里…")
        self.textBrowser_ai_log.setMinimumHeight(90)
        self.ai_layout.addWidget(self.textBrowser_ai_log, 1)

        self.textEdit_ai_prompt = QPlainTextEdit()
        self.textEdit_ai_prompt.setPlaceholderText(
            "例如：把正文改写成更口语化的三段；用 A4 横线稿纸、蓝黑墨水、工整一点，导出 PDF"
        )
        self.textEdit_ai_prompt.setFixedHeight(52)
        self.ai_layout.addWidget(self.textEdit_ai_prompt)

        self.ai_button_layout = QHBoxLayout()
        self.ai_button_layout.setSpacing(8)
        self.label_ai_key_tip = QLabel("")
        self.label_ai_key_tip.setObjectName("label_hint")
        self.pushButton_ai_clear = QPushButton("清空对话")
        self.pushButton_ai_send = QPushButton("发送  Ctrl+Enter")
        self.pushButton_ai_send.setObjectName("pushButton_ai_send")
        self.ai_button_layout.addWidget(self.label_ai_key_tip, 1)
        self.ai_button_layout.addWidget(self.pushButton_ai_clear)
        self.ai_button_layout.addWidget(self.pushButton_ai_send)
        self.ai_layout.addLayout(self.ai_button_layout)
        self.tabs.addTab(self.tab_ai, "AI")

        # ---------------------------- 配置栏 ----------------------------
        self.config_layout = QHBoxLayout()
        self.config_layout.setSpacing(8)
        self.label_current_config = QLabel("当前配置：默认")
        self.label_current_config.setObjectName("label_current_config")
        self.label_current_config.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.pushButton_load_config = QPushButton("加载配置")
        self.pushButton_save_config = QPushButton("保存配置")
        self.config_layout.addWidget(self.label_current_config, 1)
        self.config_layout.addWidget(self.pushButton_load_config)
        self.config_layout.addWidget(self.pushButton_save_config)
        self.handwrite_page_layout.addLayout(self.config_layout)
        self.panel_stack.addWidget(self.handwrite_page)

        # ===================== 面板页 2：文档填充模式 =====================
        self.document_page = QWidget()
        self.doc_panel_layout = QVBoxLayout(self.document_page)
        self.doc_panel_layout.setContentsMargins(0, 0, 0, 0)
        self.doc_panel_layout.setSpacing(6)

        self.doc_import_row = QHBoxLayout()
        self.doc_import_row.setSpacing(8)
        self.pushButton_import_doc = QPushButton("📄 导入 PDF / Word")
        self.pushButton_import_doc.setObjectName("pushButton_import_doc")
        self.pushButton_import_doc.setToolTip("支持 .pdf 与 .docx 文件，也可以直接把文件拖进窗口")
        self.label_doc_name = QLabel("尚未导入文档")
        self.label_doc_name.setObjectName("label_doc_name")
        self.label_doc_name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.label_doc_pages = QLabel("0 页")
        self.label_doc_pages.setObjectName("label_doc_pages")
        self.doc_import_row.addWidget(self.pushButton_import_doc)
        self.doc_import_row.addWidget(self.label_doc_name, 1)
        self.doc_import_row.addWidget(self.label_doc_pages)
        self.doc_panel_layout.addLayout(self.doc_import_row)

        self.label_doc_tip = QLabel(
            "在左侧页面上按住鼠标拖拽即可框选文字区域（可创建多个文字框）；"
            "拖动框移动位置，拖右下角橙色手柄缩放，Delete 删除，双击开始输入。"
        )
        self.label_doc_tip.setObjectName("label_doc_tip")
        self.label_doc_tip.setWordWrap(True)
        self.doc_panel_layout.addWidget(self.label_doc_tip)

        self.doc_list_header = QHBoxLayout()
        self.doc_list_header.setSpacing(6)
        self.label_doc_boxes_title = QLabel("文字框列表")
        self.label_doc_boxes_title.setObjectName("label_section")
        self.label_doc_box_count = QLabel("共 0 个")
        self.label_doc_box_count.setObjectName("label_doc_box_count")
        self.pushButton_box_duplicate = QPushButton("复制")
        self.pushButton_box_duplicate.setToolTip("复制选中的文字框（位置略微偏移）")
        self.pushButton_box_reroll = QPushButton("换笔迹")
        self.pushButton_box_reroll.setToolTip("给选中的文字框换一个随机种子，得到不同的手写笔迹")
        self.pushButton_box_delete = QPushButton("删除")
        self.pushButton_box_delete.setObjectName("pushButton_box_delete")
        self.pushButton_box_delete.setToolTip("删除选中的文字框（也可以在画布上按 Delete）")
        self.doc_list_header.addWidget(self.label_doc_boxes_title)
        self.doc_list_header.addWidget(self.label_doc_box_count)
        self.doc_list_header.addStretch(1)
        self.doc_list_header.addWidget(self.pushButton_box_duplicate)
        self.doc_list_header.addWidget(self.pushButton_box_reroll)
        self.doc_list_header.addWidget(self.pushButton_box_delete)
        self.doc_panel_layout.addLayout(self.doc_list_header)

        self.listWidget_boxes = QListWidget()
        self.listWidget_boxes.setObjectName("listWidget_boxes")
        self.listWidget_boxes.setFixedHeight(76)
        self.listWidget_boxes.setToolTip("点击切换文字框；选中后可拖动画布上的框调整位置")
        self.doc_panel_layout.addWidget(self.listWidget_boxes)

        self.box_editor_frame = QFrame()
        self.box_editor_frame.setObjectName("box_editor_frame")
        self.box_editor_layout = QVBoxLayout(self.box_editor_frame)
        self.box_editor_layout.setContentsMargins(10, 6, 10, 6)
        self.box_editor_layout.setSpacing(5)

        self.label_box_editor_title = QLabel("文字框内容（选中文字框后在此输入）")
        self.label_box_editor_title.setObjectName("label_hint")
        self.box_editor_layout.addWidget(self.label_box_editor_title)

        self.textEdit_box_text = QPlainTextEdit()
        self.textEdit_box_text.setPlaceholderText("先在左侧页面上拖拽框选一个文字框，然后在这里输入要手写的内容…")
        self.textEdit_box_text.setMinimumHeight(60)
        self.textEdit_box_text.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.box_editor_layout.addWidget(self.textEdit_box_text, 1)

        self.box_form = QFormLayout()
        self.box_form.setHorizontalSpacing(10)
        self.box_form.setVerticalSpacing(4)
        self.box_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self.combo_box_font = QComboBox()
        self.combo_box_font.setToolTip("该文字框使用的手写字体")
        self.box_form.addRow("字体", self.combo_box_font)

        self.box_size_layout = QHBoxLayout()
        self.box_size_layout.setSpacing(6)
        self.spin_box_font_size = _spin(6, 200, " px")
        self.spin_box_line_spacing = _spin(6, 400, " px")
        self.box_size_layout.addWidget(self.spin_box_font_size)
        self.box_size_layout.addWidget(QLabel("行距"))
        self.box_size_layout.addWidget(self.spin_box_line_spacing)
        self.box_form.addRow("字号", self.box_size_layout)

        self.box_align_layout = QHBoxLayout()
        self.box_align_layout.setSpacing(6)
        self.combo_box_align = QComboBox()
        self.spin_box_indent = _spin(0, 8, " 字")
        self.box_align_layout.addWidget(self.combo_box_align, 1)
        self.box_align_layout.addWidget(QLabel("缩进"))
        self.box_align_layout.addWidget(self.spin_box_indent)
        self.box_form.addRow("对齐", self.box_align_layout)

        self.box_color_layout = QHBoxLayout()
        self.box_color_layout.setSpacing(8)
        self.combo_box_color = QComboBox()
        self.checkBox_box_autofit = QCheckBox("自动缩放适配")
        self.checkBox_box_autofit.setChecked(True)
        self.checkBox_box_autofit.setToolTip("勾选后：文字超出文字框时自动缩小字号直至完整放入")
        self.box_color_layout.addWidget(self.combo_box_color, 1)
        self.box_color_layout.addWidget(self.checkBox_box_autofit)
        self.box_form.addRow("墨水", self.box_color_layout)
        self.box_editor_layout.addLayout(self.box_form)
        self.doc_panel_layout.addWidget(self.box_editor_frame)

        self.doc_export_row = QHBoxLayout()
        self.doc_export_row.setSpacing(8)
        self.label_doc_scale = QLabel("导出精度")
        self.combo_doc_scale = QComboBox()
        self.combo_doc_scale.setToolTip("导出时页面的渲染倍率：越高越清晰，文件也越大")
        self.checkBox_doc_png = QCheckBox("PNG")
        self.checkBox_doc_png.setChecked(True)
        self.checkBox_doc_pdf = QCheckBox("PDF")
        self.checkBox_doc_pdf.setChecked(True)
        self.doc_export_row.addWidget(self.label_doc_scale)
        self.doc_export_row.addWidget(self.combo_doc_scale, 1)
        self.doc_export_row.addWidget(self.checkBox_doc_png)
        self.doc_export_row.addWidget(self.checkBox_doc_pdf)
        self.doc_panel_layout.addLayout(self.doc_export_row)

        self.doc_boxes_io_row = QHBoxLayout()
        self.doc_boxes_io_row.setSpacing(8)
        self.pushButton_doc_load_boxes = QPushButton("📥 加载文字框配置")
        self.pushButton_doc_load_boxes.setToolTip("从 JSON 文件加载文字框（例如 examples/shanxi_kaiti_boxes.json 模板示例）")
        self.pushButton_doc_save_boxes = QPushButton("💾 保存文字框配置")
        self.pushButton_doc_save_boxes.setToolTip("把当前全部文字框与文字保存为 JSON，方便下次复用或分享")
        self.doc_boxes_io_row.addWidget(self.pushButton_doc_load_boxes)
        self.doc_boxes_io_row.addWidget(self.pushButton_doc_save_boxes)
        self.doc_panel_layout.addLayout(self.doc_boxes_io_row)

        self.doc_export_button_row = QHBoxLayout()
        self.doc_export_button_row.setSpacing(8)
        self.pushButton_doc_export = QPushButton("🖋 导出手写文档")
        self.pushButton_doc_export.setObjectName("pushButton_doc_export")
        self.pushButton_doc_export.setMinimumHeight(34)
        self.pushButton_doc_export.setToolTip("把全部文字框的手写笔迹合成回文档页面并导出")
        self.pushButton_doc_open = QPushButton("打开目录")
        self.doc_export_button_row.addWidget(self.pushButton_doc_export, 1)
        self.doc_export_button_row.addWidget(self.pushButton_doc_open)
        self.doc_panel_layout.addLayout(self.doc_export_button_row)
        self.doc_panel_layout.addStretch(0)

        self.panel_stack.addWidget(self.document_page)

        # ---------------------------- 共享状态栏 ----------------------------
        self.label_main_status = QLabel("就绪")
        self.label_main_status.setObjectName("label_main_status")
        self.label_main_status.setProperty("kind", "info")
        self.label_main_status.setWordWrap(True)
        self.Info.addWidget(self.label_main_status)

        self.body_layout.addWidget(self.panel, 0)
        Form.setTabOrder(self.textEdit_main, self.spin_paragraph_indent)
        Form.setTabOrder(self.spin_paragraph_indent, self.combo_paper_preset)
        Form.setTabOrder(self.combo_paper_preset, self.spin_width)
        self.retranslateUi(Form)

    def retranslateUi(self, Form: QDialog):
        Form.setWindowTitle("HandWrite Studio · 手写与文档填充工作台 v2.2")