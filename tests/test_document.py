# -*- coding: utf-8 -*-
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import fitz  # noqa: E402
from PIL import Image  # noqa: E402
from docx import Document as NewDocx  # noqa: E402
from docx.shared import Cm  # noqa: E402

from document import (  # noqa: E402
    DocumentError,
    DocumentProject,
    TextBox,
    fit_box_font,
    render_box,
    resolve_font_path,
)
from handwriting import count_fitting_lines, measure_lines  # noqa: E402
from core import DEFAULT_PARAMS  # noqa: E402


def make_pdf(path: Path) -> Path:
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 72), "HandWrite PDF fixture 2026")
    page2 = doc.new_page(width=595, height=842)
    page2.insert_text((72, 72), "Page two")
    doc.save(str(path))
    doc.close()
    return path


def make_docx(path: Path) -> Path:
    doc = NewDocx()
    section = doc.sections[0]
    section.page_width = Cm(21)
    section.page_height = Cm(29.7)
    doc.add_paragraph("HandWrite DOCX fixture 12345")
    doc.add_paragraph("第二段：用于验证 Word 解析与渲染。")
    doc.save(str(path))
    return path


class DocumentEngineTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_textbox_roundtrip(self):
        box = TextBox(id="b1", name="文本框 1", page=0, x=10, y=20, w=120, h=60, text="你好", font_size=18)
        again = TextBox.from_dict({"id": "x", "name": "N", "page": "1", "x": "3.5", "y": "4", "w": 50, "h": 30, "text": "t", "unknown": 1})
        self.assertEqual(box.to_dict()["text"], "你好")
        self.assertEqual(again.page, 1)
        self.assertEqual(again.x, 3.5)
        self.assertFalse(hasattr(again, "unknown"))

    def test_load_pdf_pages_and_size(self):
        pdf = make_pdf(self.root / "sample.pdf")
        project = DocumentProject.load(str(pdf))
        self.assertEqual(project.kind, "pdf")
        self.assertEqual(project.page_count(), 2)
        width, height = project.page_size(0)
        self.assertAlmostEqual(width, 595 * 96 / 72, delta=1.0)
        self.assertAlmostEqual(height, 842 * 96 / 72, delta=1.0)
        self.assertIn("HandWrite PDF fixture", project.document_text)
        base = project.render_base_page(0, scale=1.0)
        self.assertEqual(base.mode, "RGB")
        self.assertAlmostEqual(base.width, width, delta=1.5)
        project.close()

    def test_unsupported_and_missing(self):
        with self.assertRaises(DocumentError):
            DocumentProject.load(str(self.root / "missing.pdf"))
        bad = self.root / "old.doc"
        bad.write_bytes(b"not a doc")
        with self.assertRaises(DocumentError) as ctx:
            DocumentProject.load(str(bad))
        self.assertIn(".docx", str(ctx.exception))
        txt = self.root / "a.txt"
        txt.write_text("hello", encoding="utf-8")
        with self.assertRaises(DocumentError) as ctx2:
            DocumentProject.load(str(txt))
        self.assertIn("不支持", str(ctx2.exception))

    def test_box_management_and_state(self):
        project = DocumentProject.load(str(make_pdf(self.root / "b.pdf")))
        box1 = project.add_box(0, 40, 60, 200, 80, text="第一框", seed=11)
        box2 = project.add_box(1, 30, 30, 150, 50, text="第二框", seed=22, name="自定义名")
        self.assertEqual(len(project.boxes), 2)
        self.assertEqual(project.find_box(box1.id).text, "第一框")
        self.assertEqual(project.find_box("自定义名").id, box2.id)
        self.assertEqual(len(project.boxes_on_page(1)), 1)
        # 越界坐标会被限制在页面内
        clamped = project.add_box(0, 9999, 9999, 500, 500, text="边界")
        self.assertLessEqual(clamped.x + clamped.w, project.page_size(0)[0] + 1e-6)
        self.assertLessEqual(clamped.y + clamped.h, project.page_size(0)[1] + 1e-6)
        state_file = self.root / "boxes.json"
        project.save_state(str(state_file))
        self.assertTrue(state_file.is_file())

        project2 = DocumentProject.load(str(make_pdf(self.root / "b2.pdf")))
        project2.load_state(str(state_file))
        self.assertEqual(len(project2.boxes), len(project.boxes))
        self.assertEqual(project2.boxes[1].name, "自定义名")
        self.assertIsNotNone(project2.find_box(project2.boxes[0].id))
        self.assertTrue(project2.remove_box(project2.boxes[0].id))
        self.assertFalse(project2.remove_box("不存在"))
        project.close()
        project2.close()

    def test_fit_font_and_render_box(self):
        font_path = resolve_font_path("", DEFAULT_PARAMS)
        box = TextBox(id="fit", name="适配", page=0, x=0, y=0, w=120, h=60, text="自动缩放测试文本。", font_size=24, line_spacing=36)
        fs, ls, fits = fit_box_font(box, DEFAULT_PARAMS)
        self.assertLessEqual(fs, 24)
        self.assertGreaterEqual(fs, 6)
        self.assertGreaterEqual(ls, fs)
        self.assertTrue(fits)
        info = render_box(box, DEFAULT_PARAMS, scale=1.0)
        self.assertEqual(info.image.mode, "RGBA")
        self.assertEqual(info.image.size, (120, 60))
        self.assertGreater(info.image.getchannel("A").getextrema()[1], 0)

        tiny = TextBox(id="tiny", name="超长", page=0, x=0, y=0, w=36, h=20, text="很多很多文字" * 8, font_size=20, line_spacing=30, padding=1)
        fs2, _ls2, fits2 = fit_box_font(tiny, DEFAULT_PARAMS)
        self.assertLess(fs2, 20)
        self.assertFalse(fits2)
        info2 = render_box(tiny, DEFAULT_PARAMS, scale=1.0)
        self.assertFalse(info2.fits)

        empty = TextBox(id="empty", name="空", page=0, x=0, y=0, w=80, h=40, text="  ")
        info3 = render_box(empty, DEFAULT_PARAMS, scale=1.0)
        self.assertEqual(info3.image.getchannel("A").getextrema()[1], 0)
        _ = font_path
        # measure_lines / count_fitting_lines 与自动缩放一致
        lines = measure_lines("自动缩放测试文本。", width=120, font_path=font_path, font_size=fs, word_spacing=0, margins=(0, 0, 0, 0))
        self.assertLessEqual(len(lines), count_fitting_lines(60, fs, ls, (0, 0, 0, 0)))

    def test_pdf_compose_and_export(self):
        project = DocumentProject.load(str(make_pdf(self.root / "export.pdf")))
        project.add_box(0, 60, 90, 300, 120, text="Hello 手写合成测试\n第二行文本", text_color="蓝色", seed=7)
        project.add_box(1, 60, 90, 240, 80, text="第二页内容", seed=8)
        base = project.render_base_page(0, scale=1.0)
        composed = project.render_page(0, scale=1.0, with_boxes=True, style_params=DEFAULT_PARAMS)
        self.assertEqual(base.size, composed.size)
        self.assertNotEqual(base.tobytes(), composed.tobytes())
        result = project.export(self.root / "out", formats=("png", "pdf"), scale=1.0, style_params=DEFAULT_PARAMS, prefix="demo")
        self.assertEqual(result["pages"], 2)
        self.assertEqual(result["boxes"], 2)
        self.assertEqual(len(result["png"]), 2)
        for png in result["png"]:
            self.assertTrue(Path(png).is_file())
            with Image.open(png) as img:
                self.assertGreater(img.width, 600)
        self.assertTrue(Path(result["pdf"]).is_file())
        self.assertGreater(Path(result["pdf"]).stat().st_size, 1000)
        self.assertEqual(result["warnings"], [])
        project.close()

    def test_export_empty_box_warning(self):
        project = DocumentProject.load(str(make_pdf(self.root / "warn.pdf")))
        project.add_box(0, 20, 20, 30, 20, text="非常长的文字" * 20, auto_fit=True, font_size=20, line_spacing=30)
        result = project.export(self.root / "out2", formats=("png",), scale=1.0, style_params=DEFAULT_PARAMS)
        self.assertTrue(result["warnings"])
        self.assertIn("文字框", result["warnings"][0])
        project.close()

    def test_docx_load_render_and_export(self):
        docx_path = make_docx(self.root / "sample.docx")
        project = DocumentProject.load(str(docx_path))
        self.assertEqual(project.kind, "docx")
        self.assertGreaterEqual(project.page_count(), 1)
        width, height = project.page_size(0)
        self.assertAlmostEqual(width, 793.7, delta=2.0)
        self.assertAlmostEqual(height, 1122.5, delta=2.0)
        self.assertIn("HandWrite DOCX fixture", project.document_text)
        base = project.render_base_page(0, scale=1.0)
        self.assertEqual(base.size, (round(width), round(height)))
        project.add_box(0, 90, 180, 500, 160, text="在 Word 页面上框选文字框并写入手写内容。", seed=5)
        composed = project.render_page(0, scale=1.0, with_boxes=True, style_params=DEFAULT_PARAMS)
        self.assertEqual(base.size, composed.size)
        self.assertNotEqual(base.tobytes(), composed.tobytes())
        result = project.export(self.root / "docx_out", formats=("png", "pdf"), scale=1.0, style_params=DEFAULT_PARAMS, prefix="word")
        self.assertGreaterEqual(result["pages"], 1)
        self.assertEqual(len(result["png"]), result["pages"])
        self.assertTrue(Path(result["pdf"]).is_file())
        project.close()

    def test_cli_doc_mode(self):
        import cli

        pdf = make_pdf(self.root / "cli.pdf")
        boxes_file = self.root / "boxes.json"
        project = DocumentProject.load(str(pdf))
        project.add_box(0, 50, 120, 280, 100, text="CLI 文档模式测试", seed=3)
        project.add_box(1, 50, 120, 200, 70, text="第二页", seed=4)
        project.save_state(str(boxes_file))
        project.close()
        out_dir = self.root / "cli_out"
        result_json = self.root / "result.json"
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = cli.main([
                "--doc", str(pdf), "--boxes", str(boxes_file), "--formats", "png,pdf",
                "--doc-scale", "1", "-o", str(out_dir), "--doc-prefix", "cli",
                "--result-json", str(result_json),
            ])
        self.assertEqual(code, 0, stderr.getvalue())
        summary = json.loads(result_json.read_text(encoding="utf-8"))
        self.assertEqual(summary["pages"], 2)
        self.assertEqual(summary["boxes"], 2)
        self.assertEqual(len(summary["png"]), 2)
        self.assertTrue(Path(summary["pdf"]).is_file())
        self.assertTrue(Path(summary["png"][0]).name.startswith("cli_"))

    def test_cli_doc_mode_bad_formats_and_missing(self):
        import cli

        pdf = make_pdf(self.root / "bad.pdf")
        err = io.StringIO()
        with redirect_stdout(io.StringIO()), redirect_stderr(err):
            code = cli.main(["--doc", str(pdf), "--formats", "gif", "-o", str(self.root / "o")])
        self.assertEqual(code, 2)
        with redirect_stdout(io.StringIO()), redirect_stderr(err):
            code = cli.main(["--doc", str(self.root / "none.docx"), "-o", str(self.root / "o")])
        self.assertEqual(code, 2)
        with redirect_stdout(io.StringIO()), redirect_stderr(err):
            code = cli.main(["--doc", str(pdf), "--doc-scale", "9", "-o", str(self.root / "o")])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()