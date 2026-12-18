# -*- coding: utf-8 -*-
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtWidgets import QApplication
except Exception as exc:  # pragma: no cover
    QApplication = None
    IMPORT_ERROR = exc

import fitz  # noqa: E402


def make_pdf(path: Path, pages: int = 2) -> Path:
    doc = fitz.open()
    for i in range(pages):
        page = doc.new_page(width=595, height=842)
        page.insert_text((72, 72), f"Document fixture page {i + 1}")
    doc.save(str(path))
    doc.close()
    return path


@unittest.skipIf(QApplication is None, "PySide6 不可用")
class DocGuiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def setUp(self):
        from main import Windows

        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.window = Windows()
        self.window.output_root = str(self.root / "outputs")
        self.window.show()
        self.app.processEvents()

    def tearDown(self):
        if self.window._doc_worker is not None and self.window._doc_worker.isRunning():
            self.window._doc_worker.wait(15000)
        self.window.close()
        self.app.processEvents()
        self.tmp.cleanup()

    def _load_pdf(self, pages: int = 2):
        pdf = make_pdf(self.root / "doc.pdf", pages)
        ok = self.window.load_document(str(pdf))
        self.assertTrue(ok)
        self.app.processEvents()

    def test_mode_switch_without_document(self):
        self.assertEqual(self.window._mode, "handwrite")
        self.window._switch_mode("document")
        self.assertEqual(self.window._mode, "document")
        self.assertTrue(self.window.pushButton_mode_document.isChecked())
        self.assertFalse(self.window.pushButton_mode_handwrite.isChecked())
        self.assertEqual(self.window.panel_stack.currentIndex(), 1)
        self.assertEqual(self.window.preview_stack.currentIndex(), 1)
        self.assertIn("导入", self.window.label_main_status.text())
        self.assertFalse(self.window.pushButton_doc_export.isEnabled())
        self.assertEqual(self.window.label_page_count.text(), "共 0 页")
        self.window._switch_mode("handwrite")
        self.assertEqual(self.window.panel_stack.currentIndex(), 0)

    def test_load_document_and_navigation(self):
        self._load_pdf(2)
        self.assertEqual(self.window._mode, "document")
        self.assertEqual(self.window.doc_project.page_count(), 2)
        self.assertEqual(self.window.label_doc_pages.text(), "2 页")
        self.assertEqual(self.window.page_number.count(), 2)
        self.assertEqual(self.window.page_number.currentText(), "1")
        self.assertTrue(self.window.pushButton_doc_export.isEnabled())
        self.assertIsNotNone(self.window._doc_composite)
        self.assertIn("已导入", self.window.label_main_status.text())
        self.window._step_page(1)
        self.assertEqual(self.window._doc_page_index, 1)
        self.assertEqual(self.window.page_number.currentText(), "2")
        self.assertTrue(self.window.pushButton_prev.isEnabled())
        self.assertFalse(self.window.pushButton_next.isEnabled())
        self.window._step_page(-1)
        self.assertEqual(self.window._doc_page_index, 0)

    def test_create_multiple_boxes_edit_move_delete(self):
        self._load_pdf(2)
        w = self.window
        w._on_canvas_box_created(0, 60, 90, 260, 110)
        self.assertEqual(len(w.doc_project.boxes), 1)
        first = w.doc_project.boxes[0]
        self.assertEqual(w._doc_selected_id, first.id)
        self.assertTrue(w.textEdit_box_text.isEnabled())
        w.textEdit_box_text.setPlainText("第一段手写内容。\n第二段内容。")
        self.assertEqual(first.text, "第一段手写内容。\n第二段内容。")
        w.spin_box_font_size.setValue(26)
        self.assertEqual(first.font_size, 26)
        w.combo_box_align.setCurrentIndex(1)
        self.assertEqual(first.align, "center")
        w.combo_box_color.setCurrentText("蓝色")
        self.assertEqual(first.text_color, "蓝色")
        w.checkBox_box_autofit.setChecked(False)
        self.assertFalse(first.auto_fit)
        w.refresh_document_preview()
        self.assertIsNotNone(w._doc_composite)
        self.assertGreater(w._doc_composite.width, 100)

        # 第二个文字框（与第一个不同页也可以）
        w._on_canvas_box_created(1, 80, 140, 220, 90)
        self.assertEqual(len(w.doc_project.boxes), 2)
        second = w.doc_project.boxes[1]
        self.assertEqual(w._doc_page_index, 1)
        self.assertEqual(w._doc_selected_id, second.id)
        w.textEdit_box_text.setPlainText("第二页的文字框")
        self.assertEqual(second.text, "第二页的文字框")
        self.assertEqual(w.listWidget_boxes.count(), 2)
        self.assertIn("共 2 个", w.label_doc_box_count.text())

        # 在列表中切回第一个文字框，页面自动跳转
        w.listWidget_boxes.setCurrentRow(0)
        self.assertEqual(w._doc_selected_id, first.id)
        self.assertEqual(w._doc_page_index, 0)
        self.assertEqual(w.textEdit_box_text.toPlainText(), "第一段手写内容。\n第二段内容。")

        # 移动 / 缩放
        w._on_canvas_box_modified(first.id, 75, 120, 300, 130)
        self.assertEqual((first.x, first.y, first.w, first.h), (75.0, 120.0, 300.0, 130.0))
        # 越界会被钳制
        w._on_canvas_box_modified(first.id, -50, -20, 5000, 5000)
        self.assertGreaterEqual(first.x, 0.0)
        self.assertLessEqual(first.x + first.w, w.doc_project.page_size(0)[0] + 1e-6)

        # 复制与删除
        w.duplicate_selected_box()
        self.assertEqual(len(w.doc_project.boxes), 3)
        self.assertTrue(w._doc_selected_id)
        copied = w._find_box(w._doc_selected_id)
        self.assertIn("副本", copied.name)
        self.assertEqual(copied.text, first.text)
        w.delete_selected_box()
        self.assertEqual(len(w.doc_project.boxes), 2)
        w._on_canvas_box_selected(second.id)
        self.assertEqual(w._doc_selected_id, second.id)
        w._on_canvas_box_delete(second.id)
        self.assertEqual(len(w.doc_project.boxes), 1)
        self.assertEqual(w.listWidget_boxes.count(), 1)

        # 换笔迹会更新 seed
        old_seed = first.seed
        w._on_canvas_box_selected(first.id)
        w.reroll_selected_box()
        self.assertNotEqual(first.seed, old_seed)

    def test_save_and_load_boxes_json(self):
        self._load_pdf(1)
        w = self.window
        w._on_canvas_box_created(0, 50, 80, 240, 90)
        w.textEdit_box_text.setPlainText("配置持久化测试")
        boxes_file = self.root / "boxes.json"
        w.doc_project.save_state(str(boxes_file))
        data = json.loads(boxes_file.read_text(encoding="utf-8"))
        self.assertEqual(len(data["boxes"]), 1)
        self.assertEqual(data["boxes"][0]["text"], "配置持久化测试")

        # 清空后通过 load_boxes_file 重新载入
        w.delete_selected_box()
        self.assertEqual(len(w.doc_project.boxes), 0)
        self.assertTrue(w.load_boxes_file(str(boxes_file)))
        self.assertEqual(len(w.doc_project.boxes), 1)
        self.assertEqual(w.doc_project.boxes[0].text, "配置持久化测试")
        self.assertEqual(w._doc_selected_id, w.doc_project.boxes[0].id)
        self.assertEqual(w.listWidget_boxes.count(), 1)

        bad = self.root / "bad.json"
        bad.write_text("{not json", encoding="utf-8")
        self.assertFalse(w.load_boxes_file(str(bad)))
        self.assertIn("失败", w.label_main_status.text())

    def test_ai_document_tools(self):
        self._load_pdf(2)
        w = self.window
        state = w._ai_get_state()
        self.assertIsNotNone(state["document"])
        self.assertEqual(state["document"]["pages"], 2)
        self.assertIn("slant", state["params"])
        self.assertIn("clarity", state["params"])

        payload = {"name": "create_box", "args": {"page": 0, "x": 60, "y": 100, "w": 260, "h": 100, "text": "AI 新建文本", "name": "AI 框"}}
        w._execute_ai_tool(payload)
        result = payload["result"]
        self.assertTrue(result["ok"], result)
        self.assertEqual(len(w.doc_project.boxes), 1)
        self.assertEqual(w.label_doc_name.text(), "doc.pdf")

        payload = {"name": "list_document_boxes", "args": {}}
        w._execute_ai_tool(payload)
        listed = payload["result"]
        self.assertTrue(listed["ok"])
        self.assertEqual(len(listed["boxes"]), 1)
        self.assertEqual(listed["boxes"][0]["name"], "AI 框")

        payload = {"name": "set_box_text", "args": {"box_id": "AI 框", "text": "AI 改写后的内容", "font_size": 24, "align": "center"}}
        w._execute_ai_tool(payload)
        changed = payload["result"]
        self.assertTrue(changed["ok"], changed)
        box = w.doc_project.boxes[0]
        self.assertEqual(box.text, "AI 改写后的内容")
        self.assertEqual(box.font_size, 24)
        self.assertEqual(box.align, "center")
        self.assertEqual(w.textEdit_box_text.toPlainText(), "AI 改写后的内容")

        payload = {"name": "set_box_text", "args": {"box_id": "不存在", "text": "x"}}
        w._execute_ai_tool(payload)
        self.assertFalse(payload["result"]["ok"])

        payload = {"name": "set_box_text", "args": {"box_id": box.id, "text": "x", "font_size": 999}}
        w._execute_ai_tool(payload)
        self.assertFalse(payload["result"]["ok"])
        self.assertEqual(box.text, "AI 改写后的内容")

        payload = {"name": "create_box", "args": {"page": 5, "x": 10, "y": 10, "w": 50, "h": 40}}
        w._execute_ai_tool(payload)
        self.assertFalse(payload["result"]["ok"])

        payload = {"name": "create_box", "args": {"page": 1, "x": 50, "y": 80, "w": 200, "h": 80, "text": "第二框"}}
        w._execute_ai_tool(payload)
        self.assertTrue(payload["result"]["ok"])
        self.assertEqual(len(w.doc_project.boxes), 2)

        payload = {"name": "export_document", "args": {"formats": ["png"], "scale": 1.0}}
        w._execute_ai_tool(payload)
        exported = payload["result"]
        self.assertTrue(exported["ok"], exported)
        self.assertEqual(exported["pages"], 2)
        self.assertEqual(exported["boxes"], 2)
        self.assertEqual(len(exported["png"]), 2)
        for item in exported["png"]:
            self.assertTrue(Path(item).is_file())

        payload = {"name": "delete_box", "args": {"box_id": box.id}}
        w._execute_ai_tool(payload)
        self.assertTrue(payload["result"]["ok"])
        self.assertEqual(len(w.doc_project.boxes), 1)

    def test_ai_document_tools_without_document(self):
        w = self.window
        payload = {"name": "list_document_boxes", "args": {}}
        w._execute_ai_tool(payload)
        self.assertFalse(payload["result"]["ok"])
        self.assertIn("导入", payload["result"]["error"])
        payload = {"name": "create_box", "args": {"page": 0, "x": 1, "y": 1, "w": 50, "h": 50}}
        w._execute_ai_tool(payload)
        self.assertFalse(payload["result"]["ok"])
        self.assertIsNone(w._ai_get_state()["document"])

    def test_export_document_worker(self):
        self._load_pdf(1)
        w = self.window
        w.combo_doc_scale.setCurrentIndex(0)  # x1.5
        w._on_canvas_box_created(0, 60, 90, 260, 100)
        w.textEdit_box_text.setPlainText("导出线程测试")
        w.app = self.app
        w.export_document()
        deadline = 30.0
        import time

        start = time.time()
        while w._doc_worker is not None and w._doc_worker.isRunning() and time.time() - start < deadline:
            self.app.processEvents()
            time.sleep(0.02)
        self.app.processEvents()
        self.assertIsNotNone(w._doc_last_result)
        summary = w._doc_last_result
        self.assertEqual(summary["pages"], 1)
        self.assertEqual(summary["boxes"], 1)
        self.assertTrue(Path(summary["png"][0]).is_file())
        self.assertTrue(Path(summary["pdf"]).is_file())
        self.assertIn("导出完成", w.label_main_status.text())
        self.assertTrue(w.pushButton_doc_export.isEnabled())

    def test_drop_text_file_imports(self):
        from PySide6.QtCore import QMimeData, QPointF, QUrl
        from PySide6.QtGui import QDropEvent
        from PySide6.QtCore import Qt

        w = self.window
        txt = self.root / "drop.txt"
        txt.write_text("拖入的文本内容", encoding="utf-8")
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(txt))])
        event = QDropEvent(QPointF(10, 10), Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        w.dropEvent(event)
        self.assertEqual(w._mode, "handwrite")
        self.assertEqual(w.textEdit_main.toPlainText(), "拖入的文本内容")


if __name__ == "__main__":
    unittest.main()