# -*- coding: utf-8 -*-
"""HandWrite Generator 2.0 主界面（PySide6，纯代码构建，无需 Qt Designer）。"""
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
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QTabWidget,
    QTextBrowser,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

STYLE_SHEET = """
QDialog {
    background: #f3f5fa;
    font-family: "Microsoft YaHei UI", "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", sans-serif;
    font-size: 13px;
    color: #1f2937;
}
QLabel#label_app_title { font-size: 20px; font-weight: 700; color: #111827; }
QLabel#label_app_subtitle { color: #6b7280; font-size: 12px; }
QLabel#label_section { color: #4b5563; font-weight: 600; }
QLabel#label_hint { color: #9ca3af; font-size: 12px; }
QGraphicsView#img_preview {
    border: 1px solid #dfe4ee;
    border-radius: 12px;
    background: #e8ecf4;
}
QTabWidget::pane {
    border: 1px solid #e2e7f0;
    border-radius: 10px;
    background: #ffffff;
    top: -1px;
}
QTabBar::tab {
    padding: 7px 16px;
    margin-right: 4px;
    border: 1px solid transparent;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    color: #6b7280;
    background: transparent;
}
QTabBar::tab:selected {
    color: #2453e6;
    font-weight: 700;
    background: #ffffff;
    border-color: #e2e7f0;
    border-bottom-color: #ffffff;
}
QTabBar::tab:hover:!selected { color: #2453e6; }
QPlainTextEdit, QTextBrowser, QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {
    border: 1px solid #d3dae6;
    border-radius: 6px;
    padding: 4px 8px;
    background: #ffffff;
    selection-background-color: #c7d7ff;
    min-height: 22px;
}
QPlainTextEdit:focus, QTextBrowser:focus, QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {
    border: 1px solid #4b7bff;
}
QTextBrowser#textBrowser_ai_log {
    background: #fbfcff;
    font-size: 12px;
}
QPushButton#pushButton_ai_send {
    background: #2453e6;
    color: #ffffff;
    border: none;
    border-radius: 7px;
    padding: 7px 16px;
    font-weight: 700;
}
QPushButton#pushButton_ai_send:hover { background: #1a44cc; color: #ffffff; }
QPushButton#pushButton_ai_send:disabled { background: #a8b9f0; }
QComboBox::drop-down { border: none; width: 22px; }
QComboBox QAbstractItemView {
    border: 1px solid #d3dae6;
    background: #ffffff;
    selection-background-color: #e5edff;
    selection-color: #1f2937;
    outline: 0;
}
QPushButton {
    background: #ffffff;
    border: 1px solid #d3dae6;
    border-radius: 7px;
    padding: 6px 12px;
    color: #1f2937;
}
QPushButton:hover { border-color: #4b7bff; color: #2453e6; }
QPushButton:pressed { background: #eef3ff; }
QPushButton:disabled { color: #a3aab8; background: #f3f5f9; }
QPushButton#pushButton_export {
    background: #2453e6;
    color: #ffffff;
    border: none;
    border-radius: 9px;
    padding: 11px 16px;
    font-size: 15px;
    font-weight: 700;
}
QPushButton#pushButton_export:hover { background: #1a44cc; color: #ffffff; }
QPushButton#pushButton_export:pressed { background: #163aa8; }
QPushButton#pushButton_export:disabled { background: #a8b9f0; }
QPushButton#pushButton_prev, QPushButton#pushButton_next { padding: 4px 10px; }
QFrame#frame_nav {
    background: #ffffff;
    border: 1px solid #e2e7f0;
    border-radius: 10px;
}
QLabel#label_main_status {
    padding: 7px 10px;
    border-radius: 7px;
    background: #eef2fb;
    color: #44506b;
}
QLabel#label_main_status[kind="error"] { background: #fdecec; color: #b42318; }
QLabel#label_main_status[kind="success"] { background: #e8f7ee; color: #166534; }
QLabel#label_main_status[kind="busy"] { background: #fff7e6; color: #92400e; }
QLabel#label_current_config { color: #6b7280; }
"""


