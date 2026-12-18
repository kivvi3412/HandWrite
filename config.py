# -*- coding: utf-8 -*-
"""配置读写：把界面参数保存为 TOML 文件，或从 TOML 文件恢复。"""
from __future__ import annotations

import tomllib
from typing import Any, Optional

import toml


class _Field:
    """简单的配置字段描述符。"""

    def __init__(self, name: str):
        self.name = name

    def __get__(self, obj, objtype=None):
        if obj is None:
            return self
        return obj._data.get(self.name)

    def __set__(self, obj, value):
        obj._data[self.name] = value


class Config:
    """TOML 配置文件的加载、保存与字段访问。"""

    # 纸张与排版
    width = _Field("width")
    height = _Field("height")
    ttf_selector = _Field("ttf_selector")
    font_size = _Field("font_size")
    line_spacing = _Field("line_spacing")
    char_distance = _Field("char_distance")
    margin_top = _Field("margin_top")
    margin_bottom = _Field("margin_bottom")
    margin_left = _Field("margin_left")
    margin_right = _Field("margin_right")
    # 颜色与精度
    char_color = _Field("char_color")
    background_color = _Field("background_color")
    resolution = _Field("resolution")
    background_style = _Field("background_style")
    # 扰动
    line_spacing_sigma = _Field("line_spacing_sigma")
    font_size_sigma = _Field("font_size_sigma")
    word_spacing_sigma = _Field("word_spacing_sigma")
    perturb_x_sigma = _Field("perturb_x_sigma")
    perturb_y_sigma = _Field("perturb_y_sigma")
    perturb_theta_sigma = _Field("perturb_theta_sigma")
    # 真人笔迹增强
    slant = _Field("slant")
    baseline_sigma = _Field("baseline_sigma")
    line_theta_sigma = _Field("line_theta_sigma")
    ink_variation = _Field("ink_variation")
    ink_weight = _Field("ink_weight")
    clarity = _Field("clarity")
    # 其他
    seed = _Field("seed")
    paragraph_indent = _Field("paragraph_indent")
    export_png = _Field("export_png")
    export_pdf = _Field("export_pdf")
    export_long_image = _Field("export_long_image")

    def __init__(self, path: Optional[str] = None):
        self._data: dict[str, Any] = {}
        if path:
            try:
                with open(path, "rb") as f:
                    self._data = tomllib.load(f)
            except FileNotFoundError:
                print(f"Warning: Configuration file not found at {path}. Starting with empty config.")
            except tomllib.TOMLDecodeError as e:
                print(f"Error decoding TOML file {path}: {e}. Starting with empty config.")

    def save(self, path: str) -> bool:
        """保存为 TOML，值为 None 的字段不写入。"""
        try:
            data = {key: value for key, value in self._data.items() if value is not None}
            toml_string = toml.dumps(data)
            with open(path, "w", encoding="utf-8") as f:
                f.write(toml_string)
            return True
        except Exception as e:
            print(f"Error saving configuration to {path}: {e}")
            return False

    def get_raw_config(self) -> dict:
        return self._data

    def to_template_params(self) -> dict:
        """转换为渲染器参数（core.CONFIG_TO_PARAM 的反映射）。"""
        from core import CONFIG_TO_PARAM

        params: dict[str, Any] = {}
        for field_name, param_name in CONFIG_TO_PARAM.items():
            value = self._data.get(field_name)
            if value is None:
                continue
            if field_name in ("char_color", "background_color"):
                value = tuple(value)
            params[param_name] = value
        return params

    @classmethod
    def from_params(cls, params: dict, **extra) -> "Config":
        """从渲染器参数构造配置对象。extra 为导出选项等非渲染字段。"""
        from core import CONFIG_TO_PARAM

        config = cls()
        for field_name, param_name in CONFIG_TO_PARAM.items():
            if param_name in params:
                value = params[param_name]
                if field_name in ("char_color", "background_color"):
                    value = tuple(value)
                config._data[field_name] = value
        for key, value in extra.items():
            config._data[key] = value
        return config