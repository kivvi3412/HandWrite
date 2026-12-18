# -*- coding: utf-8 -*-
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PIL import Image  # noqa: E402

from config import Config  # noqa: E402
from core import DEFAULT_PARAMS, handwrite_generator, validate_params  # noqa: E402
from tools import BasicTools  # noqa: E402


def small_params(**overrides):
    params = dict(DEFAULT_PARAMS)
    params["default_font"] = BasicTools.get_ttf_file_path()[1][0]
    params.update(
        rate=1,
        default_paper_x=420,
        default_paper_y=320,
        default_font_size=20,
        default_line_spacing=34,
        default_top_margin=10,
        default_bottom_margin=10,
        default_left_margin=10,
        default_right_margin=10,
        default_word_spacing=1,
        default_background=(255, 255, 255, 255),
        default_fill=(0, 0, 0, 255),
    )
    params.update(overrides)
    return params


class ToolsTest(unittest.TestCase):
    def test_font_list_sorted_and_nonempty(self):
        names, paths = BasicTools.get_ttf_file_path()
        self.assertGreater(len(names), 0)
        self.assertEqual(len(names), len(paths))
        self.assertEqual(names, sorted(names, key=lambda s: s.lower()))
        for path in paths:
            self.assertTrue(Path(path).is_file())

    def test_presets_present(self):
        tools = BasicTools()
        self.assertIn("A4 纵向", tools.paper_preset_dict)
        self.assertIn("工整", tools.style_preset_dict)
        for preset in tools.style_preset_dict.values():
            for key in (
                "line_spacing_sigma",
                "font_size_sigma",
                "word_spacing_sigma",
                "perturb_x_sigma",
                "perturb_y_sigma",
                "perturb_theta_sigma",
            ):
                self.assertIn(key, preset)
        # “自然（默认）” 与原版默认值一致，保证兼容
        natural = tools.style_preset_dict["自然（默认）"]
        self.assertEqual(natural["line_spacing_sigma"], DEFAULT_PARAMS["default_line_spacing_sigma"])
        self.assertEqual(natural["font_size_sigma"], DEFAULT_PARAMS["default_font_size_sigma"])
        self.assertEqual(natural["word_spacing_sigma"], DEFAULT_PARAMS["default_word_spacing_sigma"])
        self.assertEqual(natural["perturb_x_sigma"], DEFAULT_PARAMS["default_perturb_x_sigma"])
        self.assertEqual(natural["perturb_y_sigma"], DEFAULT_PARAMS["default_perturb_y_sigma"])
        self.assertEqual(natural["perturb_theta_sigma"], DEFAULT_PARAMS["default_perturb_theta_sigma"])


