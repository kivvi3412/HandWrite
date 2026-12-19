# -*- coding: utf-8 -*-
"""HandWrite Generator 2.0 图形界面入口。

用法：
    python main.py            启动图形界面
    python main.py --cli ...  使用命令行模式（详见 cli.py）
"""
from __future__ import annotations

import html
import os
import sys
import time
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QEventLoop, QPointF, QThread, QTimer, QUrl, Qt, Signal
from PySide6.QtGui import QDesktopServices, QIcon, QImage, QKeySequence, QPixmap, QShortcut, QTextCursor
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QGraphicsPixmapItem, QGraphicsScene, QMessageBox

from QT_GUI.qt_gui import Ui_Form
from ai_client import AIClient, AIError, PROVIDERS, api_key_source, get_provider, resolve_api_key, run_agent_loop
from config import Config
from core import DEFAULT_PARAMS, handwrite_generator, validate_params
from document import DocumentError, DocumentProject, PREVIEW_SCALE, fit_box_font, render_box, resolve_font_path
from tools import APP_VERSION, BasicTools, app_root, resource_path

DEFAULT_TEXT = (
    "使用 PySide6 编写的手写字生成器，旨在完成一些无用的手写作业任务。\n"
    "本项目提供了丰富的参数设置，以满足您在生成手写字时的个性化需求。"
)


class ExportWorker(QThread):
    """后台导出线程：全倍率渲染耗时较长，避免阻塞界面。"""

    progress = Signal(int)
    succeeded = Signal(dict)
    failed = Signal(str)

    def __init__(self, params: dict, text: str, formats: list[str], output_root: str, seed, parent=None):
        super().__init__(parent)
        self.params = params
        self.text = text
        self.formats = formats
        self.output_root = output_root
        self.seed = seed

    def run(self):
        try:
            generator = handwrite_generator()
            generator.modify_template_params(**self.params)
            result = generator.export(
                self.text,
                formats=self.formats,
                output_root=self.output_root,
                seed=self.seed,
                progress=lambda page: self.progress.emit(page),
            )
            self.succeeded.emit(result)
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc))


class DocExportWorker(QThread):
    """文档合成导出线程：底图已在主线程预渲染并缓存，这里只做纯 PIL 的文字框合成与写文件。"""

    progress = Signal(int)
    succeeded = Signal(dict)
    failed = Signal(str)

    def __init__(self, project: DocumentProject, formats: list[str], scale: float, output_root: str,
                 style_params: dict, prefix: str = "document", parent=None):
        super().__init__(parent)
        self.project = project
        self.formats = formats
        self.scale = scale
        self.output_root = output_root
        self.style_params = style_params
        self.prefix = prefix

    def run(self):
        try:
            result = self.project.export(
                self.output_root,
                formats=self.formats,
                scale=self.scale,
                style_params=self.style_params,
                prefix=self.prefix,
                progress=lambda page: self.progress.emit(page),
            )
            self.succeeded.emit(result)
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc))


class DocLoadWorker(QThread):
    """后台解析并排版导入文档（PDF / Word），避免主线程卡死。"""

    progress = Signal(str)
    loaded = Signal(object)
    failed = Signal(str)

    def __init__(self, path: str, parent=None):
        super().__init__(parent)
        self.path = path

    def run(self):
        try:
            project = DocumentProject.load(self.path, progress=lambda msg: self.progress.emit(msg))
            self.loaded.emit(project)
        except DocumentError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(f"无法打开文档：{exc}")


class AIWorker(QThread):
    """后台执行 AI 请求与工具调用循环；工具实际执行通过阻塞信号交回主线程。"""

    tool_requested = Signal(object)
    log = Signal(str)
    succeeded = Signal(str)
    failed = Signal(str)

    def __init__(self, client: AIClient, model: str, history: list, prompt: str, parent=None):
        super().__init__(parent)
        self.client = client
        self.model = model
        self.history = history
        self.prompt = prompt
        self.new_history: list = history

    def run(self):
        import json as _json

        def execute(name: str, args: dict) -> dict:
            payload = {"name": name, "args": args, "result": None}
            self.tool_requested.emit(payload)  # 阻塞直到主线程处理完成
            result = payload.get("result")
            if not isinstance(result, dict):
                return {"ok": False, "error": "工具未返回结果"}
            return result

        def on_event(kind: str, name: str, args, result: dict):
            args_text = _json.dumps(args, ensure_ascii=False)
            if len(args_text) > 160:
                args_text = args_text[:157] + "…"
            if result.get("ok"):
                summary = "成功"
                if result.get("dir"):
                    summary = f"成功 → {result['dir']}"
                self.log.emit(f"🔧 {name}({args_text}) · {summary}")
            else:
                self.log.emit(f"🔧 {name}({args_text}) · 失败：{result.get('error', '未知错误')}")

        try:
            final, new_history = run_agent_loop(
                self.client, self.model, self.history, self.prompt, execute, on_event=on_event
            )
            self.new_history = new_history
            self.succeeded.emit(final)
        except AIError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(f"AI 处理异常：{exc}")