def _spin(minimum: int, maximum: int, suffix: str = "", step: int = 1) -> QSpinBox:
    box = QSpinBox()
    box.setRange(minimum, maximum)
    box.setSingleStep(step)
    if suffix:
        box.setSuffix(suffix)
    return box


def _dspin(maximum: float, step: float, decimals: int = 2) -> QDoubleSpinBox:
    box = QDoubleSpinBox()
    box.setRange(0.0, maximum)
    box.setDecimals(decimals)
    box.setSingleStep(step)
    return box


class Ui_Form(object):
    """构建界面并暴露所有控件属性（沿用原 Ui_Form 命名习惯）。"""

    def setupUi(self, Form: QDialog):
        Form.setObjectName("Form")
        Form.setWindowTitle("HandWrite Generator · 手写生成器")
        Form.resize(1220, 780)
        Form.setMinimumSize(1040, 680)
        Form.setStyleSheet(STYLE_SHEET)

        self.root_layout = QHBoxLayout(Form)
        self.root_layout.setContentsMargins(16, 14, 16, 14)
        self.root_layout.setSpacing(16)

        # ============================ 左侧：预览区 ============================
        self.left_layout = QVBoxLayout()
        self.left_layout.setSpacing(10)
        self.left_layout.setContentsMargins(0, 0, 0, 0)

        self.label_app_title = QLabel("HandWrite Generator")
        self.label_app_title.setObjectName("label_app_title")
        self.label_app_subtitle = QLabel("手写体生成器 · 多页预览、PDF / 长图导出、随机种子复现与 AI 自然语言操作")
        self.label_app_subtitle.setObjectName("label_app_subtitle")
        self.left_layout.addWidget(self.label_app_title)
        self.left_layout.addWidget(self.label_app_subtitle)

        self.img_preview = QGraphicsView()
        self.img_preview.setObjectName("img_preview")
        self.img_preview.setRenderHints(
            QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
        )
        self.img_preview.setMinimumHeight(420)
        self.img_preview.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.left_layout.addWidget(self.img_preview, 1)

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
        self.nav_layout.addWidget(self.label_preview_info)
        self.left_layout.addWidget(self.frame_nav)

        self.root_layout.addLayout(self.left_layout, 1)

        # ============================ 右侧：设置面板 ============================
        self.panel = QWidget()
        self.panel.setFixedWidth(440)
        self.Info = QVBoxLayout(self.panel)
        self.Info.setSpacing(10)
        self.Info.setContentsMargins(0, 0, 0, 0)

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.Info.addWidget(self.tabs, 1)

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
        self.tabs.addTab(self.tab_style, "风格")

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

        self.pushButton_export = QPushButton("导出")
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
            "连接 OpenAI 兼容接口（DeepSeek / 通义千问 / 智谱 / Kimi / OpenAI / Ollama 等），"
            "用自然语言让 AI 直接改写正文、设置排版参数并导出。"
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
        self.lineEdit_ai_key.setPlaceholderText("留空则读取环境变量")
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
        self.textBrowser_ai_log.setMinimumHeight(150)
        self.ai_layout.addWidget(self.textBrowser_ai_log, 1)

        self.textEdit_ai_prompt = QPlainTextEdit()
        self.textEdit_ai_prompt.setPlaceholderText(
            "例如：把正文改写成更口语化的三段；用 A4 横线稿纸、蓝黑墨水、工整一点，导出 PDF"
        )
        self.textEdit_ai_prompt.setFixedHeight(64)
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
        self.Info.addLayout(self.config_layout)

        self.label_main_status = QLabel("就绪")
        self.label_main_status.setObjectName("label_main_status")
        self.label_main_status.setProperty("kind", "info")
        self.label_main_status.setWordWrap(True)
        self.Info.addWidget(self.label_main_status)

        self.root_layout.addWidget(self.panel, 0)
        Form.setTabOrder(self.textEdit_main, self.spin_paragraph_indent)
        Form.setTabOrder(self.spin_paragraph_indent, self.combo_paper_preset)
        Form.setTabOrder(self.combo_paper_preset, self.spin_width)
        self.retranslateUi(Form)

    def retranslateUi(self, Form: QDialog):
        Form.setWindowTitle("HandWrite Generator · 手写生成器 v2.1")