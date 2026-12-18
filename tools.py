# -*- coding: utf-8 -*-
"""基础工具：资源定位、字体枚举、颜色/纸张/风格预设。"""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "HandWrite Generator"
APP_VERSION = "2.2.0"

# 支持的字体后缀
FONT_SUFFIXES = (".ttf", ".otf")


def app_root() -> Path:
    """返回程序根目录。

    - 源码运行：项目根目录（本文件所在目录）
    - PyInstaller 打包运行：exe 所在目录（ttf_library 放在 exe 旁边，方便用户自行添加字体）
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def resource_path(relative: str) -> Path:
    """解析资源文件路径，依次尝试：程序根目录 -> PyInstaller 解包目录 -> 当前工作目录。"""
    relative = str(relative)
    candidates = [app_root() / relative]
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / relative)
    candidates.append(Path.cwd() / relative)
    for candidate in candidates:
        if candidate.exists():
            return candidate
    # 都不存在时返回程序根目录下的路径，便于报错信息定位
    return candidates[0]


class BasicTools(object):
    def __init__(self):
        # 字体颜色字典
        self.font_color_dict = {
            "黑色": (0, 0, 0, 255),
            "蓝黑": (28, 38, 72, 255),
            "蓝色": (0, 0, 255, 255),
            "红色": (200, 30, 30, 255),
            "铅笔灰": (70, 70, 70, 255),
            "白色": (255, 255, 255, 255),
        }

        # 背景颜色字典
        self.background_color_dict = {
            "白色": (255, 255, 255, 255),
            "透明": (0, 0, 0, 0),
            "米黄": (249, 244, 228, 255),
        }

        # 背景样式
        self.background_style_list = ["空白", "横线"]

        # 默认方法倍率(rate)
        self.default_rate_dict = {
            "x1": 1,
            "x2": 2,
            "x4": 4,
            "x8": 8,
            "x16": 16,
            "x32": 32,
            "x64": 64,
        }

        # 纸张预设（96 DPI 下的像素尺寸）
        self.paper_preset_dict = {
            "默认 667x945": (667, 945),
            "A4 纵向": (794, 1123),
            "A4 横向": (1123, 794),
            "B5 纵向": (693, 984),
            "Letter 纵向": (816, 1056),
            "自定义": None,
        }

        # 手写风格预设（扰动参数，单位为基准像素 / 弧度）
        self.style_preset_dict = {
            "自然（默认）": {
                "line_spacing_sigma": 1.0,
                "font_size_sigma": 1.0,
                "word_spacing_sigma": 1.0,
                "perturb_x_sigma": 1.0,
                "perturb_y_sigma": 1.0,
                "perturb_theta_sigma": 0.05,
            },
            "工整": {
                "line_spacing_sigma": 0.0,
                "font_size_sigma": 0.0,
                "word_spacing_sigma": 0.0,
                "perturb_x_sigma": 0.0,
                "perturb_y_sigma": 0.0,
                "perturb_theta_sigma": 0.0,
            },
            "随性": {
                "line_spacing_sigma": 2.5,
                "font_size_sigma": 1.8,
                "word_spacing_sigma": 1.8,
                "perturb_x_sigma": 1.6,
                "perturb_y_sigma": 1.6,
                "perturb_theta_sigma": 0.07,
            },
            "潦草": {
                "line_spacing_sigma": 4.0,
                "font_size_sigma": 2.5,
                "word_spacing_sigma": 2.5,
                "perturb_x_sigma": 2.5,
                "perturb_y_sigma": 2.5,
                "perturb_theta_sigma": 0.12,
            },
        }

    @staticmethod
    def get_font_dir() -> Path:
        return resource_path("ttf_library")

    @staticmethod
    def get_ttf_file_path() -> tuple[list[str], list[str]]:
        """返回 (字体显示名列表, 字体路径列表)，按名称排序保证稳定。"""
        ttf_dir = BasicTools.get_font_dir()
        ttf_files: list[str] = []
        ttf_files_path: list[str] = []
        if ttf_dir.is_dir():
            for file in sorted(os.listdir(ttf_dir), key=lambda s: s.lower()):
                if file.lower().endswith(FONT_SUFFIXES):
                    ttf_files.append(Path(file).stem)
                    ttf_files_path.append(str(ttf_dir / file))
        return ttf_files, ttf_files_path