class CoreTest(unittest.TestCase):
    TEXT = "测试手写生成器，验证核心算法。"

    def test_preprocess_text(self):
        text = "第一段\r\n第二段  \r\n\r\n  第三段\n\n"
        out = handwrite_generator.preprocess_text(text, paragraph_indent=2)
        lines = out.split("\n")
        self.assertEqual(lines[0], "　　第一段")
        self.assertEqual(lines[1], "　　第二段")
        self.assertEqual(lines[2], "")
        # 已有手动缩进的行不重复添加
        self.assertEqual(lines[3], "  第三段")
        self.assertEqual(len(lines), 4)
        self.assertEqual(handwrite_generator.preprocess_text(text, 0).split("\n")[1], "第二段")

    def test_validate_params(self):
        self.assertEqual(validate_params(small_params()), [])
        errors = validate_params(small_params(default_font_size=40, default_line_spacing=30))
        self.assertTrue(any("字体大小不能超过行距" in e for e in errors))
        errors = validate_params(small_params(default_paper_y=40))
        self.assertTrue(any("纸张高度不足" in e for e in errors))
        errors = validate_params(small_params(default_paper_x=20))
        self.assertTrue(any("纸张宽度不足" in e for e in errors))
        errors = validate_params(small_params(rate=64))
        self.assertTrue(any("渲染精度过高" in e for e in errors))
        errors = validate_params(small_params(default_font="not_exists.ttf"))
        self.assertTrue(any("找不到字体文件" in e for e in errors))
        errors = validate_params(small_params(default_perturb_x_sigma=-1))
        self.assertTrue(any("扰动参数不能为负数" in e for e in errors))
        errors = validate_params(small_params(default_font_size=10, default_font_size_sigma=5))
        self.assertTrue(any("字体大小扰动过大" in e for e in errors))

    def test_modify_template_params_rejects_unknown(self):
        generator = handwrite_generator()
        with self.assertRaises(KeyError):
            generator.modify_template_params(not_a_param=1)

    def test_modify_template_params_raises_on_invalid(self):
        generator = handwrite_generator()
        with self.assertRaises(ValueError):
            generator.modify_template_params(**small_params(default_font_size=60, default_line_spacing=30))

    def test_render_seed_reproducible(self):
        generator = handwrite_generator()
        generator.modify_template_params(**small_params())
        first = generator.render(self.TEXT, seed=12345)
        second = generator.render(self.TEXT, seed=12345)
        third = generator.render(self.TEXT, seed=54321)
        self.assertEqual(len(first), 1)
        self.assertEqual(first[0].tobytes(), second[0].tobytes())
        self.assertNotEqual(first[0].tobytes(), third[0].tobytes())
        self.assertEqual(generator.last_seed, 54321)

    def test_render_auto_seed_changes_layout(self):
        generator = handwrite_generator()
        generator.modify_template_params(**small_params())
        first = generator.render(self.TEXT)
        seed_a = generator.last_seed
        second = generator.render(self.TEXT)
        seed_b = generator.last_seed
        self.assertNotEqual(seed_a, seed_b)
        self.assertNotEqual(first[0].tobytes(), second[0].tobytes())

    def test_render_string_seed(self):
        generator = handwrite_generator()
        generator.modify_template_params(**small_params())
        images = generator.render(self.TEXT, seed="2026")
        self.assertEqual(generator.last_seed, 2026)
        self.assertEqual(len(images), 1)
        with self.assertRaises(ValueError):
            generator.render(self.TEXT, seed="abc")

    def test_render_empty_text(self):
        generator = handwrite_generator()
        generator.modify_template_params(**small_params())
        with self.assertRaises(ValueError):
            generator.render("   \n  ")

    def test_render_multipage(self):
        generator = handwrite_generator()
        generator.modify_template_params(**small_params())
        images = generator.render(self.TEXT * 40, seed=1)
        self.assertGreaterEqual(len(images), 2)
        for image in images:
            self.assertIsInstance(image, Image.Image)
            self.assertEqual(image.size, (420, 320))

    def test_paragraph_indent_effect(self):
        generator = handwrite_generator()
        generator.modify_template_params(**small_params(default_paragraph_indent=2))
        self.assertEqual(generator.template_params["default_paragraph_indent"], 2)
        images = generator.render("第一段\n第二段", seed=7)
        self.assertEqual(len(images), 1)

    def test_background_style_lined(self):
        generator = handwrite_generator()
        generator.modify_template_params(**small_params(default_background_style="空白"))
        plain = generator.render(self.TEXT, seed=1)[0]
        generator.modify_template_params(**small_params(default_background_style="横线"))
        lined = generator.render(self.TEXT, seed=1)[0]
        # 横线绘制在 y = top_margin + line_spacing = 44 的位置，右侧远离文字处应出现线条颜色
        self.assertEqual(plain.getpixel((410, 44)), (255, 255, 255, 255))
        self.assertEqual(lined.getpixel((410, 44)), (150, 170, 200, 255))
        self.assertNotEqual(plain.tobytes(), lined.tobytes())

    def test_export_formats(self):
        generator = handwrite_generator()
        generator.modify_template_params(**small_params())
        with tempfile.TemporaryDirectory() as tmp:
            result = generator.export(
                self.TEXT * 30, formats=("png", "pdf", "long"), output_root=tmp, seed=99, prefix="demo"
            )
            out_dir = Path(result["dir"])
            self.assertTrue(out_dir.is_dir())
            self.assertEqual(result["seed"], 99)
            self.assertGreaterEqual(result["pages"], 2)
            self.assertEqual(len(result["png"]), result["pages"])
            for path in result["png"]:
                self.assertTrue(Path(path).is_file())
                with Image.open(path) as image:
                    self.assertEqual(image.size, (420, 320))
            pdf_path = Path(result["pdf"])
            self.assertTrue(pdf_path.is_file())
            self.assertEqual(pdf_path.read_bytes()[:5], b"%PDF-")
            long_path = Path(result["long_image"])
            self.assertTrue(long_path.is_file())
            with Image.open(long_path) as long_image:
                self.assertEqual(long_image.size, (420, 320 * result["pages"]))
            # 两次导出应落在不同目录，不会互相覆盖
            second = generator.export(self.TEXT, formats=("png",), output_root=tmp, seed=1)
            self.assertNotEqual(result["dir"], second["dir"])

    def test_export_pdf_flattens_transparent_background(self):
        generator = handwrite_generator()
        generator.modify_template_params(**small_params(default_background=(0, 0, 0, 0)))
        with tempfile.TemporaryDirectory() as tmp:
            result = generator.export(self.TEXT, formats=("pdf",), output_root=tmp, seed=5)
            self.assertTrue(Path(result["pdf"]).stat().st_size > 0)

    def test_generate_image_legacy(self):
        generator = handwrite_generator()
        with tempfile.TemporaryDirectory() as tmp:
            generator.modify_template_params(**small_params(default_output_dir=tmp))
            paths = generator.generate_image(self.TEXT)
            self.assertEqual(list(paths.keys()), [0])
            self.assertTrue(Path(paths[0]).is_file())


class ConfigTest(unittest.TestCase):
    def test_roundtrip(self):
        params = small_params(
            default_seed=2026,
            default_paragraph_indent=2,
            default_background_style="横线",
            default_perturb_theta_sigma=0.07,
        )
        config = Config.from_params(params, export_png=True, export_pdf=True, export_long_image=False)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.toml"
            self.assertTrue(config.save(str(path)))
            loaded = Config(str(path))
            restored = loaded.to_template_params()
            for key, value in params.items():
                if key in ("default_start_chars", "default_end_chars", "default_output_dir"):
                    continue  # 这两个字段不在配置映射中
                self.assertIn(key, restored)
                if isinstance(value, tuple):
                    self.assertEqual(tuple(restored[key]), value)
                elif isinstance(value, float):
                    self.assertAlmostEqual(float(restored[key]), value)
                else:
                    self.assertEqual(restored[key], value)
            self.assertTrue(loaded.export_png)
            self.assertTrue(loaded.export_pdf)
            self.assertFalse(loaded.export_long_image)
            self.assertEqual(loaded.resolution, 1)
            self.assertEqual(loaded.width, 420)

    def test_missing_file_gives_empty_config(self):
        config = Config("no_such_file_12345.toml")
        self.assertEqual(config.get_raw_config(), {})
        self.assertIsNone(config.width)

    def test_save_skips_none(self):
        config = Config()
        config.width = 500
        config.seed = None
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "c.toml"
            self.assertTrue(config.save(str(path)))
            text = path.read_text(encoding="utf-8")
            self.assertIn("width = 500", text)
            self.assertNotIn("seed", text)


if __name__ == "__main__":
    unittest.main()