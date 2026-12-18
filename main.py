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
from PySide6.QtCore import QEventLoop, QThread, QTimer, QUrl, Qt, Signal
from PySide6.QtGui import QDesktopServices, QIcon, QImage, QKeySequence, QPixmap, QShortcut, QTextCursor
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QGraphicsPixmapItem, QGraphicsScene

from QT_GUI.qt_gui import Ui_Form
from ai_client import AIClient, AIError, PROVIDERS, api_key_source, get_provider, resolve_api_key, run_agent_loop
from config import Config
from core import DEFAULT_PARAMS, handwrite_generator, validate_params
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

        icon_file = resource_path("icon/icon.jpeg")
        if icon_file.is_file():
            self.setWindowIcon(QIcon(str(icon_file)))

        self.preview_timer = QTimer(self)
        self.preview_timer.setSingleShot(True)
        self.preview_timer.setInterval(400)
        self.preview_timer.timeout.connect(self.refresh_preview)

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
        QShortcut(QKeySequence("Ctrl+E"), self, activated=self.export)
        QShortcut(QKeySequence("Ctrl+S"), self, activated=self.save_config)
        QShortcut(QKeySequence("F5"), self, activated=self.refresh_preview)
        QShortcut(QKeySequence("Ctrl+Return"), self, activated=self.ai_send)
        QShortcut(QKeySequence("Ctrl+Enter"), self, activated=self.ai_send)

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
        if not self._preview_pixmaps:
            return
        index = self.page_number.currentIndex() + delta
        if 0 <= index < len(self._preview_pixmaps):
            self.page_number.setCurrentIndex(index)

    def _show_current_page(self, index):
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
        if self._preview_pixmaps:
            self._show_current_page(self.page_number.currentIndex())

    def refresh_preview(self):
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
        self.refresh_preview()
        self.set_status("AI 已完成操作", "success")

    def _on_ai_failed(self, message: str):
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
                "rate": params["rate"],
                "seed": self._ai_effective_seed(),
                "style_preset": self.combo_style_preset.currentText(),
                "paper_preset": self.combo_paper_preset.currentText(),
            },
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

    def closeEvent(self, event):
        if self._worker is not None and self._worker.isRunning():
            self._worker.wait(5000)
        if self._ai_worker is not None and self._ai_worker.isRunning():
            self._ai_worker.wait(5000)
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
    if "--smoke-test" in sys.argv:
        # 开发/打包自检：启动后自动截图并退出
        target = sys.argv[sys.argv.index("--smoke-test") + 1] if sys.argv.index("--smoke-test") + 1 < len(sys.argv) else ""

        def _snap():
            window.grab().save(target)
            window.close()
            app.quit()

        QTimer.singleShot(2500, _snap)
    sys.exit(app.exec())


if __name__ == "__main__":
    import multiprocessing

    multiprocessing.freeze_support()
    main()