class Windows(QDialog, Ui_Form):
    def __init__(self):
        super().__init__()
        self.setupUi(self)
        self.basic_tools = BasicTools()
        self.engine = handwrite_generator()  # 提供默认参数
        self.preview_generator = handwrite_generator()  # 预览专用（自动降低倍率）
        self._preview_pixmaps: list[QPixmap] = []
        self._auto_seed = int(time.time_ns() % (2**31))
        self._loading = False
        self._worker: ExportWorker | None = None
        self._last_result: dict | None = None
        self._export_start = 0.0
        self._ai_worker: AIWorker | None = None
        self.ai_history: list[dict] = []
        self.ai_transcript: list[tuple[str, str]] = []
        self.output_root = str(app_root() / "outputs")

        # ---------- v2.2 文档填充模式状态 ----------
        self._mode = "handwrite"  # "handwrite" / "document"
        self.doc_project: DocumentProject | None = None
        self._doc_page_index = 0
        self._doc_selected_id: str | None = None
        self._doc_loading = False
        self._doc_pixmap: QPixmap | None = None
        self._doc_worker: DocExportWorker | None = None
        self._doc_load_worker: DocLoadWorker | None = None
        self._doc_load_path: str = ""
        self._doc_last_result: dict | None = None
        self._doc_drag_active = False
        self._doc_composite = None  # 当前页合成预览图（PIL Image）
        self._doc_box_warnings: dict = {}

        icon_file = resource_path("icon/icon.jpeg")
        if icon_file.is_file():
            self.setWindowIcon(QIcon(str(icon_file)))

        self.preview_timer = QTimer(self)
        self.preview_timer.setSingleShot(True)
        self.preview_timer.setInterval(400)
        self.preview_timer.timeout.connect(self.refresh_preview)

        self._doc_resize_timer = QTimer(self)
        self._doc_resize_timer.setSingleShot(True)
        self._doc_resize_timer.setInterval(90)
        self._doc_resize_timer.timeout.connect(self._display_doc_canvas)

        self._populate_widgets()
        self._connect_signals()
        self._update_output_label()
        self._update_char_count()
        self._schedule_preview(0)

    # ================================================================ 初始化
    def _populate_widgets(self):
        p = self.engine.template_params
        self._loading = True

        self.ttf_names, self.ttf_paths = BasicTools.get_ttf_file_path()
        self.combo_ttf.clear()
        self.combo_ttf.addItems(self.ttf_names)
        if self.ttf_paths:
            default_font = str(Path(p["default_font"])) if p["default_font"] else self.ttf_paths[0]
            for index, path in enumerate(self.ttf_paths):
                if Path(path) == Path(default_font):
                    self.combo_ttf.setCurrentIndex(index)
                    break

        self.combo_paper_preset.clear()
        self.combo_paper_preset.addItems(list(self.basic_tools.paper_preset_dict.keys()))
        self.combo_paper_preset.setCurrentText("默认 667x945")

        self.spin_width.setValue(int(p["default_paper_x"]))
        self.spin_height.setValue(int(p["default_paper_y"]))
        self.spin_font_size.setValue(int(p["default_font_size"]))
        self.spin_line_spacing.setValue(int(p["default_line_spacing"]))
        self.spin_word_spacing.setValue(int(p["default_word_spacing"]))
        self.spin_margin_top.setValue(int(p["default_top_margin"]))
        self.spin_margin_bottom.setValue(int(p["default_bottom_margin"]))
        self.spin_margin_left.setValue(int(p["default_left_margin"]))
        self.spin_margin_right.setValue(int(p["default_right_margin"]))
        self.spin_paragraph_indent.setValue(int(p["default_paragraph_indent"]))

        self.combo_style_preset.clear()
        self.combo_style_preset.addItems(list(self.basic_tools.style_preset_dict.keys()) + ["自定义"])
        self.combo_style_preset.setCurrentText("自然（默认）")
        self._apply_sigma_values(self.basic_tools.style_preset_dict["自然（默认）"])

        self.combo_char_color.clear()
        self.combo_char_color.addItems(list(self.basic_tools.font_color_dict.keys()))
        self.combo_char_color.setCurrentText("黑色")
        self.combo_background_color.clear()
        self.combo_background_color.addItems(list(self.basic_tools.background_color_dict.keys()))
        self.combo_background_color.setCurrentText("白色")
        self.combo_background_style.clear()
        self.combo_background_style.addItems(self.basic_tools.background_style_list)
        self.combo_background_style.setCurrentText("空白")

        self.combo_resolution.clear()
        self.combo_resolution.addItems(list(self.basic_tools.default_rate_dict.keys()))
        self.combo_resolution.setCurrentText("x4")

        # ---------- v2.2 真人笔迹参数 ----------
        self.spin_slant.setValue(float(p.get("default_slant", 0.10)))
        self.spin_baseline_sigma.setValue(float(p.get("default_baseline_sigma", 1.5)))
        self.spin_line_theta_sigma.setValue(float(p.get("default_line_theta_sigma", 0.004)))
        self.spin_ink_variation.setValue(float(p.get("default_ink_variation", 0.08)))
        self.spin_ink_weight.setValue(float(p.get("default_ink_weight", 0.15)))
        self.spin_clarity.setValue(float(p.get("default_clarity", 1.0)))

        # ---------- v2.2 文档填充面板控件 ----------
        self.combo_box_font.clear()
        self.combo_box_font.addItems(self.ttf_names)
        self.combo_box_align.clear()
        self.combo_box_align.addItems(["左对齐", "居中", "右对齐"])
        self.combo_box_color.clear()
        self.combo_box_color.addItems(list(self.basic_tools.font_color_dict.keys()))
        self.combo_box_color.setCurrentText("蓝黑")
        self.spin_box_font_size.setValue(20)
        self.spin_box_line_spacing.setValue(30)
        self.spin_box_indent.setValue(2)
        self.checkBox_box_autofit.setChecked(True)
        self.combo_doc_scale.clear()
        self.combo_doc_scale.addItem("x1.5 清晰", 1.5)
        self.combo_doc_scale.addItem("x2 高清（推荐）", 2.0)
        self.combo_doc_scale.addItem("x3 超清", 3.0)
        self.combo_doc_scale.setCurrentIndex(1)
        self.checkBox_doc_png.setChecked(True)
        self.checkBox_doc_pdf.setChecked(True)
        self._set_doc_controls_enabled(False)
        self.doc_view.clear_canvas()

        self.lineEdit_seed.setText("")
        self.textEdit_main.setPlainText(DEFAULT_TEXT)
        self.checkBox_png.setChecked(True)
        self.checkBox_pdf.setChecked(False)
        self.checkBox_long.setChecked(False)

        self.combo_ai_provider.clear()
        for provider in PROVIDERS:
            self.combo_ai_provider.addItem(provider.name, provider.id)
        self._apply_provider_defaults("deepseek")
        self._loading = False

    def _apply_provider_defaults(self, provider_id: str):
        provider = get_provider(provider_id)
        if provider is None:
            return
        self.lineEdit_ai_base_url.setText(provider.base_url)
        self.combo_ai_model.clear()
        self.combo_ai_model.addItems(provider.models)
        self.combo_ai_model.setCurrentText(provider.default_model)
        self.lineEdit_ai_key.clear()
        if provider.requires_key:
            if provider.env_key:
                self.lineEdit_ai_key.setPlaceholderText(f"留空则读取 .env / 环境变量 {provider.env_key}")
                source = api_key_source(provider)
                self.label_ai_key_tip.setText(f"已从{source}读取 API Key" if source else "")
            else:
                self.lineEdit_ai_key.setPlaceholderText("请输入 API Key")
                self.label_ai_key_tip.setText("")
        else:
            self.lineEdit_ai_key.setPlaceholderText("本地模型无需 API Key")
            self.label_ai_key_tip.setText("本地 Ollama（无需密钥）")

    def _connect_signals(self):
        # 内容
        self.textEdit_main.textChanged.connect(self._on_text_changed)
        self.spin_paragraph_indent.valueChanged.connect(self._schedule_preview)
        self.pushButton_import_text.clicked.connect(self.import_text)
        self.pushButton_clear_text.clicked.connect(self.clear_text)

        # 翻页
        self.page_number.currentIndexChanged.connect(self._show_current_page)
        self.pushButton_prev.clicked.connect(lambda: self._step_page(-1))
        self.pushButton_next.clicked.connect(lambda: self._step_page(1))

        # 排版
        self.combo_paper_preset.currentTextChanged.connect(self._on_paper_preset_changed)
        self.spin_width.valueChanged.connect(self._on_size_edited)
        self.spin_height.valueChanged.connect(self._on_size_edited)
        self.combo_ttf.currentIndexChanged.connect(self._schedule_preview)
        for widget in (
            self.spin_font_size,
            self.spin_line_spacing,
            self.spin_word_spacing,
            self.spin_margin_top,
            self.spin_margin_bottom,
            self.spin_margin_left,
            self.spin_margin_right,
        ):
            widget.valueChanged.connect(self._schedule_preview)

        # 风格
        self.combo_style_preset.currentTextChanged.connect(self._on_style_preset_changed)
        for widget in (
            self.spin_line_spacing_sigma,
            self.spin_font_size_sigma,
            self.spin_word_spacing_sigma,
            self.spin_perturb_x_sigma,
            self.spin_perturb_y_sigma,
            self.spin_perturb_theta_sigma,
        ):
            widget.valueChanged.connect(self._on_sigma_edited)
        for widget in (
            self.spin_slant,
            self.spin_baseline_sigma,
            self.spin_line_theta_sigma,
            self.spin_ink_variation,
            self.spin_ink_weight,
            self.spin_clarity,
        ):
            widget.valueChanged.connect(self._schedule_preview)
        self.combo_char_color.currentIndexChanged.connect(self._schedule_preview)
        self.combo_background_color.currentIndexChanged.connect(self._schedule_preview)
        self.combo_background_style.currentIndexChanged.connect(self._schedule_preview)
        self.lineEdit_seed.editingFinished.connect(self._on_seed_edited)
        self.pushButton_reroll.clicked.connect(self.reroll)

        # 导出
        self.combo_resolution.currentIndexChanged.connect(self._schedule_preview)
        self.pushButton_choose_output.clicked.connect(self.choose_output_dir)
        self.pushButton_open_output.clicked.connect(self.open_output_dir)
        self.pushButton_export.clicked.connect(self.export)

        # 配置
        self.pushButton_save_config.clicked.connect(self.save_config)
        self.pushButton_load_config.clicked.connect(self.load_config)

        # AI
        self.combo_ai_provider.currentIndexChanged.connect(self._on_ai_provider_changed)
        self.pushButton_ai_send.clicked.connect(self.ai_send)
        self.pushButton_ai_clear.clicked.connect(self.ai_clear)

        # 快捷键
        QShortcut(QKeySequence("Ctrl+E"), self, activated=self._export_current_mode)
        QShortcut(QKeySequence("Ctrl+S"), self, activated=self.save_config)
        QShortcut(QKeySequence("F5"), self, activated=self.refresh_preview)
        QShortcut(QKeySequence("Ctrl+Return"), self, activated=self.ai_send)
        QShortcut(QKeySequence("Ctrl+Enter"), self, activated=self.ai_send)
        QShortcut(QKeySequence("Ctrl+O"), self, activated=self._on_ctrl_o)

        # ---------- v2.2 模式切换 ----------
        self.pushButton_mode_handwrite.clicked.connect(lambda: self._switch_mode("handwrite"))
        self.pushButton_mode_document.clicked.connect(lambda: self._switch_mode("document"))

        # ---------- v2.2 文档填充 ----------
        self.pushButton_import_doc.clicked.connect(self.import_document)
        self.pushButton_box_delete.clicked.connect(self.delete_selected_box)
        self.pushButton_box_duplicate.clicked.connect(self.duplicate_selected_box)
        self.pushButton_box_reroll.clicked.connect(self.reroll_selected_box)
        self.pushButton_doc_export.clicked.connect(self.export_document)
        self.pushButton_doc_open.clicked.connect(self.open_document_output_dir)
        self.pushButton_doc_load_boxes.clicked.connect(self.load_boxes_json)
        self.pushButton_doc_save_boxes.clicked.connect(self.save_boxes_json)
        self.listWidget_boxes.currentRowChanged.connect(self._on_box_list_row_changed)
        self.textEdit_box_text.textChanged.connect(self._on_box_props_changed)
        self.combo_box_font.currentIndexChanged.connect(self._on_box_props_changed)
        self.combo_box_align.currentIndexChanged.connect(self._on_box_props_changed)
        self.combo_box_color.currentIndexChanged.connect(self._on_box_props_changed)
        self.spin_box_font_size.valueChanged.connect(self._on_box_props_changed)
        self.spin_box_line_spacing.valueChanged.connect(self._on_box_props_changed)
        self.spin_box_indent.valueChanged.connect(self._on_box_props_changed)
        self.checkBox_box_autofit.toggled.connect(self._on_box_props_changed)

        self.doc_view.boxCreated.connect(self._on_canvas_box_created)
        self.doc_view.boxSelected.connect(self._on_canvas_box_selected)
        self.doc_view.boxModified.connect(self._on_canvas_box_modified)
        self.doc_view.boxDeleteRequested.connect(self._on_canvas_box_delete)
        self.doc_view.boxDoubleClicked.connect(self._on_canvas_box_double_clicked)
        self.doc_view.selectionCleared.connect(self._on_canvas_selection_cleared)
        self.doc_view.zoomChanged.connect(self._on_doc_zoom_changed)
        self.pushButton_doc_zoom_out.clicked.connect(self.doc_view.zoom_out)
        self.pushButton_doc_zoom_in.clicked.connect(self.doc_view.zoom_in)
        self.pushButton_doc_zoom_fit.clicked.connect(self.doc_view.fit_to_window)

    # ================================================================ 通用
    def set_status(self, text: str, kind: str = "info"):
        self.label_main_status.setText(text)
        self.label_main_status.setProperty("kind", kind)
        self.label_main_status.style().unpolish(self.label_main_status)
        self.label_main_status.style().polish(self.label_main_status)

    def _schedule_preview(self, *args, delay: int = 400):
        if self._loading:
            return
        self.preview_timer.start(delay)

    def _update_char_count(self):
        text = self.textEdit_main.toPlainText()
        count = len("".join(text.split()))
        self.label_char_count.setText(f"字数：{count}")

    def _on_text_changed(self):
        self._update_char_count()
        self._schedule_preview()

    def _update_output_label(self):
        self.label_output_dir.setText(self._display_path(self.output_root))
        self.label_output_dir.setToolTip(self.output_root)

    @staticmethod
    def _display_path(path: str) -> str:
        return path if len(path) <= 42 else "…" + path[-41:]

    # ================================================================ 参数收集
    def collect_params(self) -> dict:
        params = dict(DEFAULT_PARAMS)
        params["default_paper_x"] = self.spin_width.value()
        params["default_paper_y"] = self.spin_height.value()
        index = self.combo_ttf.currentIndex()
        params["default_font"] = self.ttf_paths[index] if 0 <= index < len(self.ttf_paths) else ""
        params["default_font_size"] = self.spin_font_size.value()
        params["default_line_spacing"] = self.spin_line_spacing.value()
        params["default_word_spacing"] = self.spin_word_spacing.value()
        params["default_top_margin"] = self.spin_margin_top.value()
        params["default_bottom_margin"] = self.spin_margin_bottom.value()
        params["default_left_margin"] = self.spin_margin_left.value()
        params["default_right_margin"] = self.spin_margin_right.value()
        params["default_fill"] = tuple(self.basic_tools.font_color_dict[self.combo_char_color.currentText()])
        params["default_background"] = tuple(
            self.basic_tools.background_color_dict[self.combo_background_color.currentText()]
        )
        params["default_background_style"] = self.combo_background_style.currentText()
        params["rate"] = self.basic_tools.default_rate_dict[self.combo_resolution.currentText()]
        params["default_line_spacing_sigma"] = self.spin_line_spacing_sigma.value()
        params["default_font_size_sigma"] = self.spin_font_size_sigma.value()
        params["default_word_spacing_sigma"] = self.spin_word_spacing_sigma.value()
        params["default_perturb_x_sigma"] = self.spin_perturb_x_sigma.value()
        params["default_perturb_y_sigma"] = self.spin_perturb_y_sigma.value()
        params["default_perturb_theta_sigma"] = self.spin_perturb_theta_sigma.value()
        params["default_slant"] = self.spin_slant.value()
        params["default_baseline_sigma"] = self.spin_baseline_sigma.value()
        params["default_line_theta_sigma"] = self.spin_line_theta_sigma.value()
        params["default_ink_variation"] = self.spin_ink_variation.value()
        params["default_ink_weight"] = self.spin_ink_weight.value()
        params["default_clarity"] = self.spin_clarity.value()
        params["default_paragraph_indent"] = self.spin_paragraph_indent.value()
        seed_text = self.lineEdit_seed.text().strip()
        params["default_seed"] = int(seed_text) if seed_text.isdigit() else (seed_text or None)
        return params

    def _effective_seed(self):
        seed_text = self.lineEdit_seed.text().strip()
        if seed_text:
            return seed_text
        return self._auto_seed

    def _apply_sigma_values(self, values: dict):
        self.spin_line_spacing_sigma.setValue(float(values["line_spacing_sigma"]))
        self.spin_font_size_sigma.setValue(float(values["font_size_sigma"]))
        self.spin_word_spacing_sigma.setValue(float(values["word_spacing_sigma"]))
        self.spin_perturb_x_sigma.setValue(float(values["perturb_x_sigma"]))
        self.spin_perturb_y_sigma.setValue(float(values["perturb_y_sigma"]))
        self.spin_perturb_theta_sigma.setValue(float(values["perturb_theta_sigma"]))

    # ================================================================ 预设联动
    def _on_paper_preset_changed(self, name: str):
        if self._loading:
            return
        size = self.basic_tools.paper_preset_dict.get(name)
        if size:
            self._loading = True
            self.spin_width.setValue(int(size[0]))
            self.spin_height.setValue(int(size[1]))
            self._loading = False
            self._schedule_preview()

    def _on_size_edited(self, *args):
        if self._loading:
            return
        preset = self.basic_tools.paper_preset_dict.get(self.combo_paper_preset.currentText())
        if preset and tuple(preset) != (self.spin_width.value(), self.spin_height.value()):
            self._loading = True
            self.combo_paper_preset.setCurrentText("自定义")
            self._loading = False
        self._schedule_preview()

    def _on_style_preset_changed(self, name: str):
        if self._loading:
            return
        preset = self.basic_tools.style_preset_dict.get(name)
        if preset:
            self._loading = True
            self._apply_sigma_values(preset)
            self._loading = False
            self._schedule_preview()

    def _on_sigma_edited(self, *args):
        if self._loading:
            return
        current = self.combo_style_preset.currentText()
        preset = self.basic_tools.style_preset_dict.get(current)
        values = {
            "line_spacing_sigma": self.spin_line_spacing_sigma.value(),
            "font_size_sigma": self.spin_font_size_sigma.value(),
            "word_spacing_sigma": self.spin_word_spacing_sigma.value(),
            "perturb_x_sigma": self.spin_perturb_x_sigma.value(),
            "perturb_y_sigma": self.spin_perturb_y_sigma.value(),
            "perturb_theta_sigma": self.spin_perturb_theta_sigma.value(),
        }
        if preset is None or any(abs(values[k] - float(preset[k])) > 1e-9 for k in values):
            self._loading = True
            self.combo_style_preset.setCurrentText("自定义")
            self._loading = False
        self._schedule_preview()

    def _on_seed_edited(self):
        if self._loading:
            return
        text = self.lineEdit_seed.text().strip()
        if text and not (text.isdigit() or (text.startswith("-") and text[1:].isdigit())):
            self.set_status("随机种子必须是整数（留空表示每次自动随机）", "error")
            return
        self._schedule_preview()

    def reroll(self):
        """换一种排版：生成新的随机种子。"""
        new_seed = int(time.time_ns() % (2**31))
        if self.lineEdit_seed.text().strip():
            self.lineEdit_seed.setText(str(new_seed))
        else:
            self._auto_seed = new_seed
        self._schedule_preview(0)

    # ================================================================ 内容操作
    def import_text(self):
        path, _ = QFileDialog.getOpenFileName(self, "导入文本", "", "文本文件 (*.txt *.md);;所有文件 (*)")
        if not path:
            return
        try:
            raw = Path(path).read_bytes()
        except OSError as exc:
            self.set_status(f"读取文件失败：{exc}", "error")
            return
        text = None
        for encoding in ("utf-8-sig", "utf-8", "gb18030"):
            try:
                text = raw.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            text = raw.decode("utf-8", errors="replace")
            self.set_status(f"已导入 {Path(path).name}（编码无法识别，部分字符可能显示异常）", "info")
        else:
            self.set_status(f"已导入 {Path(path).name}", "info")
        self.textEdit_main.setPlainText(text)

    def clear_text(self):
        self.textEdit_main.clear()
        self.set_status("已清空文本", "info")

    # ================================================================ 预览
    @staticmethod
    def _pil_to_pixmap(image: Image.Image) -> QPixmap:
        if image.mode == "RGBA":
            canvas = Image.new("RGBA", image.size, (255, 255, 255, 255))
            canvas.alpha_composite(image)
            image = canvas.convert("RGB")
        elif image.mode != "RGB":
            image = image.convert("RGB")
        data = image.tobytes("raw", "RGB")
        qimage = QImage(data, image.width, image.height, image.width * 3, QImage.Format.Format_RGB888).copy()
        return QPixmap.fromImage(qimage)

    def _set_preview_pixmaps(self, pixmaps: list[QPixmap], preview_rate: int | None = None):
        self._preview_pixmaps = pixmaps
        self.page_number.blockSignals(True)
        self.page_number.clear()
        self.page_number.addItems([str(i + 1) for i in range(len(pixmaps))])
        self.page_number.setCurrentIndex(0)
        self.page_number.blockSignals(False)
        self.label_page_count.setText(f"共 {len(pixmaps)} 页")
        if preview_rate is not None:
            self.label_preview_info.setText(f"预览精度 x{preview_rate}")
        self._show_current_page(0)

    def _step_page(self, delta: int):
        if self._mode == "document":
            if self.doc_project is None:
                return
            index = self._doc_page_index + delta
            if 0 <= index < self.doc_project.page_count() and index != self._doc_page_index:
                self._doc_page_index = index
                self._sync_doc_nav()
                self.refresh_document_preview()
            return
        if not self._preview_pixmaps:
            return
        index = self.page_number.currentIndex() + delta
        if 0 <= index < len(self._preview_pixmaps):
            self.page_number.setCurrentIndex(index)

    def _show_current_page(self, index):
        if self._mode == "document":
            if self.doc_project is not None and 0 <= index < self.doc_project.page_count():
                if index != self._doc_page_index:
                    self._doc_page_index = index
                    self.refresh_document_preview()
                self._update_doc_nav_buttons()
            return
        if not self._preview_pixmaps or index < 0 or index >= len(self._preview_pixmaps):
            return
        source = self._preview_pixmaps[index]
        viewport = self.img_preview.viewport().size()
        max_w = max(viewport.width() - 24, 100)
        max_h = max(viewport.height() - 24, 100)
        pixmap = source.scaled(
            max_w, max_h, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
        )
        scene = QGraphicsScene(self)
        item = QGraphicsPixmapItem(pixmap)
        scene.addItem(item)
        scene.setSceneRect(0, 0, pixmap.width(), pixmap.height())
        self.img_preview.setScene(scene)
        self.img_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.img_preview.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.img_preview.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.img_preview.setDragMode(self.img_preview.DragMode.NoDrag)
        self.pushButton_prev.setEnabled(index > 0)
        self.pushButton_next.setEnabled(index < len(self._preview_pixmaps) - 1)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._mode == "document":
            if self._doc_composite is not None:
                self._doc_resize_timer.start()
            return
        if self._preview_pixmaps:
            self._show_current_page(self.page_number.currentIndex())

    def refresh_preview(self):
        if self._mode == "document":
            self.refresh_document_preview()
            return
        if self._worker is not None and self._worker.isRunning():
            return
        text = self.textEdit_main.toPlainText()
        if not text.strip():
            self._preview_pixmaps = []
            self.page_number.blockSignals(True)
            self.page_number.clear()
            self.page_number.blockSignals(False)
            self.label_page_count.setText("共 0 页")
            self.label_preview_info.setText("")
            self.img_preview.setScene(QGraphicsScene(self))
            self.set_status("请输入需要生成的文字内容", "info")
            return

        params = self.collect_params()
        preview_rate = min(int(params["rate"]), 2)
        preview_params = dict(params)
        preview_params["rate"] = preview_rate
        try:
            self.preview_generator.modify_template_params(**preview_params)
            images = self.preview_generator.render(text, seed=self._effective_seed())
        except ValueError as exc:
            self.set_status(str(exc), "error")
            return
        except Exception as exc:  # noqa: BLE001
            self.set_status(f"预览失败：{exc}", "error")
            return
        pixmaps = [self._pil_to_pixmap(image) for image in images]
        self._set_preview_pixmaps(pixmaps, preview_rate=preview_rate)
        self.set_status(
            f"预览已更新 · {len(images)} 页 · 字体「{self.combo_ttf.currentText()}」· 随机种子 {self.preview_generator.last_seed}",
            "info",
        )

    # ================================================================ v2.2 模式切换与文档填充
    def _on_ctrl_o(self):
        if self._mode == "document":
            self.import_document()
        else:
            self.import_text()

    def _export_current_mode(self):
        if self._mode == "document":
            self.export_document()
        else:
            self.export()

    def _switch_mode(self, mode: str):
        if mode not in ("handwrite", "document"):
            return
        self._mode = mode
        self.pushButton_mode_handwrite.setChecked(mode == "handwrite")
        self.pushButton_mode_document.setChecked(mode == "document")
        self.preview_stack.setCurrentIndex(0 if mode == "handwrite" else 1)
        self.panel_stack.setCurrentIndex(0 if mode == "handwrite" else 1)
        doc_mode = mode == "document"
        for widget in (
            self.pushButton_doc_zoom_out, self.label_doc_zoom,
            self.pushButton_doc_zoom_in, self.pushButton_doc_zoom_fit,
        ):
            widget.setVisible(doc_mode)
        if mode == "handwrite":
            if self._preview_pixmaps:
                self._show_current_page(self.page_number.currentIndex())
            return
        if self.doc_project is None:
            self.doc_view.clear_canvas()
            self._doc_composite = None
            self._sync_doc_nav_empty()
            self.set_status("请点击「📄 导入 PDF / Word」选择文件，或直接把 .pdf / .docx 文件拖进窗口", "info")
        else:
            self._refresh_box_list()
            self._sync_doc_nav()
            self.refresh_document_preview()

    def _set_doc_controls_enabled(self, enabled: bool):
        for widget in (
            self.listWidget_boxes,
            self.pushButton_box_delete,
            self.pushButton_box_duplicate,
            self.pushButton_box_reroll,
            self.pushButton_doc_load_boxes,
            self.pushButton_doc_save_boxes,
            self.checkBox_box_autofit,
            self.spin_box_font_size,
            self.spin_box_line_spacing,
            self.spin_box_indent,
            self.checkBox_doc_png,
            self.checkBox_doc_pdf,
            self.combo_doc_scale,
            self.pushButton_doc_export,
        ):
            widget.setEnabled(enabled)
        # 文字框编辑控件仅在选中文字框时启用
        has_selection = bool(enabled and self.doc_project is not None and self._doc_selected_id)
        for widget in (
            self.textEdit_box_text,
            self.combo_box_font,
            self.combo_box_align,
            self.combo_box_color,
        ):
            widget.setEnabled(has_selection)

    def _sync_doc_nav_empty(self):
        self.page_number.blockSignals(True)
        self.page_number.clear()
        self.page_number.blockSignals(False)
        self.label_page_count.setText("共 0 页")
        self.label_preview_info.setText("等待导入文档")
        self.pushButton_prev.setEnabled(False)
        self.pushButton_next.setEnabled(False)

    def _sync_doc_nav(self):
        project = self.doc_project
        if project is None:
            self._sync_doc_nav_empty()
            return
        count = project.page_count()
        self.page_number.blockSignals(True)
        self.page_number.clear()
        self.page_number.addItems([str(i + 1) for i in range(count)])
        if 0 <= self._doc_page_index < count:
            self.page_number.setCurrentIndex(self._doc_page_index)
        self.page_number.blockSignals(False)
        self.label_page_count.setText(f"共 {count} 页")
        self.label_preview_info.setText("文档模式 · 拖拽框选文字框")
        self._update_doc_nav_buttons()

    def _update_doc_nav_buttons(self):
        count = self.doc_project.page_count() if self.doc_project is not None else 0
        self.pushButton_prev.setEnabled(self._doc_page_index > 0)
        self.pushButton_next.setEnabled(self._doc_page_index < count - 1)

    def import_document(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "导入 PDF / Word 文档",
            "",
            "文档文件 (*.pdf *.docx *.doc);;PDF 文件 (*.pdf);;Word 文档 (*.docx);;所有文件 (*)",
        )
        if not path:
            return False
        return self.load_document_async(path)

    # ---------------------------------------------------------------- 后台打开文档
    def load_document_async(self, path: str) -> bool:
        """在后台线程解析/排版文档，GUI 保持可响应；完成后自动切到文档模式并刷新预览。"""
        if self._doc_load_worker is not None and self._doc_load_worker.isRunning():
            self.set_status("正在打开文档，请稍候…", "info")
            return False
        if self._doc_worker is not None and self._doc_worker.isRunning():
            self.set_status("正在导出手写文档，请稍候再导入新文件", "info")
            return False
        suffix = Path(path).suffix.lower()
        if not Path(path).is_file():
            self.set_status(f"导入失败：文件不存在：{path}", "error")
            return False
        if suffix == ".doc":
            self.set_status("导入失败：暂不支持旧版 .doc 格式，请先在 Word / WPS 中另存为 .docx 后再导入", "error")
            return False
        if suffix not in (".pdf", ".docx"):
            self.set_status(f"导入失败：不支持的文件类型：{suffix or '未知'}（仅支持 .pdf 和 .docx）", "error")
            return False
        self._doc_load_path = path
        worker = DocLoadWorker(path, self)
        worker.progress.connect(self._on_doc_load_progress)
        worker.loaded.connect(self._on_doc_loaded)
        worker.failed.connect(self._on_doc_load_failed)
        self._doc_load_worker = worker
        self.pushButton_import_doc.setEnabled(False)
        self.set_status(f"正在打开「{Path(path).name}」… 请稍候", "busy")
        worker.start()
        return True

    def _on_doc_load_progress(self, message: str):
        if self._doc_load_worker is not None and self._doc_load_worker.isRunning():
            self.set_status(message, "busy")

    def _on_doc_loaded(self, project):
        worker = self._doc_load_worker
        if worker is not None:
            worker.wait(2000)
        self._doc_load_worker = None
        self.pushButton_import_doc.setEnabled(True)
        self._apply_loaded_document(project)

    def _on_doc_load_failed(self, message: str):
        worker = self._doc_load_worker
        if worker is not None:
            worker.wait(2000)
        self._doc_load_worker = None
        self.pushButton_import_doc.setEnabled(True)
        self.set_status(f"导入失败：{message}", "error")

    def _apply_loaded_document(self, project: DocumentProject) -> bool:
        if self.doc_project is not None:
            self.doc_project.close()
        self.doc_project = project
        self._doc_page_index = 0
        self._doc_selected_id = None
        self._doc_composite = None
        self._doc_box_warnings = {}
        self._doc_last_result = None
        self.label_doc_name.setText(Path(project.path).name)
        self.label_doc_name.setToolTip(project.path)
        self.label_doc_pages.setText(f"{project.page_count()} 页")
        self._switch_mode("document")
        self._set_doc_controls_enabled(True)
        self._load_box_to_panel(None, reset_controls=True)
        self._refresh_box_list()
        self._sync_doc_nav()
        self._doc_loading = True
        try:
            self.combo_box_font.setCurrentIndex(max(0, self.combo_ttf.currentIndex()))
        finally:
            self._doc_loading = False
        self.refresh_document_preview()
        self.doc_view.fit_to_window()
        self.set_status(
            f"已导入「{Path(project.path).name}」· {project.page_count()} 页 · "
            f"在左侧页面上按住鼠标拖拽框选文字区域，可创建多个文字框",
            "success",
        )
        return True

    def load_document(self, path: str) -> bool:
        """同步打开文档（供测试或脚本调用；GUI 交互走 load_document_async）。"""
        if self._doc_worker is not None and self._doc_worker.isRunning():
            self.set_status("正在导出手写文档，请稍候再导入新文件", "info")
            return False
        try:
            project = DocumentProject.load(path)
        except DocumentError as exc:
            self.set_status(f"导入失败：{exc}", "error")
            return False
        except Exception as exc:  # noqa: BLE001
            self.set_status(f"导入失败：{exc}", "error")
            return False
        return self._apply_loaded_document(project)

    # ---------------------------------------------------------------- 文档预览渲染
    def refresh_document_preview(self):
        if self._mode != "document":
            return
        project = self.doc_project
        if project is None:
            self.doc_view.clear_canvas()
            self._doc_composite = None
            return
        if self._doc_page_index >= project.page_count():
            self._doc_page_index = max(0, project.page_count() - 1)
        style_params = self.collect_params()
        try:
            image = project.render_page(
                self._doc_page_index, scale=PREVIEW_SCALE, with_boxes=True, style_params=style_params
            )
        except Exception as exc:  # noqa: BLE001
            self.set_status(f"文档预览失败：{exc}", "error")
            return
        warnings: dict = {}
        for box in project.boxes_on_page(self._doc_page_index):
            if box.text.strip():
                try:
                    _fs, _ls, fits = fit_box_font(box, style_params)
                except Exception:  # noqa: BLE001
                    fits = True
                warnings[box.id] = not fits
            else:
                warnings[box.id] = False
        self._doc_warnings = warnings
        self._doc_box_warnings = warnings
        self._doc_composite = image
        self._display_doc_canvas()

    def _on_doc_zoom_changed(self, factor: float):
        label = getattr(self, "label_doc_zoom", None)
        if label is not None:
            label.setText(f"{int(round(float(factor) * 100))}%")

    def _display_doc_canvas(self):
        if self._mode != "document":
            return
        project = self.doc_project
        image = self._doc_composite
        if project is None or image is None:
            self.doc_view.clear_canvas()
            return
        source = self._pil_to_pixmap(image)
        logical_w, logical_h = project.page_size(self._doc_page_index)
        warnings = getattr(self, "_doc_warnings", {})
        boxes_info = [
            {
                "id": box.id,
                "name": box.name,
                "x": box.x,
                "y": box.y,
                "w": box.w,
                "h": box.h,
                "warning": bool(warnings.get(box.id)),
            }
            for box in project.boxes_on_page(self._doc_page_index)
        ]
        self.doc_view.set_page_data(
            self._doc_page_index, source, logical_w, logical_h, boxes_info,
            selected_id=self._doc_selected_id,
        )

    # ---------------------------------------------------------------- 文字框列表与属性面板
    def _refresh_box_list(self):
        project = self.doc_project
        self.listWidget_boxes.blockSignals(True)
        self.listWidget_boxes.clear()
        if project is not None:
            for box in project.boxes:
                count = len("".join(box.text.split()))
                item_text = f"{box.name}  ·  第 {box.page + 1} 页  ·  {count} 字"
                from PySide6.QtWidgets import QListWidgetItem

                item = QListWidgetItem(item_text)
                item.setData(Qt.ItemDataRole.UserRole, box.id)
                self.listWidget_boxes.addItem(item)
                if box.id == self._doc_selected_id:
                    self.listWidget_boxes.setCurrentItem(item)
            self.label_doc_box_count.setText(f"共 {len(project.boxes)} 个")
        else:
            self.label_doc_box_count.setText("共 0 个")
        self.listWidget_boxes.blockSignals(False)

    def _update_box_list_item(self, box):
        project = self.doc_project
        if project is None:
            return
        for row in range(self.listWidget_boxes.count()):
            item = self.listWidget_boxes.item(row)
            if item.data(Qt.ItemDataRole.UserRole) == box.id:
                count = len("".join(box.text.split()))
                item.setText(f"{box.name}  ·  第 {box.page + 1} 页  ·  {count} 字")
                break

    def _load_box_to_panel(self, box, reset_controls: bool = False):
        self._doc_loading = True
        try:
            has = box is not None
            for widget in (
                self.textEdit_box_text,
                self.combo_box_font,
                self.combo_box_align,
                self.combo_box_color,
                self.spin_box_font_size,
                self.spin_box_line_spacing,
                self.spin_box_indent,
                self.checkBox_box_autofit,
            ):
                widget.setEnabled(has)
            if not has:
                self.textEdit_box_text.blockSignals(True)
                self.textEdit_box_text.clear()
                self.textEdit_box_text.blockSignals(False)
                self.textEdit_box_text.setPlaceholderText(
                    "先在左侧页面上拖拽框选一个文字框，然后在这里输入要手写的内容…"
                )
                self.label_box_editor_title.setText("文字框内容（选中文字框后在此输入）")
                if reset_controls:
                    self.combo_box_color.setCurrentText("蓝黑")
                    self.spin_box_font_size.setValue(20)
                    self.spin_box_line_spacing.setValue(30)
                    self.spin_box_indent.setValue(2)
                    self.checkBox_box_autofit.setChecked(True)
                    self.combo_box_align.setCurrentIndex(0)
                return
            self.label_box_editor_title.setText(f"文字框内容 · {box.name}（第 {box.page + 1} 页）")
            self.textEdit_box_text.blockSignals(True)
            self.textEdit_box_text.setPlainText(box.text)
            self.textEdit_box_text.blockSignals(False)
            font_name = box.font
            index = 0
            if font_name:
                for i, name in enumerate(self.ttf_names):
                    if name == font_name or font_name.lower() in name.lower():
                        index = i
                        break
            else:
                index = max(0, self.combo_ttf.currentIndex())
            self.combo_box_font.setCurrentIndex(min(index, max(0, self.combo_box_font.count() - 1)))
            self.spin_box_font_size.setValue(max(6, int(box.font_size)))
            self.spin_box_line_spacing.setValue(max(6, int(box.line_spacing)))
            align_index = {"left": 0, "center": 1, "right": 2}.get(box.align, 0)
            self.combo_box_align.setCurrentIndex(align_index)
            self.spin_box_indent.setValue(max(0, int(box.paragraph_indent)))
            if box.text_color in self.basic_tools.font_color_dict:
                self.combo_box_color.setCurrentText(box.text_color)
            else:
                self.combo_box_color.setCurrentText("蓝黑")
            self.checkBox_box_autofit.setChecked(bool(box.auto_fit))
        finally:
            self._doc_loading = False

    def _find_box(self, key: str | None):
        if self.doc_project is None or not key:
            return None
        return self.doc_project.find_box(str(key))

    def _select_box(self, box_id: str | None, focus_editor: bool = False):
        self._doc_selected_id = box_id if box_id else None
        self._refresh_box_list()
        box = self._find_box(self._doc_selected_id)
        self._load_box_to_panel(box)
        self._set_doc_controls_enabled(self.doc_project is not None)
        if box is None:
            self.doc_view.set_selected(None)
            self._doc_selected_id = None
            return
        self._doc_selected_id = box.id
        if box.page != self._doc_page_index:
            self._doc_page_index = box.page
            self._sync_doc_nav()
            self.refresh_document_preview()
        else:
            self.doc_view.set_selected(box.id)
        if focus_editor:
            self.textEdit_box_text.setFocus()
            cursor = self.textEdit_box_text.textCursor()
            cursor.movePosition(QTextCursor.MoveOperation.End)
            self.textEdit_box_text.setTextCursor(cursor)

    def _on_box_list_row_changed(self, row: int):
        if self._doc_loading or self._mode != "document":
            return
        if self.doc_project is None or row < 0:
            return
        item = self.listWidget_boxes.item(row)
        if item is None:
            return
        box_id = item.data(Qt.ItemDataRole.UserRole)
        if box_id == self._doc_selected_id:
            return
        self._select_box(str(box_id) if box_id else None)

    def _on_box_props_changed(self, *args):
        if self._doc_loading or self._mode != "document":
            return
        project = self.doc_project
        if project is None:
            return
        box = self._find_box(self._doc_selected_id)
        if box is None:
            return
        box.text = self.textEdit_box_text.toPlainText()
        box.font = self.combo_box_font.currentText()
        box.align = {0: "left", 1: "center", 2: "right"}.get(self.combo_box_align.currentIndex(), "left")
        box.text_color = self.combo_box_color.currentText()
        fs = int(self.spin_box_font_size.value())
        ls = max(fs, int(self.spin_box_line_spacing.value()))
        if ls != self.spin_box_line_spacing.value():
            self._doc_loading = True
            self.spin_box_line_spacing.setValue(ls)
            self._doc_loading = False
        box.font_size = fs
        box.line_spacing = ls
        box.paragraph_indent = int(self.spin_box_indent.value())
        box.auto_fit = self.checkBox_box_autofit.isChecked()
        self._update_box_list_item(box)
        self._schedule_preview(delay=320)

    def _on_canvas_box_selected(self, box_id: str):
        if box_id == self._doc_selected_id:
            return
        self._select_box(box_id)

    def _on_canvas_selection_cleared(self):
        if self._doc_selected_id is None:
            return
        self._select_box(None)

    def _on_canvas_box_created(self, page: int, x: float, y: float, w: float, h: float):
        project = self.doc_project
        if project is None:
            return
        font_name = ""
        idx = self.combo_ttf.currentIndex()
        if 0 <= idx < len(self.ttf_names):
            font_name = self.ttf_names[idx]
        try:
            box = project.add_box(
                page, x, y, w, h,
                text="",
                font=font_name,
                font_size=20,
                line_spacing=30,
                word_spacing=0,
                paragraph_indent=2,
                align="left",
                text_color="蓝黑",
                padding=4,
                auto_fit=True,
            )
        except Exception as exc:  # noqa: BLE001
            self.set_status(f"创建文字框失败：{exc}", "error")
            return
        self._doc_selected_id = box.id
        self._set_doc_controls_enabled(True)
        self._select_box(box.id, focus_editor=True)
        self.refresh_document_preview()
        self.set_status(
            f"已创建「{box.name}」· 在右侧输入文字，或到 AI 页签让 AI 按文档内容填写", "info"
        )

    def _on_canvas_box_modified(self, box_id: str, x: float, y: float, w: float, h: float):
        project = self.doc_project
        if project is None:
            return
        box = project.find_box(box_id)
        if box is None:
            return
        pw, ph = project.page_size(box.page)
        box.w = max(8.0, min(float(w), pw))
        box.h = max(8.0, min(float(h), ph))
        box.x = max(0.0, min(float(x), pw - box.w))
        box.y = max(0.0, min(float(y), ph - box.h))
        self._doc_selected_id = box.id
        self.refresh_document_preview()
        self.set_status(
            f"「{box.name}」位置/大小已更新 · 第 {box.page + 1} 页 ({box.x:.0f}, {box.y:.0f}) {box.w:.0f}×{box.h:.0f}",
            "info",
        )

    def _on_canvas_box_delete(self, box_id: str):
        self._delete_box(box_id)

    def _on_canvas_box_double_clicked(self, box_id: str):
        self._select_box(box_id, focus_editor=True)

    def _delete_box(self, box_id: str):
        project = self.doc_project
        if project is None:
            return
        box = project.find_box(box_id)
        if box is None:
            return
        index = project.boxes.index(box)
        project.remove_box(box.id)
        if project.boxes:
            neighbor = project.boxes[min(index, len(project.boxes) - 1)]
            self._doc_selected_id = neighbor.id
        else:
            self._doc_selected_id = None
        self._select_box(self._doc_selected_id)
        if self._doc_selected_id and self.doc_project is not None:
            selected = self._find_box(self._doc_selected_id)
            if selected is not None and selected.page != self._doc_page_index:
                self._doc_page_index = selected.page
                self._sync_doc_nav()
        self.refresh_document_preview()
        self.set_status(f"已删除「{box.name}」", "info")

    def delete_selected_box(self):
        if self.doc_project is None:
            self.set_status("请先导入 PDF 或 Word 文档", "error")
            return
        if not self._doc_selected_id:
            self.set_status("请先选中要删除的文字框", "info")
            return
        self._delete_box(self._doc_selected_id)

    def duplicate_selected_box(self):
        project = self.doc_project
        if project is None:
            self.set_status("请先导入 PDF 或 Word 文档", "error")
            return
        source = self._find_box(self._doc_selected_id)
        if source is None:
            self.set_status("请先选中要复制的文字框", "info")
            return
        pw, ph = project.page_size(source.page)
        new_x = min(source.x + 12.0, max(0.0, pw - source.w))
        new_y = min(source.y + 12.0, max(0.0, ph - source.h))
        new_box = project.add_box(
            source.page, new_x, new_y, source.w, source.h,
            text=source.text,
            font=source.font,
            font_size=source.font_size,
            line_spacing=source.line_spacing,
            word_spacing=source.word_spacing,
            paragraph_indent=source.paragraph_indent,
            align=source.align,
            text_color=source.text_color,
            padding=source.padding,
            auto_fit=source.auto_fit,
            name=f"{source.name} 副本",
        )
        self._select_box(new_box.id)
        self.refresh_document_preview()
        self.set_status(f"已复制为「{new_box.name}」", "info")

    def reroll_selected_box(self):
        box = self._find_box(self._doc_selected_id)
        if box is None:
            self.set_status("请先选中文字框", "info")
            return
        box.seed = int(time.time_ns() % (2**31))
        self.refresh_document_preview()
        self.set_status(f"「{box.name}」已更换手写笔迹", "info")

    def load_boxes_json(self):
        project = self.doc_project
        if project is None:
            self.set_status("请先导入 PDF 或 Word 文档，再加载文字框配置", "error")
            return False
        default_dir = str(Path(__file__).resolve().parent / "examples")
        path, _ = QFileDialog.getOpenFileName(
            self, "加载文字框配置", default_dir, "文字框配置 (*.json);;所有文件 (*)"
        )
        if not path:
            return False
        return self.load_boxes_file(path)

    def load_boxes_file(self, path: str) -> bool:
        project = self.doc_project
        if project is None:
            self.set_status("请先导入 PDF 或 Word 文档", "error")
            return False
        try:
            project.load_state(path)
        except Exception as exc:  # noqa: BLE001
            self.set_status(f"加载文字框配置失败：{exc}", "error")
            return False
        self._doc_selected_id = None
        self._doc_page_index = 0
        self._select_box(project.boxes[0].id if project.boxes else None)
        self._refresh_box_list()
        self._sync_doc_nav()
        self.refresh_document_preview()
        self.set_status(
            f"已加载文字框配置：{Path(path).name} · 共 {len(project.boxes)} 个文字框 · 可继续绘制、修改或让 AI 填写", "success"
        )
        return True

    def save_boxes_json(self):
        project = self.doc_project
        if project is None:
            self.set_status("请先导入 PDF 或 Word 文档", "error")
            return False
        default_name = str(Path(self.output_root) / f"{Path(project.path).stem}_boxes.json")
        path, _ = QFileDialog.getSaveFileName(self, "保存文字框配置", default_name, "文字框配置 (*.json)")
        if not path:
            return False
        if not path.lower().endswith(".json"):
            path += ".json"
        try:
            project.save_state(path)
        except Exception as exc:  # noqa: BLE001
            self.set_status(f"保存文字框配置失败：{exc}", "error")
            return False
        self.set_status(f"文字框配置已保存：{path}", "success")
        return True

    # ---------------------------------------------------------------- 文档导出
    def _doc_formats(self) -> list[str]:
        formats: list[str] = []
        if self.checkBox_doc_png.isChecked():
            formats.append("png")
        if self.checkBox_doc_pdf.isChecked():
            formats.append("pdf")
        return formats

    def export_document(self):
        project = self.doc_project
        if project is None:
            self.set_status("请先导入 PDF 或 Word 文档", "error")
            return
        if self._doc_worker is not None and self._doc_worker.isRunning():
            return
        formats = self._doc_formats()
        if not formats:
            self.set_status("请至少选择一种导出格式（PNG / PDF）", "error")
            return
        scale = float(self.combo_doc_scale.currentData() or 2.0)
        style_params = self.collect_params()
        self.pushButton_doc_export.setEnabled(False)
        self.pushButton_doc_export.setText("正在合成…")
        self.set_status("正在预渲染文档页面底图…", "busy")
        from PySide6.QtGui import QCursor

        QApplication.setOverrideCursor(QCursor(Qt.CursorShape.WaitCursor))
        try:
            for index in range(project.page_count()):
                project.render_base_page(index, scale)
        except Exception as exc:  # noqa: BLE001
            QApplication.restoreOverrideCursor()
            self.pushButton_doc_export.setEnabled(True)
            self.pushButton_doc_export.setText("🖋 导出手写文档")
            self.set_status(f"导出失败：{exc}", "error")
            return
        QApplication.restoreOverrideCursor()
        prefix = Path(project.path).stem or "document"
        self._doc_worker = DocExportWorker(
            project, formats, scale, self.output_root, style_params, prefix=prefix, parent=self
        )
        self._doc_worker.progress.connect(self._on_doc_export_progress)
        self._doc_worker.succeeded.connect(self._on_doc_export_succeeded)
        self._doc_worker.failed.connect(self._on_doc_export_failed)
        self._doc_worker.start()

    def _on_doc_export_progress(self, page: int):
        total = self.doc_project.page_count() if self.doc_project is not None else 0
        self.set_status(f"正在合成第 {page}/{total} 页手写内容…", "busy")

    def _restore_doc_export_button(self):
        self.pushButton_doc_export.setEnabled(self.doc_project is not None)
        self.pushButton_doc_export.setText("🖋 导出手写文档")

    def _on_doc_export_succeeded(self, result: dict):
        self._doc_last_result = result
        self._restore_doc_export_button()
        message = (
            f"手写文档导出完成 · {result['pages']} 页 · 文字框 {result['boxes']} 个\n输出目录：{result['dir']}"
        )
        warnings = result.get("warnings") or []
        if warnings:
            message += "\n提示：" + "；".join(warnings[:2])
        self.set_status(message, "success")

    def _on_doc_export_failed(self, message: str):
        self._restore_doc_export_button()
        self.set_status(f"导出失败：{message}", "error")

    def open_document_output_dir(self):
        target = self.output_root
        if self._doc_last_result and Path(str(self._doc_last_result.get("dir", ""))).exists():
            target = str(self._doc_last_result["dir"])
        Path(target).mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(target))

    # ---------------------------------------------------------------- 拖放文件
    def dragEnterEvent(self, event):
        mime = event.mimeData()
        if mime.hasUrls():
            for url in mime.urls():
                if url.isLocalFile() and Path(url.toLocalFile()).suffix.lower() in (".pdf", ".docx", ".doc", ".txt", ".md"):
                    event.acceptProposedAction()
                    return
        super().dragEnterEvent(event)

    def dropEvent(self, event):
        mime = event.mimeData()
        if not mime.hasUrls():
            return super().dropEvent(event)
        for url in mime.urls():
            if not url.isLocalFile():
                continue
            file_path = Path(url.toLocalFile())
            suffix = file_path.suffix.lower()
            if suffix in (".pdf", ".docx", ".doc"):
                self.load_document_async(str(file_path))
                event.acceptProposedAction()
                return
            if suffix in (".txt", ".md"):
                raw = file_path.read_bytes()
                text = None
                for encoding in ("utf-8-sig", "utf-8", "gb18030"):
                    try:
                        text = raw.decode(encoding)
                        break
                    except UnicodeDecodeError:
                        continue
                if text is None:
                    text = raw.decode("utf-8", errors="replace")
                self.textEdit_main.setPlainText(text)
                self._switch_mode("handwrite")
                self.set_status(f"已导入文本 {file_path.name}", "info")
                event.acceptProposedAction()
                return
        self.set_status("仅支持拖入 .pdf / .docx 文档，或 .txt / .md 文本", "error")

    # ================================================================ 导出
    def _export_formats(self) -> list[str]:
        formats = []
        if self.checkBox_png.isChecked():
            formats.append("png")
        if self.checkBox_pdf.isChecked():
            formats.append("pdf")
        if self.checkBox_long.isChecked():
            formats.append("long")
        return formats

    def export(self):
        if self._worker is not None and self._worker.isRunning():
            return
        text = self.textEdit_main.toPlainText()
        if not text.strip():
            self.set_status("请输入需要生成的文字内容", "error")
            return
        formats = self._export_formats()
        if not formats:
            self.set_status("请至少选择一种导出格式（PNG / PDF / 长图）", "error")
            return
        params = self.collect_params()
        errors = validate_params(params)
        if errors:
            self.set_status(errors[0], "error")
            return
        seed_text = self.lineEdit_seed.text().strip()
        if seed_text and not (seed_text.isdigit() or (seed_text.startswith("-") and seed_text[1:].isdigit())):
            self.set_status("随机种子必须是整数（留空表示每次自动随机）", "error")
            return

        self._export_start = time.time()
        self._worker = ExportWorker(params, text, formats, self.output_root, self._effective_seed(), self)
        self._worker.progress.connect(self._on_export_progress)
        self._worker.succeeded.connect(self._on_export_succeeded)
        self._worker.failed.connect(self._on_export_failed)
        self.pushButton_export.setEnabled(False)
        self.pushButton_export.setText("正在渲染…")
        self.set_status("正在导出，请稍候…（高倍率或多页时耗时较长）", "busy")
        self._worker.start()

    def _on_export_progress(self, page: int):
        self.set_status(f"正在渲染第 {page} 页…", "busy")

    def _on_export_succeeded(self, result: dict):
        self._last_result = result
        self._finish_export()
        elapsed = time.time() - self._export_start
        self.set_status(
            f"导出完成 · {result['pages']} 页 · 随机种子 {result['seed']} · 用时 {elapsed:.1f} 秒\n"
            f"输出目录：{result['dir']}",
            "success",
        )

    def _on_export_failed(self, message: str):
        self._finish_export()
        self.set_status(f"导出失败：{message}", "error")

    def _finish_export(self):
        self.pushButton_export.setEnabled(True)
        self.pushButton_export.setText("导出")

    def choose_output_dir(self):
        path = QFileDialog.getExistingDirectory(self, "选择输出目录", self.output_root)
        if path:
            self.output_root = path
            self._update_output_label()
            self.set_status(f"输出目录已设置为：{path}", "info")

    def open_output_dir(self):
        target = self.output_root
        if self._last_result and Path(self._last_result["dir"]).exists():
            target = str(self._last_result["dir"])
        Path(target).mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(target))

    # ================================================================ 配置
    def save_config(self):
        default_name = str(Path.home() / "handwrite_config.toml")
        path, _ = QFileDialog.getSaveFileName(self, "保存配置文件", default_name, "TOML 配置文件 (*.toml)")
        if not path:
            return
        if not path.lower().endswith(".toml"):
            path += ".toml"
        config = Config.from_params(
            self.collect_params(),
            export_png=self.checkBox_png.isChecked(),
            export_pdf=self.checkBox_pdf.isChecked(),
            export_long_image=self.checkBox_long.isChecked(),
        )
        if config.save(path):
            self.label_current_config.setText(f"当前配置：{Path(path).name}")
            self.label_current_config.setToolTip(path)
            self.set_status(f"配置已保存：{path}", "success")
        else:
            self.set_status(f"配置保存失败：{path}", "error")

    def load_config(self):
        path, _ = QFileDialog.getOpenFileName(self, "加载配置文件", "", "TOML 配置文件 (*.toml)")
        if not path:
            return
        config = Config(path)
        data = config.get_raw_config()
        if not data:
            self.set_status(f"配置文件为空或无法解析：{path}", "error")
            return
        self._apply_config(config)
        self.label_current_config.setText(f"当前配置：{Path(path).name}")
        self.label_current_config.setToolTip(path)
        self._schedule_preview(0)
        self.set_status(f"已加载配置：{path}", "success")

    def _apply_config(self, config: Config):
        self._loading = True
        try:
            if config.width is not None:
                self.spin_width.setValue(int(config.width))
            if config.height is not None:
                self.spin_height.setValue(int(config.height))
            if config.ttf_selector is not None:
                wanted = Path(str(config.ttf_selector))
                matched = False
                for index, font_path in enumerate(self.ttf_paths):
                    if Path(font_path) == wanted or Path(font_path).stem == wanted.stem:
                        self.combo_ttf.setCurrentIndex(index)
                        matched = True
                        break
                if not matched:
                    self.set_status(f"配置中的字体不存在：{wanted.name}，已沿用当前字体", "info")
            if config.font_size is not None:
                self.spin_font_size.setValue(int(config.font_size))
            if config.line_spacing is not None:
                self.spin_line_spacing.setValue(int(config.line_spacing))
            if config.char_distance is not None:
                self.spin_word_spacing.setValue(int(config.char_distance))
            for attr, widget in (
                ("margin_top", self.spin_margin_top),
                ("margin_bottom", self.spin_margin_bottom),
                ("margin_left", self.spin_margin_left),
                ("margin_right", self.spin_margin_right),
            ):
                value = getattr(config, attr)
                if value is not None:
                    widget.setValue(int(value))
            if config.char_color is not None:
                for name, color in self.basic_tools.font_color_dict.items():
                    if tuple(color) == tuple(config.char_color):
                        self.combo_char_color.setCurrentText(name)
                        break
            if config.background_color is not None:
                for name, color in self.basic_tools.background_color_dict.items():
                    if tuple(color) == tuple(config.background_color):
                        self.combo_background_color.setCurrentText(name)
                        break
            if config.background_style is not None:
                self.combo_background_style.setCurrentText(str(config.background_style))
            if config.resolution is not None:
                for name, value in self.basic_tools.default_rate_dict.items():
                    if int(value) == int(config.resolution):
                        self.combo_resolution.setCurrentText(name)
                        break
            if config.paragraph_indent is not None:
                self.spin_paragraph_indent.setValue(int(config.paragraph_indent))
            if config.seed is not None:
                self.lineEdit_seed.setText(str(config.seed))
            sigma_values = {
                "line_spacing_sigma": config.line_spacing_sigma,
                "font_size_sigma": config.font_size_sigma,
                "word_spacing_sigma": config.word_spacing_sigma,
                "perturb_x_sigma": config.perturb_x_sigma,
                "perturb_y_sigma": config.perturb_y_sigma,
                "perturb_theta_sigma": config.perturb_theta_sigma,
            }
            widgets = {
                "line_spacing_sigma": self.spin_line_spacing_sigma,
                "font_size_sigma": self.spin_font_size_sigma,
                "word_spacing_sigma": self.spin_word_spacing_sigma,
                "perturb_x_sigma": self.spin_perturb_x_sigma,
                "perturb_y_sigma": self.spin_perturb_y_sigma,
                "perturb_theta_sigma": self.spin_perturb_theta_sigma,
            }
            for key, value in sigma_values.items():
                if value is not None:
                    widgets[key].setValue(float(value))
            for key, widget in (
                ("slant", self.spin_slant),
                ("baseline_sigma", self.spin_baseline_sigma),
                ("line_theta_sigma", self.spin_line_theta_sigma),
                ("ink_variation", self.spin_ink_variation),
                ("ink_weight", self.spin_ink_weight),
                ("clarity", self.spin_clarity),
            ):
                value = getattr(config, key, None)
                if value is not None:
                    widget.setValue(float(value))
            # 预设联动
            self._sync_presets_after_load()
            if config.export_png is not None:
                self.checkBox_png.setChecked(bool(config.export_png))
            if config.export_pdf is not None:
                self.checkBox_pdf.setChecked(bool(config.export_pdf))
            if config.export_long_image is not None:
                self.checkBox_long.setChecked(bool(config.export_long_image))
        finally:
            self._loading = False

    def _sync_presets_after_load(self):
        was_loading = self._loading
        self._loading = True
        try:
            size = (self.spin_width.value(), self.spin_height.value())
            matched = "自定义"
            for name, preset in self.basic_tools.paper_preset_dict.items():
                if preset and tuple(preset) == size:
                    matched = name
                    break
            self.combo_paper_preset.setCurrentText(matched)

            values = {
                "line_spacing_sigma": self.spin_line_spacing_sigma.value(),
                "font_size_sigma": self.spin_font_size_sigma.value(),
                "word_spacing_sigma": self.spin_word_spacing_sigma.value(),
                "perturb_x_sigma": self.spin_perturb_x_sigma.value(),
                "perturb_y_sigma": self.spin_perturb_y_sigma.value(),
                "perturb_theta_sigma": self.spin_perturb_theta_sigma.value(),
            }
            style = "自定义"
            for name, preset in self.basic_tools.style_preset_dict.items():
                if all(abs(values[k] - float(preset[k])) <= 1e-9 for k in values):
                    style = name
                    break
            self.combo_style_preset.setCurrentText(style)
        finally:
            self._loading = was_loading

    # ================================================================ AI 操作
    def _append_ai_log(self, role: str, text: str):
        self.ai_transcript.append((role, text))
        escaped = html.escape(str(text)).replace("\n", "<br>")
        if role == "user":
            block = f'<p style="margin:6px 0;"><b style="color:#2453e6;">你：</b>{escaped}</p>'
        elif role == "assistant":
            block = f'<p style="margin:6px 0;"><b style="color:#15803d;">AI：</b>{escaped}</p>'
        elif role == "tool":
            block = f'<p style="margin:2px 0;color:#6b7280;font-size:11px;">{escaped}</p>'
        else:
            block = f'<p style="margin:4px 0;color:#b42318;">⚠ {escaped}</p>'
        self.textBrowser_ai_log.append(block)
        self.textBrowser_ai_log.moveCursor(QTextCursor.MoveOperation.End)

    def _on_ai_provider_changed(self, *args):
        provider_id = self.combo_ai_provider.currentData()
        if provider_id:
            self._apply_provider_defaults(provider_id)

    def ai_clear(self):
        self.ai_history = []
        self.ai_transcript = []
        self.textBrowser_ai_log.clear()
        self.set_status("已清空 AI 对话记录", "info")

    def ai_send(self):
        if self._ai_worker is not None and self._ai_worker.isRunning():
            return
        prompt = self.textEdit_ai_prompt.toPlainText().strip()
        if not prompt:
            self.set_status("请先在 AI 页签输入指令", "error")
            return
        provider = get_provider(self.combo_ai_provider.currentData() or "")
        base_url = self.lineEdit_ai_base_url.text().strip()
        model = self.combo_ai_model.currentText().strip()
        api_key = self.lineEdit_ai_key.text().strip() or (resolve_api_key(provider) if provider else "")
        if provider is not None and provider.requires_key and not api_key:
            env_hint = f"，或在项目目录 .env 中配置 {provider.id} / {provider.env_key}" if provider.env_key else ""
            self.set_status(f"请填写 API Key{env_hint}".strip(), "error")
            return
        if not model:
            self.set_status("请填写模型名称", "error")
            return
        try:
            client = AIClient(base_url, api_key, model)
        except AIError as exc:
            self.set_status(str(exc), "error")
            return

        self._append_ai_log("user", prompt)
        self.textEdit_ai_prompt.clear()
        self.pushButton_ai_send.setEnabled(False)
        self.pushButton_ai_send.setText("AI 处理中…")
        self.set_status("AI 正在思考并调用工具…", "busy")

        self._ai_worker = AIWorker(client, model, list(self.ai_history), prompt, self)
        self._ai_worker.tool_requested.connect(self._execute_ai_tool, Qt.ConnectionType.BlockingQueuedConnection)
        self._ai_worker.log.connect(lambda text: self._append_ai_log("tool", text))
        self._ai_worker.succeeded.connect(self._on_ai_succeeded)
        self._ai_worker.failed.connect(self._on_ai_failed)
        self._ai_worker.start()

    def _on_ai_succeeded(self, final_text: str):
        if self._ai_worker is not None:
            self.ai_history = list(self._ai_worker.new_history)
        self._append_ai_log("assistant", final_text)
        self.pushButton_ai_send.setEnabled(True)
        self.pushButton_ai_send.setText("发送  Ctrl+Enter")
        # 取消 AI 修改控件时排队的延迟刷新，避免稍后覆盖“AI 已完成操作”状态
        self.preview_timer.stop()
        self.refresh_preview()
        self.set_status("AI 已完成操作", "success")

    def _on_ai_failed(self, message: str):
        self.preview_timer.stop()
        self._append_ai_log("error", f"AI 调用失败：{message}")
        self.pushButton_ai_send.setEnabled(True)
        self.pushButton_ai_send.setText("发送  Ctrl+Enter")
        self.set_status(f"AI 调用失败：{message}", "error")

    def _ai_effective_seed(self):
        seed_text = self.lineEdit_seed.text().strip()
        if seed_text and (seed_text.isdigit() or (seed_text.startswith("-") and seed_text[1:].isdigit())):
            return int(seed_text)
        return None

    def _ai_get_state(self) -> dict:
        params = self.collect_params()
        index = self.combo_ttf.currentIndex()
        return {
            "ok": True,
            "text": self.textEdit_main.toPlainText(),
            "params": {
                "paper_width": params["default_paper_x"],
                "paper_height": params["default_paper_y"],
                "font": self.ttf_names[index] if 0 <= index < len(self.ttf_names) else "",
                "font_size": params["default_font_size"],
                "line_spacing": params["default_line_spacing"],
                "word_spacing": params["default_word_spacing"],
                "margin_top": params["default_top_margin"],
                "margin_bottom": params["default_bottom_margin"],
                "margin_left": params["default_left_margin"],
                "margin_right": params["default_right_margin"],
                "paragraph_indent": params["default_paragraph_indent"],
                "background_style": params["default_background_style"],
                "text_color": self.combo_char_color.currentText(),
                "background_color": self.combo_background_color.currentText(),
                "line_spacing_sigma": round(float(params["default_line_spacing_sigma"]), 4),
                "font_size_sigma": round(float(params["default_font_size_sigma"]), 4),
                "word_spacing_sigma": round(float(params["default_word_spacing_sigma"]), 4),
                "perturb_x_sigma": round(float(params["default_perturb_x_sigma"]), 4),
                "perturb_y_sigma": round(float(params["default_perturb_y_sigma"]), 4),
                "perturb_theta_sigma": round(float(params["default_perturb_theta_sigma"]), 4),
                "slant": round(float(params["default_slant"]), 3),
                "baseline_sigma": round(float(params["default_baseline_sigma"]), 3),
                "line_theta_sigma": round(float(params["default_line_theta_sigma"]), 4),
                "ink_variation": round(float(params["default_ink_variation"]), 3),
                "ink_weight": round(float(params["default_ink_weight"]), 3),
                "clarity": round(float(params["default_clarity"]), 3),
                "rate": params["rate"],
                "seed": self._ai_effective_seed(),
                "style_preset": self.combo_style_preset.currentText(),
                "paper_preset": self.combo_paper_preset.currentText(),
            },
            "mode": self._mode,
            "document": self._ai_document_summary(),
            "fonts": list(self.ttf_names),
            "paper_presets": {k: list(v) for k, v in self.basic_tools.paper_preset_dict.items() if v},
            "style_presets": {
                k: {sk: float(sv) for sk, sv in v.items()} for k, v in self.basic_tools.style_preset_dict.items()
            },
            "text_colors": list(self.basic_tools.font_color_dict.keys()),
            "background_colors": list(self.basic_tools.background_color_dict.keys()),
            "background_styles": list(self.basic_tools.background_style_list),
            "rates": list(self.basic_tools.default_rate_dict.values()),
            "export_formats": self._export_formats(),
            "output_root": self.output_root,
        }

    def _execute_ai_tool(self, payload: dict):
        """在主线程执行 AI 发起的工具调用，并把结果写回 payload。"""
        name = payload.get("name", "")
        args = payload.get("args") or {}
        try:
            if name == "get_state":
                result = self._ai_get_state()
            elif name == "set_text":
                result = self._ai_set_text(args)
            elif name == "set_style":
                result = self._ai_set_style(args)
            elif name == "set_config":
                result = self._ai_set_config(args)
            elif name == "export":
                result = self._ai_export(args)
            elif name == "list_document_boxes":
                result = self._ai_list_boxes(args)
            elif name == "set_box_text":
                result = self._ai_set_box_text(args)
            elif name == "create_box":
                result = self._ai_create_box(args)
            elif name == "delete_box":
                result = self._ai_delete_box(args)
            elif name == "export_document":
                result = self._ai_export_document(args)
            else:
                result = {"ok": False, "error": f"未知工具：{name}"}
        except Exception as exc:  # noqa: BLE001
            result = {"ok": False, "error": f"执行工具 {name} 时出错：{exc}"}
        payload["result"] = result

    def _ai_set_text(self, args: dict) -> dict:
        text = args.get("text")
        if not isinstance(text, str) or not text.strip():
            return {"ok": False, "error": "text 不能为空，请传入要渲染的完整正文"}
        self.textEdit_main.setPlainText(text)
        if "paragraph_indent" in args and args["paragraph_indent"] is not None:
            try:
                indent = int(args["paragraph_indent"])
            except (TypeError, ValueError):
                return {"ok": False, "error": "paragraph_indent 必须是 0~8 的整数"}
            if not 0 <= indent <= 8:
                return {"ok": False, "error": "paragraph_indent 必须是 0~8 的整数"}
            self.spin_paragraph_indent.setValue(indent)
        self.refresh_preview()
        return {"ok": True, "applied": {"text_length": len(text), "paragraph_indent": self.spin_paragraph_indent.value()}}

    def _ai_set_style(self, args: dict) -> dict:
        preset_name = str(args.get("preset", "")).strip()
        if not preset_name:
            return {"ok": False, "error": "preset 不能为空，可选：" + " / ".join(self.basic_tools.style_preset_dict.keys())}
        match = None
        if preset_name in self.basic_tools.style_preset_dict:
            match = preset_name
        else:
            for candidate in self.basic_tools.style_preset_dict:
                if candidate.startswith(preset_name):
                    match = candidate
                    break
        if match is None:
            return {
                "ok": False,
                "error": f"未知风格预设：{preset_name}，可选：{' / '.join(self.basic_tools.style_preset_dict.keys())}",
            }
        self.combo_style_preset.setCurrentText(match)
        self.refresh_preview()
        if self.label_main_status.property("kind") == "error":
            return {"ok": False, "error": self.label_main_status.text()}
        return {"ok": True, "applied": {"style_preset": match, **{k: float(v) for k, v in self.basic_tools.style_preset_dict[match].items()}}}

    def _ai_set_config(self, args: dict) -> dict:
        basic = self.basic_tools
        allowed = {
            "paper_preset", "width", "height", "font", "font_size", "line_spacing", "word_spacing",
            "margin_top", "margin_bottom", "margin_left", "margin_right", "paragraph_indent",
            "background_style", "text_color", "background_color", "line_spacing_sigma", "font_size_sigma",
            "word_spacing_sigma", "perturb_x_sigma", "perturb_y_sigma", "perturb_theta_sigma", "rate", "seed",
            "slant", "baseline_sigma", "line_theta_sigma", "ink_variation", "ink_weight", "clarity",
        }
        unknown = [key for key in args if key not in allowed]
        if unknown:
            return {"ok": False, "error": f"未知参数：{', '.join(unknown)}；可用参数：{', '.join(sorted(allowed))}"}

        def to_int(key: str) -> int:
            value = args[key]
            if isinstance(value, bool):
                raise ValueError(f"{key} 必须是整数")
            try:
                number = float(value)
            except (TypeError, ValueError):
                raise ValueError(f"{key} 必须是整数") from None
            if abs(number - round(number)) > 1e-6:
                raise ValueError(f"{key} 必须是整数")
            return int(round(number))

        def check_int(key: str, minimum: int, maximum: int) -> int:
            value = to_int(key)
            if not minimum <= value <= maximum:
                raise ValueError(f"{key} 超出范围（{minimum}~{maximum}），当前值 {value}")
            return value

        def to_float(key: str) -> float:
            value = args[key]
            if isinstance(value, bool):
                raise ValueError(f"{key} 必须是数字")
            try:
                number = float(value)
            except (TypeError, ValueError):
                raise ValueError(f"{key} 必须是数字") from None
            if number < 0:
                raise ValueError(f"{key} 不能为负数")
            return number

        # ---------- 1. 先整体校验 ----------
        plan: dict = {}
        try:
            if "paper_preset" in args and args["paper_preset"] is not None:
                preset = str(args["paper_preset"])
                if preset not in basic.paper_preset_dict or basic.paper_preset_dict[preset] is None:
                    valid = [k for k, v in basic.paper_preset_dict.items() if v]
                    raise ValueError(f"未知纸张预设：{preset}，可选：{' / '.join(valid)}")
                plan["paper_preset"] = preset
            if "width" in args and args["width"] is not None:
                plan["width"] = check_int("width", 50, 5000)
            if "height" in args and args["height"] is not None:
                plan["height"] = check_int("height", 50, 8000)
            if "font" in args and args["font"] is not None:
                wanted = str(args["font"]).strip()
                index = None
                if wanted in self.ttf_names:
                    index = self.ttf_names.index(wanted)
                else:
                    for i, font_name in enumerate(self.ttf_names):
                        if wanted and (wanted.lower() in font_name.lower() or font_name.lower() in wanted.lower()):
                            index = i
                            break
                if index is None:
                    raise ValueError(f"找不到字体：{wanted}，可用字体：{'、'.join(self.ttf_names)}")
                plan["font_index"] = index
            if "font_size" in args and args["font_size"] is not None:
                plan["font_size"] = check_int("font_size", 5, 500)
            if "line_spacing" in args and args["line_spacing"] is not None:
                plan["line_spacing"] = check_int("line_spacing", 5, 1000)
            if "word_spacing" in args and args["word_spacing"] is not None:
                plan["word_spacing"] = check_int("word_spacing", -100, 500)
            for key in ("margin_top", "margin_bottom", "margin_left", "margin_right"):
                if key in args and args[key] is not None:
                    plan[key] = check_int(key, 0, 2000)
            if "paragraph_indent" in args and args["paragraph_indent"] is not None:
                plan["paragraph_indent"] = check_int("paragraph_indent", 0, 8)
            if "background_style" in args and args["background_style"] is not None:
                style = str(args["background_style"])
                if style not in basic.background_style_list:
                    raise ValueError(f"未知背景样式：{style}，可选：{' / '.join(basic.background_style_list)}")
                plan["background_style"] = style
            if "text_color" in args and args["text_color"] is not None:
                color = str(args["text_color"])
                if color not in basic.font_color_dict:
                    raise ValueError(f"未知字体颜色：{color}，可选：{' / '.join(basic.font_color_dict.keys())}")
                plan["text_color"] = color
            if "background_color" in args and args["background_color"] is not None:
                color = str(args["background_color"])
                if color not in basic.background_color_dict:
                    raise ValueError(f"未知背景颜色：{color}，可选：{' / '.join(basic.background_color_dict.keys())}")
                plan["background_color"] = color
            for key in ("line_spacing_sigma", "font_size_sigma", "word_spacing_sigma", "perturb_x_sigma", "perturb_y_sigma"):
                if key in args and args[key] is not None:
                    value = to_float(key)
                    if value > 20:
                        raise ValueError(f"{key} 超出范围（0~20）")
                    plan[key] = value
            if "perturb_theta_sigma" in args and args["perturb_theta_sigma"] is not None:
                value = to_float("perturb_theta_sigma")
                if value > 1.0:
                    raise ValueError("perturb_theta_sigma 超出范围（0~1）")
                plan["perturb_theta_sigma"] = value
            if "rate" in args and args["rate"] is not None:
                rate = check_int("rate", 1, 64)
                if rate not in basic.default_rate_dict.values():
                    raise ValueError(f"rate 必须是 {list(basic.default_rate_dict.values())} 之一")
                plan["rate"] = rate
            if "seed" in args and args["seed"] is not None:
                plan["seed"] = check_int("seed", 0, 2**31 - 1)
            if "slant" in args and args["slant"] is not None:
                value = args["slant"]
                if isinstance(value, bool):
                    raise ValueError("slant 必须是数字")
                try:
                    number = float(value)
                except (TypeError, ValueError):
                    raise ValueError("slant 必须是数字") from None
                if not -0.5 <= number <= 0.5:
                    raise ValueError("slant 超出范围（-0.5~0.5）")
                plan["slant"] = number
            for key, maximum in (
                ("baseline_sigma", 20.0),
                ("line_theta_sigma", 0.05),
                ("ink_variation", 0.45),
                ("ink_weight", 3.0),
                ("clarity", 2.0),
            ):
                if key in args and args[key] is not None:
                    value = to_float(key)
                    if value > maximum:
                        raise ValueError(f"{key} 超出范围（0~{maximum}）")
                    plan[key] = value
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}

        # ---------- 2. 应用到界面 ----------
        if "paper_preset" in plan:
            self.combo_paper_preset.setCurrentText(plan["paper_preset"])
        if "width" in plan:
            self.spin_width.setValue(plan["width"])
        if "height" in plan:
            self.spin_height.setValue(plan["height"])
        if "font_index" in plan:
            self.combo_ttf.setCurrentIndex(plan["font_index"])
        if "font_size" in plan:
            self.spin_font_size.setValue(plan["font_size"])
        if "line_spacing" in plan:
            self.spin_line_spacing.setValue(plan["line_spacing"])
        if "word_spacing" in plan:
            self.spin_word_spacing.setValue(plan["word_spacing"])
        for key, widget in (
            ("margin_top", self.spin_margin_top),
            ("margin_bottom", self.spin_margin_bottom),
            ("margin_left", self.spin_margin_left),
            ("margin_right", self.spin_margin_right),
            ("paragraph_indent", self.spin_paragraph_indent),
        ):
            if key in plan:
                widget.setValue(plan[key])
        if "background_style" in plan:
            self.combo_background_style.setCurrentText(plan["background_style"])
        if "text_color" in plan:
            self.combo_char_color.setCurrentText(plan["text_color"])
        if "background_color" in plan:
            self.combo_background_color.setCurrentText(plan["background_color"])
        for key, widget in (
            ("line_spacing_sigma", self.spin_line_spacing_sigma),
            ("font_size_sigma", self.spin_font_size_sigma),
            ("word_spacing_sigma", self.spin_word_spacing_sigma),
            ("perturb_x_sigma", self.spin_perturb_x_sigma),
            ("perturb_y_sigma", self.spin_perturb_y_sigma),
            ("perturb_theta_sigma", self.spin_perturb_theta_sigma),
        ):
            if key in plan:
                widget.setValue(plan[key])
        if "rate" in plan:
            for label, value in basic.default_rate_dict.items():
                if value == plan["rate"]:
                    self.combo_resolution.setCurrentText(label)
                    break
        if "seed" in plan:
            self.lineEdit_seed.setText(str(plan["seed"]))
        for key, widget in (
            ("slant", self.spin_slant),
            ("baseline_sigma", self.spin_baseline_sigma),
            ("line_theta_sigma", self.spin_line_theta_sigma),
            ("ink_variation", self.spin_ink_variation),
            ("ink_weight", self.spin_ink_weight),
            ("clarity", self.spin_clarity),
        ):
            if key in plan:
                widget.setValue(plan[key])
        if "font_index" in plan or any(k.endswith("_sigma") for k in plan):
            self._sync_presets_after_load()
        self.refresh_preview()
        if self.label_main_status.property("kind") == "error":
            return {"ok": False, "error": self.label_main_status.text(), "applied": {k: v for k, v in plan.items() if k != "font_index"}}
        return {"ok": True, "applied": {k: (self.ttf_names[v] if k == "font_index" else v) for k, v in plan.items()}}

    def _ai_export(self, args: dict) -> dict:
        formats = args.get("formats") or ["png"]
        if isinstance(formats, str):
            formats = [item.strip() for item in formats.split(",") if item.strip()]
        valid = {"png", "pdf", "long"}
        if not isinstance(formats, list) or not formats or any(str(f) not in valid for f in formats):
            return {"ok": False, "error": "formats 必须是数组且元素只能是 png / pdf / long"}
        formats = [str(f) for f in formats]
        text = self.textEdit_main.toPlainText()
        if not text.strip():
            return {"ok": False, "error": "当前正文为空，请先用 set_text 写入文本"}
        params = self.collect_params()
        errors = validate_params(params)
        if errors:
            return {"ok": False, "error": errors[0]}

        # 在嵌套事件循环中等待导出线程，界面保持响应
        self._export_start = time.time()
        worker = ExportWorker(params, text, formats, self.output_root, self._effective_seed(), self)
        worker.progress.connect(self._on_export_progress)
        loop = QEventLoop(self)
        outcome: dict = {}
        worker.succeeded.connect(lambda result: (outcome.setdefault("result", result), loop.quit()))
        worker.failed.connect(lambda message: (outcome.setdefault("error", message), loop.quit()))
        self.pushButton_export.setEnabled(False)
        self.pushButton_export.setText("正在渲染…")
        self.set_status("AI 正在导出文件，请稍候…", "busy")
        worker.start()
        loop.exec()
        worker.wait(3000)
        self._finish_export()
        if "result" in outcome:
            result = outcome["result"]
            self._last_result = result
            self.set_status(
                f"导出完成 · {result['pages']} 页 · 随机种子 {result['seed']} · 输出目录：{result['dir']}", "success"
            )
            return {
                "ok": True,
                "dir": str(result["dir"]),
                "pages": result["pages"],
                "seed": result["seed"],
                "png": [str(p) for p in result["png"]],
                "pdf": str(result["pdf"]) if result["pdf"] else None,
                "long_image": str(result["long_image"]) if result["long_image"] else None,
            }
        message = outcome.get("error", "导出失败")
        self.set_status(f"导出失败：{message}", "error")
        return {"ok": False, "error": message}

    # ================================================================ AI 文档填充工具
    def _ai_document_summary(self) -> dict | None:
        project = self.doc_project
        if project is None:
            return None
        return {
            "source": Path(project.path).name,
            "kind": project.kind,
            "pages": project.page_count(),
            "page_size": [round(project.page_size(0)[0], 1), round(project.page_size(0)[1], 1)],
            "current_page": self._doc_page_index,
            "box_count": len(project.boxes),
            "selected_box": self._doc_selected_id,
            "preview_scale": PREVIEW_SCALE,
            "export_scale": float(self.combo_doc_scale.currentData() or 2.0),
            "output_root": self.output_root,
        }

    def _ai_box_to_dict(self, box) -> dict:
        style_params = self.collect_params()
        try:
            _fs, _ls, fits = fit_box_font(box, style_params)
        except Exception:  # noqa: BLE001
            fits = True
        return {
            "id": box.id,
            "name": box.name,
            "page": box.page,
            "x": round(box.x, 1),
            "y": round(box.y, 1),
            "w": round(box.w, 1),
            "h": round(box.h, 1),
            "text": box.text,
            "font": box.font,
            "font_size": box.font_size,
            "line_spacing": box.line_spacing,
            "align": box.align,
            "paragraph_indent": box.paragraph_indent,
            "text_color": box.text_color,
            "auto_fit": box.auto_fit,
            "fits": fits,
        }

    def _ai_require_project(self) -> tuple[DocumentProject | None, dict | None]:
        if self.doc_project is None:
            return None, {
                "ok": False,
                "error": "当前尚未导入文档。请叫用户在界面点击「📄 导入 PDF / Word」导入 .pdf 或 .docx 文件后再操作文字框",
            }
        return self.doc_project, None

    @staticmethod
    def _ai_box_key(args: dict) -> str:
        for key in ("box_id", "id", "box", "name"):
            if args.get(key) is not None and str(args[key]).strip():
                return str(args[key]).strip()
        return ""

    def _ai_box_not_found(self, key: str) -> dict:
        project = self.doc_project
        items = []
        if project is not None:
            items = [f"{b.id}（{b.name}，第{b.page + 1}页）" for b in project.boxes]
        return {
            "ok": False,
            "error": f"找不到文字框：{key}；现有文字框：{'、'.join(items) if items else '暂无'}。可先用 list_document_boxes 查看或 create_box 新建",
        }

    def _ai_sync_doc_ui(self, select_id: str | None = None):
        project = self.doc_project
        if project is None:
            return
        if select_id is not None:
            self._doc_selected_id = select_id
        if self._doc_selected_id and project.find_box(self._doc_selected_id) is None:
            self._doc_selected_id = None
        box = project.find_box(self._doc_selected_id) if self._doc_selected_id else None
        if box is not None:
            self._doc_page_index = box.page
        if self._mode != "document":
            self._mode = "document"
            self.pushButton_mode_handwrite.setChecked(False)
            self.pushButton_mode_document.setChecked(True)
            self.preview_stack.setCurrentIndex(1)
            self.panel_stack.setCurrentIndex(1)
        self._set_doc_controls_enabled(True)
        self._refresh_box_list()
        self._load_box_to_panel(box)
        self._sync_doc_nav()
        self.refresh_document_preview()

    def _ai_list_boxes(self, args: dict) -> dict:
        project, error = self._ai_require_project()
        if error:
            return error
        return {
            "ok": True,
            "document": self._ai_document_summary(),
            "boxes": [self._ai_box_to_dict(box) for box in project.boxes],
            "fonts": list(self.ttf_names),
            "colors": list(self.basic_tools.font_color_dict.keys()),
            "aligns": ["left", "center", "right"],
        }

    def _ai_set_box_text(self, args: dict) -> dict:
        project, error = self._ai_require_project()
        if error:
            return error
        key = self._ai_box_key(args)
        if not key:
            return {"ok": False, "error": "缺少 box_id（或 name），请先用 list_document_boxes 查看文字框 id 与名称"}
        box = project.find_box(key)
        if box is None:
            return self._ai_box_not_found(key)
        if "text" not in args or not isinstance(args.get("text"), str):
            return {"ok": False, "error": "text 必须是字符串（要写入手写文字框的内容，支持用 \\n 分段）"}
        applied: dict = {}
        try:
            if "font_size" in args and args["font_size"] is not None:
                size = int(args["font_size"])
                if not 6 <= size <= 200:
                    raise ValueError("font_size 超出范围（6~200）")
                box.font_size = size
                applied["font_size"] = size
            if "line_spacing" in args and args["line_spacing"] is not None:
                spacing = int(args["line_spacing"])
                if not 6 <= spacing <= 400:
                    raise ValueError("line_spacing 超出范围（6~400）")
                box.line_spacing = max(spacing, int(box.font_size))
                applied["line_spacing"] = box.line_spacing
            elif "font_size" in applied and box.line_spacing < box.font_size:
                box.line_spacing = box.font_size
            if "align" in args and args["align"] is not None:
                align_map = {
                    "left": "left", "center": "center", "right": "right",
                    "左": "left", "居中": "center", "右": "right",
                    "左对齐": "left", "右对齐": "right",
                }
                align = align_map.get(str(args["align"]).strip().lower())
                if align is None:
                    raise ValueError("align 只能是 left / center / right")
                box.align = align
                applied["align"] = align
            if "paragraph_indent" in args and args["paragraph_indent"] is not None:
                indent = int(args["paragraph_indent"])
                if not 0 <= indent <= 8:
                    raise ValueError("paragraph_indent 超出范围（0~8）")
                box.paragraph_indent = indent
                applied["paragraph_indent"] = indent
            if "text_color" in args and args["text_color"] is not None:
                color = str(args["text_color"]).strip()
                if color not in self.basic_tools.font_color_dict:
                    raise ValueError(f"未知字体颜色：{color}，可选：{' / '.join(self.basic_tools.font_color_dict.keys())}")
                box.text_color = color
                applied["text_color"] = color
            if "font" in args and args["font"] is not None:
                wanted = str(args["font"]).strip()
                if wanted:
                    matched = None
                    if wanted in self.ttf_names:
                        matched = wanted
                    else:
                        for name in self.ttf_names:
                            if wanted.lower() in name.lower() or name.lower() in wanted.lower():
                                matched = name
                                break
                    if matched is None:
                        raise ValueError(f"找不到字体：{wanted}，可用字体：{'、'.join(self.ttf_names)}")
                    box.font = matched
                    applied["font"] = matched
                else:
                    box.font = ""
                    applied["font"] = ""
            if "auto_fit" in args and args["auto_fit"] is not None:
                box.auto_fit = bool(args["auto_fit"])
                applied["auto_fit"] = box.auto_fit
        except (TypeError, ValueError) as exc:
            return {"ok": False, "error": str(exc)}
        box.text = str(args["text"])
        applied["text_length"] = len(box.text)
        self._ai_sync_doc_ui(select_id=box.id)
        return {"ok": True, "box": self._ai_box_to_dict(box), "applied": applied}

    def _ai_create_box(self, args: dict) -> dict:
        project, error = self._ai_require_project()
        if error:
            return error
        try:
            page = int(args.get("page", 0) or 0)
            if not 0 <= page < project.page_count():
                raise ValueError(f"page 超出范围（0~{project.page_count() - 1}）")
            for key in ("x", "y", "w", "h"):
                if args.get(key) is None:
                    raise ValueError(f"缺少参数 {key}（单位为页面逻辑像素，页面宽高: {self._ai_document_summary()['page_size']}）")
            x = float(args["x"])
            y = float(args["y"])
            w = float(args["w"])
            h = float(args["h"])
            if w < 8 or h < 8:
                raise ValueError("w 和 h 必须大于等于 8 像素")
            text = args.get("text", "")
            if not isinstance(text, str):
                raise ValueError("text 必须是字符串")
            font = ""
            if args.get("font") is not None and str(args["font"]).strip():
                wanted = str(args["font"]).strip()
                matched = None
                if wanted in self.ttf_names:
                    matched = wanted
                else:
                    for name in self.ttf_names:
                        if wanted.lower() in name.lower() or name.lower() in wanted.lower():
                            matched = name
                            break
                if matched is None:
                    raise ValueError(f"找不到字体：{wanted}，可用字体：{'、'.join(self.ttf_names)}")
                font = matched
            font_size = int(args.get("font_size", 20) or 20)
            if not 6 <= font_size <= 200:
                raise ValueError("font_size 超出范围（6~200）")
            line_spacing = int(args.get("line_spacing", max(font_size, int(font_size * 1.5))) or max(font_size, int(font_size * 1.5)))
            if not 6 <= line_spacing <= 400:
                raise ValueError("line_spacing 超出范围（6~400）")
            line_spacing = max(line_spacing, font_size)
            align_map = {"left": "left", "center": "center", "right": "right", "左": "left", "居中": "center", "右": "right"}
            align = align_map.get(str(args.get("align", "left")).strip().lower())
            if align is None:
                raise ValueError("align 只能是 left / center / right")
            indent = int(args.get("paragraph_indent", 2))
            if not 0 <= indent <= 8:
                raise ValueError("paragraph_indent 超出范围（0~8）")
            color = str(args.get("text_color", "蓝黑")).strip()
            if color not in self.basic_tools.font_color_dict:
                raise ValueError(f"未知字体颜色：{color}，可选：{' / '.join(self.basic_tools.font_color_dict.keys())}")
            auto_fit = bool(args.get("auto_fit", True))
            name = args.get("name")
        except (TypeError, ValueError) as exc:
            return {"ok": False, "error": str(exc)}
        kwargs = dict(
            text=text, font=font, font_size=font_size, line_spacing=line_spacing,
            word_spacing=0, paragraph_indent=indent, align=align, text_color=color,
            padding=4, auto_fit=auto_fit,
        )
        if name:
            kwargs["name"] = str(name)
        box = project.add_box(page, x, y, w, h, **kwargs)
        self._ai_sync_doc_ui(select_id=box.id)
        return {"ok": True, "box": self._ai_box_to_dict(box)}

    def _ai_delete_box(self, args: dict) -> dict:
        project, error = self._ai_require_project()
        if error:
            return error
        key = self._ai_box_key(args)
        if not key:
            return {"ok": False, "error": "缺少 box_id（或 name），请先用 list_document_boxes 查看"}
        box = project.find_box(key)
        if box is None:
            return self._ai_box_not_found(key)
        removed = {"id": box.id, "name": box.name, "page": box.page}
        index = project.boxes.index(box)
        project.remove_box(box.id)
        if project.boxes:
            neighbor = project.boxes[min(index, len(project.boxes) - 1)]
            self._doc_selected_id = neighbor.id
        else:
            self._doc_selected_id = None
        self._ai_sync_doc_ui()
        return {"ok": True, "deleted": removed, "remaining": len(project.boxes)}

    def _ai_export_document(self, args: dict) -> dict:
        project, error = self._ai_require_project()
        if error:
            return error
        formats = args.get("formats") or ["png", "pdf"]
        if isinstance(formats, str):
            formats = [item.strip() for item in formats.split(",") if item.strip()]
        valid = {"png", "pdf", "long"}
        if not isinstance(formats, list) or not formats or any(str(f) not in valid for f in formats):
            return {"ok": False, "error": "formats 必须是数组且元素只能是 png / pdf / long"}
        formats = [str(f) for f in formats]
        try:
            scale = float(args.get("scale", float(self.combo_doc_scale.currentData() or 2.0)) or 2.0)
        except (TypeError, ValueError):
            return {"ok": False, "error": "scale 必须是数字"}
        if not 1.0 <= scale <= 4.0:
            return {"ok": False, "error": "scale 超出范围（1~4）"}
        prefix = str(args.get("prefix") or Path(project.path).stem or "document")
        self.set_status("AI 正在导出文档，请稍候…", "busy")
        try:
            result = project.export(
                self.output_root,
                formats=formats,
                scale=scale,
                style_params=self.collect_params(),
                prefix=prefix,
            )
        except Exception as exc:  # noqa: BLE001
            self.set_status(f"导出失败：{exc}", "error")
            return {"ok": False, "error": str(exc)}
        self._doc_last_result = result
        self.set_status(
            f"手写文档导出完成 · {result['pages']} 页 · 文字框 {result['boxes']} 个 · 输出目录：{result['dir']}",
            "success",
        )
        return {
            "ok": True,
            "dir": str(result["dir"]),
            "pages": result["pages"],
            "boxes": result["boxes"],
            "png": [str(p) for p in result["png"]],
            "pdf": str(result["pdf"]) if result["pdf"] else None,
            "long_image": str(result["long_image"]) if result["long_image"] else None,
            "warnings": result.get("warnings") or [],
        }

    def closeEvent(self, event):
        if self._worker is not None and self._worker.isRunning():
            self._worker.wait(5000)
        if self._doc_worker is not None and self._doc_worker.isRunning():
            self._doc_worker.wait(5000)
        if self._doc_load_worker is not None and self._doc_load_worker.isRunning():
            self._doc_load_worker.wait(5000)
        if self._ai_worker is not None and self._ai_worker.isRunning():
            self._ai_worker.wait(5000)
        if self.doc_project is not None:
            self.doc_project.close()
        self.preview_generator.template = None
        event.accept()


