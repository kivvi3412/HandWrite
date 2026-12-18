# -*- coding: utf-8 -*-
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtWidgets import QApplication
except Exception as exc:  # pragma: no cover
    QApplication = None
    IMPORT_ERROR = exc

import ai_client  # noqa: E402
from config import Config  # noqa: E402

SHORT_TEXT = "界面测试文本，验证预览与导出。"


def wait_until(app, predicate, timeout=30.0, step=0.02):
    deadline = time.time() + timeout
    while time.time() < deadline:
        app.processEvents()
        if predicate():
            return True
        time.sleep(step)
    return predicate()


@unittest.skipIf(QApplication is None, "PySide6 不可用")
class GuiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def setUp(self):
        from main import Windows

        self.window = Windows()
        self.window.show()
        self.window._loading = True
        self.window.textEdit_main.setPlainText(SHORT_TEXT)
        self.window.combo_resolution.setCurrentText("x1")
        self.window.checkBox_png.setChecked(True)
        self.window.checkBox_pdf.setChecked(False)
        self.window.checkBox_long.setChecked(False)
        self.window._loading = False
        self.window.refresh_preview()
        self.assertTrue(
            wait_until(self.app, lambda: len(self.window._preview_pixmaps) >= 1, 30),
            "预览未在超时时间内生成",
        )

    def tearDown(self):
        if self.window._worker is not None and self.window._worker.isRunning():
            self.window._worker.wait(10000)
        self.window.close()
        self.app.processEvents()

    def test_initial_preview_and_status(self):
        self.assertIn("预览已更新", self.window.label_main_status.text())
        self.assertGreaterEqual(self.window.page_number.count(), 1)
        self.assertEqual(self.window.page_number.currentText(), "1")
        self.assertIn("字数", self.window.label_char_count.text())
        self.assertEqual(self.window.label_preview_info.text(), "预览精度 x1")

    def test_paper_preset_and_custom(self):
        self.window.combo_paper_preset.setCurrentText("A4 纵向")
        self.assertEqual((self.window.spin_width.value(), self.window.spin_height.value()), (794, 1123))
        self.window.spin_width.setValue(600)
        self.assertEqual(self.window.combo_paper_preset.currentText(), "自定义")
        self.window.combo_paper_preset.setCurrentText("A4 横向")
        self.assertEqual((self.window.spin_width.value(), self.window.spin_height.value()), (1123, 794))

    def test_style_preset_and_custom(self):
        self.window.combo_style_preset.setCurrentText("工整")
        for widget in (
            self.window.spin_line_spacing_sigma,
            self.window.spin_font_size_sigma,
            self.window.spin_word_spacing_sigma,
            self.window.spin_perturb_x_sigma,
            self.window.spin_perturb_y_sigma,
            self.window.spin_perturb_theta_sigma,
        ):
            self.assertEqual(widget.value(), 0.0)
        self.window.spin_perturb_x_sigma.setValue(1.5)
        self.assertEqual(self.window.combo_style_preset.currentText(), "自定义")
        self.window.combo_style_preset.setCurrentText("自然（默认）")
        self.assertEqual(self.window.spin_perturb_x_sigma.value(), 1.0)

    def test_invalid_params_show_error_and_keep_preview(self):
        before = self.window.label_main_status.text()
        self.window.spin_font_size.setValue(100)  # 超过行距 70
        self.window.refresh_preview()
        self.assertIn("字体大小不能超过行距", self.window.label_main_status.text())
        self.assertEqual(self.window.label_main_status.property("kind"), "error")
        self.window.spin_font_size.setValue(30)
        self.window.refresh_preview()
        self.assertNotEqual(before, "")
        self.assertIn("预览已更新", self.window.label_main_status.text())

    def test_empty_text(self):
        self.window.textEdit_main.setPlainText("   ")
        self.window.refresh_preview()
        self.assertIn("请输入需要生成的文字内容", self.window.label_main_status.text())
        self.assertEqual(len(self.window._preview_pixmaps), 0)

    def test_seed_reroll_changes_seed(self):
        self.window.lineEdit_seed.setText("42")
        self.window._on_seed_edited()
        self.window.refresh_preview()
        self.assertIn("随机种子 42", self.window.label_main_status.text())
        self.window.lineEdit_seed.setText("")
        self.window.reroll()
        self.window.refresh_preview()
        self.assertIn("预览已更新", self.window.label_main_status.text())

    def test_import_text_helper_via_signal(self):
        # 直接测试文本变更后的字数统计
        self.window.textEdit_main.setPlainText("一二三 四")
        self.assertEqual(self.window.label_char_count.text(), "字数：4")

    def test_export_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.window.output_root = tmp
            self.window.lineEdit_seed.setText("123")
            self.window.combo_style_preset.setCurrentText("工整")
            self.window.export()
            self.assertFalse(self.window.pushButton_export.isEnabled())
            self.assertTrue(
                wait_until(self.app, lambda: self.window.pushButton_export.isEnabled(), 60),
                "导出未在超时时间内完成",
            )
            status = self.window.label_main_status.text()
            self.assertIn("导出完成", status)
            result = self.window._last_result
            self.assertIsNotNone(result)
            self.assertEqual(result["seed"], 123)
            for path in result["png"]:
                self.assertTrue(Path(path).is_file())

    def test_export_requires_format(self):
        self.window.checkBox_png.setChecked(False)
        self.window.export()
        self.assertIn("请至少选择一种导出格式", self.window.label_main_status.text())
        self.assertIsNone(self.window._worker)

    def test_config_apply_restores_widgets(self):
        params = self.window.collect_params()
        params.update(
            default_paper_x=794,
            default_paper_y=1123,
            default_font_size=28,
            default_line_spacing=64,
            default_paragraph_indent=2,
            default_background_style="横线",
            default_perturb_theta_sigma=0.08,
            default_seed=888,
            rate=2,
        )
        config = Config.from_params(params, export_png=True, export_pdf=True, export_long_image=False)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cfg.toml"
            self.assertTrue(config.save(str(path)))
            loaded = Config(str(path))
            self.window._apply_config(loaded)
        self.assertEqual(self.window.spin_width.value(), 794)
        self.assertEqual(self.window.spin_height.value(), 1123)
        self.assertEqual(self.window.spin_paragraph_indent.value(), 2)
        self.assertEqual(self.window.combo_background_style.currentText(), "横线")
        self.assertEqual(self.window.combo_paper_preset.currentText(), "A4 纵向")
        self.assertEqual(self.window.combo_style_preset.currentText(), "自定义")
        self.assertEqual(self.window.lineEdit_seed.text(), "888")
        self.assertEqual(self.window.combo_resolution.currentText(), "x2")
        self.assertTrue(self.window.checkBox_pdf.isChecked())
        self.assertFalse(self.window.checkBox_long.isChecked())

    # ------------------------------------------------------------ AI 相关
    def test_ai_provider_switch_updates_defaults(self):
        combo = self.window.combo_ai_provider
        index = combo.findData("deepseek")
        self.assertGreaterEqual(index, 0)
        combo.setCurrentIndex(index)
        self.assertEqual(self.window.lineEdit_ai_base_url.text(), "https://api.deepseek.com/v1")
        self.assertEqual(self.window.combo_ai_model.currentText(), "deepseek-chat")
        combo.setCurrentIndex(combo.findData("ollama"))
        self.assertEqual(self.window.lineEdit_ai_base_url.text(), "http://localhost:11434/v1")
        self.assertFalse(self.window.combo_ai_model.currentText() == "")

    def test_ai_state_and_tool_errors(self):
        state = self.window._ai_get_state()
        for key in ("text", "params", "fonts", "paper_presets", "style_presets", "text_colors", "background_styles"):
            self.assertIn(key, state)
        self.assertEqual(state["params"]["font"], self.window.ttf_names[0])
        self.assertIn("A4 纵向", state["paper_presets"])

        bad = self.window._ai_set_config({"font": "不存在的字体"})
        self.assertFalse(bad["ok"])
        self.assertIn("找不到字体", bad["error"])
        bad = self.window._ai_set_config({"unknown_key": 1})
        self.assertFalse(bad["ok"])
        bad = self.window._ai_set_style({"preset": "疯狂"})
        self.assertFalse(bad["ok"])
        bad = self.window._ai_set_text({"text": "   "})
        self.assertFalse(bad["ok"])
        bad = self.window._ai_export({"formats": ["docx"]})
        self.assertFalse(bad["ok"])

        ok = self.window._ai_set_config({"paper_preset": "A4 纵向", "text_color": "蓝黑", "rate": 1, "seed": 31})
        self.assertTrue(ok["ok"], ok)
        self.assertEqual(self.window.combo_paper_preset.currentText(), "A4 纵向")
        self.assertEqual(self.window.combo_char_color.currentText(), "蓝黑")
        self.assertEqual(self.window.lineEdit_seed.text(), "31")
        ok = self.window._ai_set_style({"preset": "自然"})
        self.assertTrue(ok["ok"], ok)
        self.assertEqual(self.window.combo_style_preset.currentText(), "自然（默认）")

    def test_ai_send_requires_key(self):
        combo = self.window.combo_ai_provider
        combo.setCurrentIndex(combo.findData("deepseek"))
        self.window.lineEdit_ai_key.clear()
        self.window.textEdit_ai_prompt.setPlainText("帮我排版")
        with mock.patch.object(ai_client, "read_dotenv", return_value={}):
            with mock.patch.dict(os.environ, {}, clear=True):
                self.window.ai_send()
        self.assertIn("API Key", self.window.label_main_status.text())
        self.assertIsNone(self.window._ai_worker)

    def test_ai_send_without_prompt(self):
        self.window.textEdit_ai_prompt.setPlainText("  ")
        self.window.ai_send()
        self.assertIn("请先在 AI 页签输入指令", self.window.label_main_status.text())

    def test_ai_full_flow_with_tool_calls(self):
        responses = [
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "c1",
                        "type": "function",
                        "function": {"name": "set_text", "arguments": json.dumps({"text": "AI 写好的手写稿。\n第二段。", "paragraph_indent": 2}, ensure_ascii=False)},
                    },
                    {
                        "id": "c2",
                        "type": "function",
                        "function": {
                            "name": "set_config",
                            "arguments": json.dumps(
                                {
                                    "paper_preset": "A4 纵向",
                                    "font_size": 22,
                                    "line_spacing": 40,
                                    "rate": 1,
                                    "background_style": "横线",
                                    "background_color": "米黄",
                                    "text_color": "蓝黑",
                                    "seed": 77,
                                },
                                ensure_ascii=False,
                            ),
                        },
                    },
                    {
                        "id": "c3",
                        "type": "function",
                        "function": {"name": "set_style", "arguments": json.dumps({"preset": "工整"}, ensure_ascii=False)},
                    },
                    {
                        "id": "c4",
                        "type": "function",
                        "function": {"name": "export", "arguments": json.dumps({"formats": ["png"]})},
                    },
                ],
            },
            {"role": "assistant", "content": "已完成：改写正文并用 A4 横线米黄纸导出 PNG。"},
        ]
        fake_calls = []

        class FakeClient:
            def chat(self, messages, model=None, tools=None, temperature=0.6):
                fake_calls.append(messages[-1])
                return responses.pop(0)

        fake = FakeClient()
        with tempfile.TemporaryDirectory() as tmp:
            self.window.output_root = tmp
            combo = self.window.combo_ai_provider
            combo.setCurrentIndex(combo.findData("deepseek"))
            self.window.lineEdit_ai_key.setText("test-key")
            self.window.textEdit_ai_prompt.setPlainText("把正文改成两段，用 A4 横线米黄纸蓝黑墨水工整风格导出 PNG")
            with mock.patch.object(ai_client.AIClient, "chat", autospec=True, side_effect=lambda self, **kw: fake.chat(**kw)):
                self.window.ai_send()
                self.assertFalse(self.window.pushButton_ai_send.isEnabled())
                finished = wait_until(
                    self.app,
                    lambda: self.window._ai_worker is not None
                    and self.window._ai_worker.isFinished()
                    and self.window.pushButton_ai_send.isEnabled(),
                    60,
                )
                self.assertTrue(finished, "AI 流程未在超时时间内完成")
                self.app.processEvents()
            self.assertEqual(self.window.textEdit_main.toPlainText(), "AI 写好的手写稿。\n第二段。")
            self.assertEqual(self.window.spin_paragraph_indent.value(), 2)
            self.assertEqual(self.window.combo_paper_preset.currentText(), "A4 纵向")
            self.assertEqual(self.window.combo_style_preset.currentText(), "工整")
            self.assertEqual(self.window.combo_background_style.currentText(), "横线")
            self.assertEqual(self.window.combo_background_color.currentText(), "米黄")
            self.assertEqual(self.window.combo_char_color.currentText(), "蓝黑")
            self.assertEqual(self.window.combo_resolution.currentText(), "x1")
            self.assertEqual(self.window.lineEdit_seed.text(), "77")
            self.assertIsNotNone(self.window._last_result)
            self.assertEqual(self.window._last_result["seed"], 77)
            self.assertTrue(Path(self.window._last_result["png"][0]).is_file())
            # 对话记录与状态
            self.assertIn(("assistant", "已完成：改写正文并用 A4 横线米黄纸导出 PNG。"), self.window.ai_transcript)
            self.assertTrue(any(role == "tool" and "export" in text for role, text in self.window.ai_transcript))
            self.assertEqual(len(self.window.ai_history), 2)
            self.assertIn("AI 已完成操作", self.window.label_main_status.text())
            self.assertTrue(
                any(role == "tool" and "成功 → " in text for role, text in self.window.ai_transcript),
                "工具日志应包含导出成功与输出目录",
            )
            # 导出格式切换为 PNG 以外的组合也应能工作：清空对话
            self.window.ai_clear()
            self.assertEqual(self.window.ai_history, [])
            self.assertEqual(self.window.textBrowser_ai_log.toPlainText(), "")

    def test_ai_send_failure_reports_error(self):
        combo = self.window.combo_ai_provider
        combo.setCurrentIndex(combo.findData("ollama"))
        self.window.textEdit_ai_prompt.setPlainText("你好")

        def boom(self, **kwargs):
            raise ai_client.AIError("接口返回 HTTP 401（API Key 无效或未填写）：bad key")

        with mock.patch.object(ai_client.AIClient, "chat", autospec=True, side_effect=boom):
            self.window.ai_send()
            finished = wait_until(
                self.app,
                lambda: self.window._ai_worker is not None
                and self.window._ai_worker.isFinished()
                and self.window.pushButton_ai_send.isEnabled(),
                30,
            )
            self.assertTrue(finished)
            self.app.processEvents()
        self.assertIn("AI 调用失败", self.window.label_main_status.text())
        self.assertIn("401", self.window.label_main_status.text())
        roles = [role for role, _ in self.window.ai_transcript]
        self.assertEqual(roles[-1], "error")


if __name__ == "__main__":
    unittest.main()