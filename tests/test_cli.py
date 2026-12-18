# -*- coding: utf-8 -*-
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import cli  # noqa: E402


def run_cli(args):
    stdout, stderr = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = cli.main(args)
    return code, stdout.getvalue(), stderr.getvalue()


class CliTest(unittest.TestCase):
    def test_list_fonts_and_presets(self):
        code, out, _ = run_cli(["--list-fonts"])
        self.assertEqual(code, 0)
        self.assertIn("[0]", out)
        code, out, _ = run_cli(["--list-presets"])
        self.assertEqual(code, 0)
        self.assertIn("A4 纵向", out)
        self.assertIn("自然（默认）", out)

    def test_generate_from_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, out, err = run_cli(
                [
                    "-t",
                    "命令行模式测试文本，验证导出与缩进。",
                    "-o",
                    tmp,
                    "--formats",
                    "png,pdf",
                    "--rate",
                    "1",
                    "--paper",
                    "420x320",
                    "--font-size",
                    "20",
                    "--line-spacing",
                    "34",
                    "--indent",
                    "2",
                    "--preset",
                    "工整",
                    "--seed",
                    "7",
                ]
            )
            self.assertEqual(code, 0, err)
            summary = json.loads(out)
            self.assertEqual(summary["seed"], 7)
            self.assertEqual(summary["pages"], 1)
            self.assertTrue(Path(summary["png"][0]).is_file())
            self.assertTrue(Path(summary["pdf"]).is_file())

    def test_generate_from_input_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "essay.txt"
            source.write_text("来自文件的文本内容，验证读取逻辑。", encoding="utf-8-sig")
            code, out, err = run_cli(
                [str(source), "-o", tmp, "--rate", "1", "--paper", "420x320", "--font-size", "20", "--line-spacing", "34", "--seed", "1"]
            )
            self.assertEqual(code, 0, err)
            summary = json.loads(out)
            self.assertTrue(Path(summary["png"][0]).is_file())

    def test_error_cases(self):
        code, _, err = run_cli(["-t", "文本", "--preset", "不存在的风格"])
        self.assertEqual(code, 2)
        self.assertIn("未知风格预设", err)

        code, _, err = run_cli(["-t", "文本", "--font-size", "80", "--line-spacing", "30"])
        self.assertEqual(code, 2)
        self.assertIn("字体大小不能超过行距", err)

        code, _, err = run_cli(["-t", "   "])
        self.assertEqual(code, 2)
        self.assertIn("没有输入文字内容", err)


if __name__ == "__main__":
    unittest.main()