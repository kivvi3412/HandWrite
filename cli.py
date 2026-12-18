# -*- coding: utf-8 -*-
"""命令行模式：批量生成手写图片 / PDF / 长图。

示例：
    python cli.py essay.txt -o outputs --preset 自然 --formats png,pdf --rate 4 --seed 2026
    python main.py --cli essay.txt --paper "A4 纵向" --indent 2 --list-fonts
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from core import DEFAULT_PARAMS, handwrite_generator, validate_params
from tools import APP_NAME, APP_VERSION, BasicTools


def _read_text(args) -> str:
    if args.text is not None:
        return args.text
    if args.input:
        raw = Path(args.input).read_bytes()
        for encoding in ("utf-8-sig", "utf-8", "gb18030"):
            try:
                return raw.decode(encoding)
            except UnicodeDecodeError:
                continue
        return raw.decode("utf-8", errors="replace")
    return sys.stdin.read()


def build_parser() -> argparse.ArgumentParser:
    basic = BasicTools()
    parser = argparse.ArgumentParser(
        prog="handwrite",
        description=f"{APP_NAME} {APP_VERSION} 命令行模式",
    )
    parser.add_argument("input", nargs="?", help="输入文本文件路径（.txt/.md），省略则从标准输入读取")
    parser.add_argument("-t", "--text", help="直接传入文字内容")
    parser.add_argument("-o", "--output-dir", default="outputs", help="输出根目录（默认 outputs）")
    parser.add_argument("--formats", default="png", help="导出格式，逗号分隔：png,pdf,long（默认 png）")
    parser.add_argument("--prefix", default="handwrite", help="输出文件名前缀（默认 handwrite）")
    parser.add_argument("--result-json", default=None, help="把导出结果摘要写入指定 JSON 文件（无控制台环境使用）")
    parser.add_argument("--seed", type=int, default=None, help="随机种子（整数，用于复现相同排版）")
    parser.add_argument("--rate", type=int, default=None, help="渲染倍率 1~64（默认 4）")
    parser.add_argument("--paper", default=None, help="纸张预设名称（如 \"A4 纵向\"）或 宽x高（如 794x1123）")
    parser.add_argument("--font", default=None, help="字体名称（见 --list-fonts）或不完整路径")
    parser.add_argument("--font-size", type=int, default=None)
    parser.add_argument("--line-spacing", type=int, default=None)
    parser.add_argument("--word-spacing", type=int, default=None)
    parser.add_argument("--margin", nargs=4, type=int, metavar=("TOP", "BOTTOM", "LEFT", "RIGHT"), default=None)
    parser.add_argument("--indent", type=int, default=None, help="段落首行缩进（全角字符数）")
    parser.add_argument("--preset", default=None, help="扰动风格预设：" + " / ".join(basic.style_preset_dict.keys()))
    parser.add_argument("--text-color", default=None, help="字体颜色：" + " / ".join(basic.font_color_dict.keys()))
    parser.add_argument("--background", default=None, help="背景颜色：" + " / ".join(basic.background_color_dict.keys()))
    parser.add_argument("--background-style", default=None, help="背景样式：" + " / ".join(basic.background_style_list))
    parser.add_argument("--list-fonts", action="store_true", help="列出可用字体并退出")
    parser.add_argument("--list-presets", action="store_true", help="列出预设并退出")
    parser.add_argument("--ai", default=None, help="用自然语言指令让 AI 直接操作软件（改写文本、改参数、导出等）")
    parser.add_argument("--ai-provider", default="deepseek", help="AI 服务商：deepseek / dashscope / zhipu / moonshot / siliconflow / openai / ollama / custom")
    parser.add_argument("--ai-base-url", default=None, help="自定义 OpenAI 兼容接口的 Base URL")
    parser.add_argument("--ai-key", default=None, help="API Key（默认读取项目目录 .env 或对应环境变量）")
    parser.add_argument("--ai-model", default=None, help="模型名称（默认使用服务商推荐模型）")
    parser.add_argument("--doc", default=None, help="文档填充模式：导入 PDF / Word(.docx) 文档")
    parser.add_argument("--boxes", default=None, help="文档模式文字框 JSON 文件（由界面保存或手写，例如示例配置）")
    parser.add_argument("--doc-scale", type=float, default=2.0, help="文档模式导出渲染倍率 1~4（默认 2.0）")
    parser.add_argument("--doc-prefix", default=None, help="文档模式导出文件名前缀（默认使用文档文件名）")
    parser.add_argument("--save-boxes", default=None, help="文档模式导出后把当前文字框配置保存为 JSON 文件")
    return parser


def _resolve_paper(params: dict, value: str) -> None:
    basic = BasicTools()
    if value in basic.paper_preset_dict and basic.paper_preset_dict[value]:
        params["default_paper_x"], params["default_paper_y"] = basic.paper_preset_dict[value]
        return
    try:
        width, height = value.lower().replace("×", "x").split("x")
        params["default_paper_x"], params["default_paper_y"] = int(width), int(height)
    except ValueError:
        raise ValueError(f"无法识别的纸张参数：{value}（应为预设名称或 宽x高）") from None


def _resolve_font(params: dict, value: str) -> None:
    names, paths = BasicTools.get_ttf_file_path()
    if value.isdigit() and int(value) < len(paths):
        params["default_font"] = paths[int(value)]
        return
    for name, path in zip(names, paths):
        if name == value:
            params["default_font"] = path
            return
    for name, path in zip(names, paths):
        if value.lower() in name.lower():
            params["default_font"] = path
            return
    raise ValueError(f"找不到字体：{value}（可用字体：{', '.join(names)}）")


def main(argv=None) -> int:
    # 无控制台打包（--noconsole）下 sys.stdout/sys.stderr 可能为 None，避免 print 崩溃
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    parser = build_parser()
    args = parser.parse_args(argv)
    basic = BasicTools()

    if args.list_fonts:
        names, paths = BasicTools.get_ttf_file_path()
        for index, (name, path) in enumerate(zip(names, paths)):
            print(f"[{index}] {name}  ->  {path}")
        if not names:
            print("字体库为空，请向 ttf_library 目录放入 .ttf / .otf 字体文件")
        return 0
    if args.list_presets:
        print("纸张预设：", " / ".join(k for k, v in basic.paper_preset_dict.items() if v))
        print("风格预设：", " / ".join(basic.style_preset_dict.keys()))
        print("字体颜色：", " / ".join(basic.font_color_dict.keys()))
        print("背景颜色：", " / ".join(basic.background_color_dict.keys()))
        print("背景样式：", " / ".join(basic.background_style_list))
        print("渲染精度：", " / ".join(basic.default_rate_dict.keys()))
        return 0

    if args.doc:
        return _run_doc_mode(args, basic)

    generator = handwrite_generator()
    params = dict(generator.template_params)
    try:
        if args.rate is not None:
            params["rate"] = args.rate
        if args.paper:
            _resolve_paper(params, args.paper)
        if args.font:
            _resolve_font(params, args.font)
        if args.font_size is not None:
            params["default_font_size"] = args.font_size
        if args.line_spacing is not None:
            params["default_line_spacing"] = args.line_spacing
        if args.word_spacing is not None:
            params["default_word_spacing"] = args.word_spacing
        if args.margin is not None:
            params["default_top_margin"], params["default_bottom_margin"], params["default_left_margin"], params["default_right_margin"] = args.margin
        if args.indent is not None:
            params["default_paragraph_indent"] = args.indent
        if args.preset:
            preset = basic.style_preset_dict.get(args.preset)
            if preset is None:
                for name, value in basic.style_preset_dict.items():
                    if name.startswith(args.preset):
                        preset = value
                        break
            if preset is None:
                raise ValueError(f"未知风格预设：{args.preset}")
            params["default_line_spacing_sigma"] = preset["line_spacing_sigma"]
            params["default_font_size_sigma"] = preset["font_size_sigma"]
            params["default_word_spacing_sigma"] = preset["word_spacing_sigma"]
            params["default_perturb_x_sigma"] = preset["perturb_x_sigma"]
            params["default_perturb_y_sigma"] = preset["perturb_y_sigma"]
            params["default_perturb_theta_sigma"] = preset["perturb_theta_sigma"]
        if args.text_color:
            if args.text_color not in basic.font_color_dict:
                raise ValueError(f"未知字体颜色：{args.text_color}")
            params["default_fill"] = basic.font_color_dict[args.text_color]
        if args.background:
            if args.background not in basic.background_color_dict:
                raise ValueError(f"未知背景颜色：{args.background}")
            params["default_background"] = basic.background_color_dict[args.background]
        if args.background_style:
            if args.background_style not in basic.background_style_list:
                raise ValueError(f"未知背景样式：{args.background_style}")
            params["default_background_style"] = args.background_style
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    if args.text is not None or args.input:
        text = _read_text(args)
    elif args.ai:
        text = ""
    else:
        text = sys.stdin.read()

    if args.ai:
        return _run_ai(args, params, text, generator)

    errors = validate_params(params)
    if errors:
        print("参数错误：\n  - " + "\n  - ".join(errors), file=sys.stderr)
        return 2
    if not text.strip():
        print("错误：没有输入文字内容", file=sys.stderr)
        return 2
    formats = [item.strip() for item in args.formats.split(",") if item.strip()]
    try:
        generator.modify_template_params(**params)
        result = generator.export(
            text,
            formats=formats,
            output_root=args.output_dir,
            seed=args.seed,
            prefix=args.prefix,
            progress=lambda page: print(f"\r正在渲染第 {page} 页…", end="", file=sys.stderr, flush=True),
        )
    except Exception as exc:  # noqa: BLE001
        print(f"\n错误：{exc}", file=sys.stderr)
        return 1
    print("", file=sys.stderr)
    summary = {
        "dir": str(result["dir"]),
        "pages": result["pages"],
        "seed": result["seed"],
        "png": [str(p) for p in result["png"]],
        "pdf": str(result["pdf"]) if result["pdf"] else None,
        "long_image": str(result["long_image"]) if result["long_image"] else None,
    }
    if args.result_json:
        Path(args.result_json).write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


_AI_CONFIG_KEYS = {
    "paper_preset", "width", "height", "font", "font_size", "line_spacing", "word_spacing",
    "margin_top", "margin_bottom", "margin_left", "margin_right", "paragraph_indent",
    "background_style", "text_color", "background_color", "line_spacing_sigma", "font_size_sigma",
    "word_spacing_sigma", "perturb_x_sigma", "perturb_y_sigma", "perturb_theta_sigma", "rate", "seed",
    "slant", "baseline_sigma", "line_theta_sigma", "ink_variation", "ink_weight", "clarity",
}


def _run_doc_mode(args, basic: BasicTools) -> int:
    """命令行文档填充模式：导入 PDF / Word，套用文字框 JSON，合成手写并导出。"""
    from document import DocumentError, DocumentProject

    try:
        project = DocumentProject.load(args.doc)
    except DocumentError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    if args.boxes:
        try:
            project.load_state(args.boxes)
        except Exception as exc:  # noqa: BLE001
            print(f"错误：读取文字框配置失败：{exc}", file=sys.stderr)
            return 2
    if args.ai:
        generator = handwrite_generator()
        params = dict(generator.template_params)
        if args.text_color and args.text_color in basic.font_color_dict:
            params["default_fill"] = basic.font_color_dict[args.text_color]
        try:
            return _run_ai(args, params, "", generator, project=project)
        finally:
            project.close()
    formats = [item.strip() for item in args.formats.split(",") if item.strip()]
    if not formats or any(f not in {"png", "pdf", "long"} for f in formats):
        print("错误：--formats 只能是 png / pdf / long 的组合", file=sys.stderr)
        return 2
    if not 1.0 <= args.doc_scale <= 4.0:
        print("错误：--doc-scale 必须在 1~4 之间", file=sys.stderr)
        return 2
    generator = handwrite_generator()
    params = dict(generator.template_params)
    if args.text_color:
        if args.text_color not in basic.font_color_dict:
            print(f"错误：未知字体颜色：{args.text_color}", file=sys.stderr)
            return 2
        params["default_fill"] = basic.font_color_dict[args.text_color]
    prefix = args.doc_prefix or Path(project.path).stem or "document"
    try:
        result = project.export(
            args.output_dir,
            formats=formats,
            scale=args.doc_scale,
            style_params=params,
            prefix=prefix,
            progress=lambda page: print(f"\r正在合成第 {page}/{project.page_count()} 页…", end="", file=sys.stderr, flush=True),
        )
    except Exception as exc:  # noqa: BLE001
        print(f"\n错误：{exc}", file=sys.stderr)
        return 1
    print("", file=sys.stderr)
    if args.save_boxes:
        project.save_state(args.save_boxes)
    summary = {
        "dir": str(result["dir"]),
        "pages": result["pages"],
        "boxes": result["boxes"],
        "png": [str(p) for p in result["png"]],
        "pdf": str(result["pdf"]) if result["pdf"] else None,
        "long_image": str(result["long_image"]) if result["long_image"] else None,
        "warnings": result.get("warnings") or [],
    }
    if args.result_json:
        Path(args.result_json).write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    project.close()
    return 0


def _ai_apply_params(params: dict, arguments: dict, basic: BasicTools) -> dict:
    """把 AI 的 set_config 参数应用到渲染参数字典（命令行模式使用）。"""
    unknown = [key for key in arguments if key not in _AI_CONFIG_KEYS]
    if unknown:
        return {"ok": False, "error": f"未知参数：{', '.join(unknown)}；可用参数：{', '.join(sorted(_AI_CONFIG_KEYS))}"}

    def to_int(key: str, minimum: int, maximum: int) -> int:
        value = arguments[key]
        if isinstance(value, bool):
            raise ValueError(f"{key} 必须是整数")
        try:
            number = float(value)
        except (TypeError, ValueError):
            raise ValueError(f"{key} 必须是整数") from None
        if abs(number - round(number)) > 1e-6:
            raise ValueError(f"{key} 必须是整数")
        number = int(round(number))
        if not minimum <= number <= maximum:
            raise ValueError(f"{key} 超出范围（{minimum}~{maximum}），当前值 {number}")
        return number

    def to_float(key: str, maximum: float) -> float:
        value = arguments[key]
        if isinstance(value, bool):
            raise ValueError(f"{key} 必须是数字")
        try:
            number = float(value)
        except (TypeError, ValueError):
            raise ValueError(f"{key} 必须是数字") from None
        if not 0 <= number <= maximum:
            raise ValueError(f"{key} 超出范围（0~{maximum}）")
        return number

    plan: dict = {}
    try:
        if arguments.get("paper_preset") is not None:
            preset = str(arguments["paper_preset"])
            if preset not in basic.paper_preset_dict or basic.paper_preset_dict[preset] is None:
                valid = [k for k, v in basic.paper_preset_dict.items() if v]
                raise ValueError(f"未知纸张预设：{preset}，可选：{' / '.join(valid)}")
            plan["paper_preset"] = preset
        for key, lo, hi in (
            ("width", 50, 5000), ("height", 50, 8000), ("font_size", 5, 500), ("line_spacing", 5, 1000),
            ("word_spacing", -100, 500), ("margin_top", 0, 2000), ("margin_bottom", 0, 2000),
            ("margin_left", 0, 2000), ("margin_right", 0, 2000), ("paragraph_indent", 0, 8),
            ("seed", 0, 2**31 - 1),
        ):
            if arguments.get(key) is not None:
                plan[key] = to_int(key, lo, hi)
        if arguments.get("font") is not None:
            names, paths = BasicTools.get_ttf_file_path()
            wanted = str(arguments["font"]).strip()
            index = None
            if wanted in names:
                index = names.index(wanted)
            else:
                for i, name in enumerate(names):
                    if wanted and (wanted.lower() in name.lower() or name.lower() in wanted.lower()):
                        index = i
                        break
            if index is None:
                raise ValueError(f"找不到字体：{wanted}，可用字体：{'、'.join(names)}")
            plan["font_path"] = paths[index]
        if arguments.get("background_style") is not None:
            style = str(arguments["background_style"])
            if style not in basic.background_style_list:
                raise ValueError(f"未知背景样式：{style}，可选：{' / '.join(basic.background_style_list)}")
            plan["background_style"] = style
        if arguments.get("text_color") is not None:
            color = str(arguments["text_color"])
            if color not in basic.font_color_dict:
                raise ValueError(f"未知字体颜色：{color}，可选：{' / '.join(basic.font_color_dict.keys())}")
            plan["text_color"] = color
        if arguments.get("background_color") is not None:
            color = str(arguments["background_color"])
            if color not in basic.background_color_dict:
                raise ValueError(f"未知背景颜色：{color}，可选：{' / '.join(basic.background_color_dict.keys())}")
            plan["background_color"] = color
        for key in ("line_spacing_sigma", "font_size_sigma", "word_spacing_sigma", "perturb_x_sigma", "perturb_y_sigma"):
            if arguments.get(key) is not None:
                plan[key] = to_float(key, 20.0)
        if arguments.get("perturb_theta_sigma") is not None:
            plan["perturb_theta_sigma"] = to_float("perturb_theta_sigma", 1.0)
        for key, maximum in (
            ("baseline_sigma", 20.0),
            ("line_theta_sigma", 0.05),
            ("ink_variation", 0.45),
            ("ink_weight", 3.0),
            ("clarity", 2.0),
        ):
            if arguments.get(key) is not None:
                plan[key] = to_float(key, maximum)
        if arguments.get("slant") is not None:
            value = arguments["slant"]
            if isinstance(value, bool):
                raise ValueError("slant 必须是数字")
            try:
                number = float(value)
            except (TypeError, ValueError):
                raise ValueError("slant 必须是数字") from None
            if not -0.5 <= number <= 0.5:
                raise ValueError("slant 超出范围（-0.5~0.5）")
            plan["slant"] = number
        if arguments.get("rate") is not None:
            rate = to_int("rate", 1, 64)
            if rate not in basic.default_rate_dict.values():
                raise ValueError(f"rate 必须是 {list(basic.default_rate_dict.values())} 之一")
            plan["rate"] = rate
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}

    # 应用
    if "paper_preset" in plan:
        params["default_paper_x"], params["default_paper_y"] = basic.paper_preset_dict[plan["paper_preset"]]
    mapping = {
        "width": "default_paper_x", "height": "default_paper_y", "font_path": "default_font",
        "font_size": "default_font_size", "line_spacing": "default_line_spacing",
        "word_spacing": "default_word_spacing", "margin_top": "default_top_margin",
        "margin_bottom": "default_bottom_margin", "margin_left": "default_left_margin",
        "margin_right": "default_right_margin", "paragraph_indent": "default_paragraph_indent",
        "background_style": "default_background_style",
        "line_spacing_sigma": "default_line_spacing_sigma", "font_size_sigma": "default_font_size_sigma",
        "word_spacing_sigma": "default_word_spacing_sigma", "perturb_x_sigma": "default_perturb_x_sigma",
        "perturb_y_sigma": "default_perturb_y_sigma", "perturb_theta_sigma": "default_perturb_theta_sigma",
        "rate": "rate", "seed": "default_seed",
        "slant": "default_slant", "baseline_sigma": "default_baseline_sigma",
        "line_theta_sigma": "default_line_theta_sigma", "ink_variation": "default_ink_variation",
        "ink_weight": "default_ink_weight", "clarity": "default_clarity",
    }
    for key, param_key in mapping.items():
        if key in plan:
            params[param_key] = plan[key]
    if "text_color" in plan:
        params["default_fill"] = basic.font_color_dict[plan["text_color"]]
    if "background_color" in plan:
        params["default_background"] = basic.background_color_dict[plan["background_color"]]
    errors = validate_params(params)
    if errors:
        return {"ok": False, "error": errors[0], "applied": plan}
    applied = {k: (Path(v).stem if k == "font_path" else v) for k, v in plan.items()}
    return {"ok": True, "applied": applied}


def _run_ai(args, params: dict, text: str, generator: handwrite_generator, project=None) -> int:
    from ai_client import AIClient, AIError, get_provider, resolve_api_key, run_agent_loop

    provider = get_provider(args.ai_provider)
    if provider is None:
        print(f"错误：未知 AI 服务商：{args.ai_provider}", file=sys.stderr)
        return 2
    base_url = args.ai_base_url or provider.base_url
    api_key = args.ai_key or resolve_api_key(provider)
    if provider.requires_key and not api_key:
        env_hint = f"，或在项目目录 .env 中配置 {provider.id} / {provider.env_key}" if provider.env_key else ""
        print(f"错误：缺少 API Key，请使用 --ai-key{env_hint}".strip(), file=sys.stderr)
        return 2
    model = args.ai_model or provider.default_model
    if not model:
        print("错误：请使用 --ai-model 指定模型名称", file=sys.stderr)
        return 2
    try:
        client = AIClient(base_url, api_key, model)
    except AIError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    basic = BasicTools()
    cli_formats = [item.strip() for item in args.formats.split(",") if item.strip() and item.strip() != "png"]
    state = {"text": text, "params": dict(params), "last_result": None}
    if args.seed is not None:
        state["params"]["default_seed"] = args.seed
    doc_holder = {"project": project}

    def doc_summary() -> dict | None:
        proj = doc_holder["project"]
        if proj is None:
            return None
        return {
            "source": Path(proj.path).name,
            "kind": proj.kind,
            "pages": proj.page_count(),
            "page_size": [round(proj.page_size(0)[0], 1), round(proj.page_size(0)[1], 1)],
            "box_count": len(proj.boxes),
            "export_scale": args.doc_scale,
            "output_root": args.output_dir,
        }

    def box_dict(box) -> dict:
        from document import fit_box_font

        try:
            _fs, _ls, fits = fit_box_font(box, state["params"])
        except Exception:  # noqa: BLE001
            fits = True
        return {
            "id": box.id, "name": box.name, "page": box.page,
            "x": round(box.x, 1), "y": round(box.y, 1), "w": round(box.w, 1), "h": round(box.h, 1),
            "text": box.text, "font": box.font, "font_size": box.font_size,
            "line_spacing": box.line_spacing, "align": box.align,
            "paragraph_indent": box.paragraph_indent, "text_color": box.text_color,
            "auto_fit": box.auto_fit, "fits": fits,
        }

    def current_state() -> dict:
        p = state["params"]
        fonts = BasicTools.get_ttf_file_path()

        def color_name(mapping, value):
            for name, color in mapping.items():
                if tuple(color) == tuple(value):
                    return name
            return str(value)

        return {
            "ok": True,
            "text": state["text"],
            "params": {
                "paper_width": p["default_paper_x"], "paper_height": p["default_paper_y"],
                "font": Path(str(p["default_font"])).stem if p.get("default_font") else "",
                "font_size": p["default_font_size"], "line_spacing": p["default_line_spacing"],
                "word_spacing": p["default_word_spacing"],
                "margin_top": p["default_top_margin"], "margin_bottom": p["default_bottom_margin"],
                "margin_left": p["default_left_margin"], "margin_right": p["default_right_margin"],
                "paragraph_indent": p["default_paragraph_indent"],
                "background_style": p["default_background_style"],
                "text_color": color_name(basic.font_color_dict, p["default_fill"]),
                "background_color": color_name(basic.background_color_dict, p["default_background"]),
                "line_spacing_sigma": round(float(p["default_line_spacing_sigma"]), 4),
                "font_size_sigma": round(float(p["default_font_size_sigma"]), 4),
                "word_spacing_sigma": round(float(p["default_word_spacing_sigma"]), 4),
                "perturb_x_sigma": round(float(p["default_perturb_x_sigma"]), 4),
                "perturb_y_sigma": round(float(p["default_perturb_y_sigma"]), 4),
                "perturb_theta_sigma": round(float(p["default_perturb_theta_sigma"]), 4),
                "slant": round(float(p.get("default_slant", 0.10)), 3),
                "baseline_sigma": round(float(p.get("default_baseline_sigma", 1.5)), 3),
                "line_theta_sigma": round(float(p.get("default_line_theta_sigma", 0.004)), 4),
                "ink_variation": round(float(p.get("default_ink_variation", 0.08)), 3),
                "ink_weight": round(float(p.get("default_ink_weight", 0.15)), 3),
                "clarity": round(float(p.get("default_clarity", 1.0)), 3),
                "rate": p["rate"], "seed": p.get("default_seed"),
            },
            "document": doc_summary(),
            "fonts": list(fonts[0]),
            "paper_presets": {k: list(v) for k, v in basic.paper_preset_dict.items() if v},
            "style_presets": {k: {sk: float(sv) for sk, sv in v.items()} for k, v in basic.style_preset_dict.items()},
            "text_colors": list(basic.font_color_dict.keys()),
            "background_colors": list(basic.background_color_dict.keys()),
            "background_styles": list(basic.background_style_list),
            "rates": list(basic.default_rate_dict.values()),
            "output_root": args.output_dir,
        }

    def execute(name: str, arguments: dict) -> dict:
        if name == "get_state":
            return current_state()
        if name == "set_text":
            new_text = arguments.get("text")
            if not isinstance(new_text, str) or not new_text.strip():
                return {"ok": False, "error": "text 不能为空，请传入要渲染的完整正文"}
            state["text"] = new_text
            applied = {"text_length": len(new_text)}
            if arguments.get("paragraph_indent") is not None:
                try:
                    indent = int(arguments["paragraph_indent"])
                except (TypeError, ValueError):
                    return {"ok": False, "error": "paragraph_indent 必须是 0~8 的整数"}
                if not 0 <= indent <= 8:
                    return {"ok": False, "error": "paragraph_indent 必须是 0~8 的整数"}
                state["params"]["default_paragraph_indent"] = indent
                applied["paragraph_indent"] = indent
            return {"ok": True, "applied": applied}
        if name == "set_style":
            preset_name = str(arguments.get("preset", "")).strip()
            match = None
            if preset_name in basic.style_preset_dict:
                match = preset_name
            else:
                for candidate in basic.style_preset_dict:
                    if candidate.startswith(preset_name):
                        match = candidate
                        break
            if match is None:
                return {"ok": False, "error": f"未知风格预设：{preset_name}，可选：{' / '.join(basic.style_preset_dict.keys())}"}
            preset = basic.style_preset_dict[match]
            state["params"].update(
                {
                    "default_line_spacing_sigma": preset["line_spacing_sigma"],
                    "default_font_size_sigma": preset["font_size_sigma"],
                    "default_word_spacing_sigma": preset["word_spacing_sigma"],
                    "default_perturb_x_sigma": preset["perturb_x_sigma"],
                    "default_perturb_y_sigma": preset["perturb_y_sigma"],
                    "default_perturb_theta_sigma": preset["perturb_theta_sigma"],
                }
            )
            return {"ok": True, "applied": {"style_preset": match, **preset}}
        if name == "set_config":
            return _ai_apply_params(state["params"], arguments, basic)
        if name == "export":
            formats = arguments.get("formats") or cli_formats or ["png"]
            if isinstance(formats, str):
                formats = [item.strip() for item in formats.split(",") if item.strip()]
            if not isinstance(formats, list) or not formats or any(str(f) not in {"png", "pdf", "long"} for f in formats):
                return {"ok": False, "error": "formats 必须是数组且元素只能是 png / pdf / long"}
            formats = [str(f) for f in formats]
            if not state["text"].strip():
                return {"ok": False, "error": "当前正文为空，请先用 set_text 写入文本"}
            errors = validate_params(state["params"])
            if errors:
                return {"ok": False, "error": errors[0]}
            try:
                generator.modify_template_params(**state["params"])
                result = generator.export(
                    state["text"], formats=formats, output_root=args.output_dir,
                    seed=state["params"].get("default_seed"), prefix=args.prefix,
                )
            except Exception as exc:  # noqa: BLE001
                return {"ok": False, "error": str(exc)}
            state["last_result"] = result
            return {
                "ok": True, "dir": str(result["dir"]), "pages": result["pages"], "seed": result["seed"],
                "png": [str(p) for p in result["png"]],
                "pdf": str(result["pdf"]) if result["pdf"] else None,
                "long_image": str(result["long_image"]) if result["long_image"] else None,
            }
        if name == "list_document_boxes":
            proj = doc_holder["project"]
            if proj is None:
                return {"ok": False, "error": "当前尚未导入文档：命令行请使用 --doc 指定 PDF / Word(.docx) 文件后再让 AI 操作文字框"}
            fonts = BasicTools.get_ttf_file_path()[0]
            return {
                "ok": True, "document": doc_summary(),
                "boxes": [box_dict(box) for box in proj.boxes],
                "fonts": list(fonts), "colors": list(basic.font_color_dict.keys()),
                "aligns": ["left", "center", "right"],
            }
        if name == "set_box_text":
            proj = doc_holder["project"]
            if proj is None:
                return {"ok": False, "error": "当前尚未导入文档：命令行请使用 --doc 指定文件"}
            key = ""
            for k in ("box_id", "id", "box", "name"):
                if arguments.get(k) is not None and str(arguments[k]).strip():
                    key = str(arguments[k]).strip()
                    break
            box = proj.find_box(key)
            if box is None:
                ids = "、".join(f"{b.id}（{b.name}）" for b in proj.boxes) or "暂无"
                return {"ok": False, "error": f"找不到文字框：{key}；现有文字框：{ids}"}
            if not isinstance(arguments.get("text"), str):
                return {"ok": False, "error": "text 必须是字符串"}
            try:
                if arguments.get("font_size") is not None:
                    size = int(arguments["font_size"])
                    if not 6 <= size <= 200:
                        raise ValueError("font_size 超出范围（6~200）")
                    box.font_size = size
                if arguments.get("line_spacing") is not None:
                    spacing = int(arguments["line_spacing"])
                    if not 6 <= spacing <= 400:
                        raise ValueError("line_spacing 超出范围（6~400）")
                    box.line_spacing = spacing
                box.line_spacing = max(box.line_spacing, box.font_size)
                if arguments.get("align") is not None:
                    amap = {"left": "left", "center": "center", "right": "right", "左": "left", "居中": "center", "右": "right"}
                    align = amap.get(str(arguments["align"]).strip().lower())
                    if align is None:
                        raise ValueError("align 只能是 left / center / right")
                    box.align = align
                if arguments.get("paragraph_indent") is not None:
                    indent = int(arguments["paragraph_indent"])
                    if not 0 <= indent <= 8:
                        raise ValueError("paragraph_indent 超出范围（0~8）")
                    box.paragraph_indent = indent
                if arguments.get("text_color") is not None:
                    color = str(arguments["text_color"]).strip()
                    if color not in basic.font_color_dict:
                        raise ValueError(f"未知字体颜色：{color}，可选：{' / '.join(basic.font_color_dict.keys())}")
                    box.text_color = color
                if arguments.get("font") is not None and str(arguments["font"]).strip():
                    wanted = str(arguments["font"]).strip()
                    names = BasicTools.get_ttf_file_path()[0]
                    matched = next((n for n in names if n == wanted or wanted.lower() in n.lower() or n.lower() in wanted.lower()), None)
                    if matched is None:
                        raise ValueError(f"找不到字体：{wanted}，可用字体：{'、'.join(names)}")
                    box.font = matched
                if arguments.get("auto_fit") is not None:
                    box.auto_fit = bool(arguments["auto_fit"])
            except (TypeError, ValueError) as exc:
                return {"ok": False, "error": str(exc)}
            box.text = arguments["text"]
            return {"ok": True, "box": box_dict(box)}
        if name == "create_box":
            proj = doc_holder["project"]
            if proj is None:
                return {"ok": False, "error": "当前尚未导入文档：命令行请使用 --doc 指定文件"}
            try:
                page = int(arguments.get("page", 0) or 0)
                if not 0 <= page < proj.page_count():
                    raise ValueError(f"page 超出范围（0~{proj.page_count() - 1}）")
                for k in ("x", "y", "w", "h"):
                    if arguments.get(k) is None:
                        raise ValueError(f"缺少参数 {k}")
                x, y, w, h = (float(arguments[k]) for k in ("x", "y", "w", "h"))
                if w < 8 or h < 8:
                    raise ValueError("w 和 h 必须大于等于 8 像素")
                font = ""
                if arguments.get("font") and str(arguments["font"]).strip():
                    wanted = str(arguments["font"]).strip()
                    names = BasicTools.get_ttf_file_path()[0]
                    matched = next((n for n in names if n == wanted or wanted.lower() in n.lower() or n.lower() in wanted.lower()), None)
                    if matched is None:
                        raise ValueError(f"找不到字体：{wanted}，可用字体：{'、'.join(names)}")
                    font = matched
                font_size = int(arguments.get("font_size", 20) or 20)
                if not 6 <= font_size <= 200:
                    raise ValueError("font_size 超出范围（6~200）")
                line_spacing = int(arguments.get("line_spacing", font_size * 3 // 2) or (font_size * 3 // 2))
                if not 6 <= line_spacing <= 400:
                    raise ValueError("line_spacing 超出范围（6~400）")
                line_spacing = max(line_spacing, font_size)
                amap = {"left": "left", "center": "center", "right": "right", "左": "left", "居中": "center", "右": "right"}
                align = amap.get(str(arguments.get("align", "left")).strip().lower())
                if align is None:
                    raise ValueError("align 只能是 left / center / right")
                indent = int(arguments.get("paragraph_indent", 2))
                if not 0 <= indent <= 8:
                    raise ValueError("paragraph_indent 超出范围（0~8）")
                color = str(arguments.get("text_color", "蓝黑")).strip()
                if color not in basic.font_color_dict:
                    raise ValueError(f"未知字体颜色：{color}")
                text_value = arguments.get("text", "")
                if not isinstance(text_value, str):
                    raise ValueError("text 必须是字符串")
            except (TypeError, ValueError) as exc:
                return {"ok": False, "error": str(exc)}
            kwargs = dict(
                text=text_value, font=font, font_size=font_size, line_spacing=line_spacing,
                word_spacing=0, paragraph_indent=indent, align=align, text_color=color,
                padding=4, auto_fit=bool(arguments.get("auto_fit", True)),
            )
            if arguments.get("name"):
                kwargs["name"] = str(arguments["name"])
            box = proj.add_box(page, x, y, w, h, **kwargs)
            return {"ok": True, "box": box_dict(box)}
        if name == "delete_box":
            proj = doc_holder["project"]
            if proj is None:
                return {"ok": False, "error": "当前尚未导入文档：命令行请使用 --doc 指定文件"}
            key = ""
            for k in ("box_id", "id", "box", "name"):
                if arguments.get(k) is not None and str(arguments[k]).strip():
                    key = str(arguments[k]).strip()
                    break
            box = proj.find_box(key)
            if box is None:
                return {"ok": False, "error": f"找不到文字框：{key}"}
            info = {"id": box.id, "name": box.name, "page": box.page}
            proj.remove_box(box.id)
            return {"ok": True, "deleted": info, "remaining": len(proj.boxes)}
        if name == "export_document":
            proj = doc_holder["project"]
            if proj is None:
                return {"ok": False, "error": "当前尚未导入文档：命令行请使用 --doc 指定文件"}
            formats = arguments.get("formats") or ["png", "pdf"]
            if isinstance(formats, str):
                formats = [item.strip() for item in formats.split(",") if item.strip()]
            if not isinstance(formats, list) or not formats or any(str(f) not in {"png", "pdf", "long"} for f in formats):
                return {"ok": False, "error": "formats 必须是数组且元素只能是 png / pdf / long"}
            try:
                scale = float(arguments.get("scale", args.doc_scale) or args.doc_scale)
                if not 1.0 <= scale <= 4.0:
                    raise ValueError("scale 超出范围（1~4）")
            except (TypeError, ValueError) as exc:
                return {"ok": False, "error": str(exc)}
            prefix = str(arguments.get("prefix") or args.doc_prefix or Path(proj.path).stem or "document")
            try:
                result = proj.export(
                    args.output_dir, formats=[str(f) for f in formats], scale=scale,
                    style_params=state["params"], prefix=prefix,
                )
            except Exception as exc:  # noqa: BLE001
                return {"ok": False, "error": str(exc)}
            state["last_result"] = result
            return {
                "ok": True, "dir": str(result["dir"]), "pages": result["pages"], "boxes": result["boxes"],
                "png": [str(p) for p in result["png"]],
                "pdf": str(result["pdf"]) if result["pdf"] else None,
                "long_image": str(result["long_image"]) if result["long_image"] else None,
                "warnings": result.get("warnings") or [],
            }
        return {"ok": False, "error": f"未知工具：{name}"}

    def on_event(kind, name, arguments, result):
        status = "成功" if result.get("ok") else f"失败：{result.get('error')}"
        compact = json.dumps(arguments, ensure_ascii=False)
        if len(compact) > 200:
            compact = compact[:197] + "…"
        print(f"[AI 工具] {name} {compact} -> {status}", file=sys.stderr)

    try:
        final, _history = run_agent_loop(client, model, [], args.ai, execute, on_event=on_event)
    except AIError as exc:
        print(f"AI 调用失败：{exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001
        print(f"AI 处理异常：{exc}", file=sys.stderr)
        return 1

    print(final)
    if state["last_result"] is not None:
        result = state["last_result"]
        summary = {
            "dir": str(result["dir"]),
            "pages": result["pages"],
            "seed": result.get("seed"),
            "png": [str(p) for p in result["png"]],
            "pdf": str(result["pdf"]) if result["pdf"] else None,
            "long_image": str(result["long_image"]) if result["long_image"] else None,
        }
        if "boxes" in result:
            summary["boxes"] = result["boxes"]
            summary["warnings"] = result.get("warnings") or []
        if args.result_json:
            Path(args.result_json).write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())