def main():
    if "--cli" in sys.argv:
        import cli

        sys.exit(cli.main([arg for arg in sys.argv[1:] if arg != "--cli"]))

    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    window = Windows()
    window.show()
    open_target = ""
    for arg in sys.argv[1:]:
        if not arg.startswith("--") and Path(arg).suffix.lower() in (".pdf", ".docx", ".doc"):
            open_target = arg
            break
    if open_target:
        QTimer.singleShot(50, lambda: window.load_document_async(open_target))
    if "--smoke-test" in sys.argv:
        # 开发/打包自检：启动后自动截图并退出（附带文档参数时等文档加载完成再截图）
        idx = sys.argv.index("--smoke-test")
        target = sys.argv[idx + 1] if idx + 1 < len(sys.argv) and not sys.argv[idx + 1].startswith("--") and Path(sys.argv[idx + 1]).suffix.lower() not in (".pdf", ".docx", ".doc") else ""
        started = time.time()

        def _snap():
            if open_target:
                busy = window._doc_load_worker is not None and window._doc_load_worker.isRunning()
                if (busy or window.doc_project is None) and time.time() - started < 30:
                    QTimer.singleShot(300, _snap)
                    return
            if target:
                window.grab().save(target)
            window.close()
            app.quit()

        QTimer.singleShot(2500 if not open_target else 900, _snap)
    sys.exit(app.exec())


if __name__ == "__main__":
    import multiprocessing

    multiprocessing.freeze_support()
    main()