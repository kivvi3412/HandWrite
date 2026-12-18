# -*- coding: utf-8 -*-
"""AI 接口：OpenAI 兼容协议客户端、主流服务商预设、函数调用（工具）定义与 Agent 循环。

只依赖 Python 标准库，无需安装额外 SDK；任何兼容 OpenAI Chat Completions 的服务均可接入。
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable


class AIError(Exception):
    """AI 调用相关的友好错误。"""


@dataclass
class Provider:
    id: str
    name: str
    base_url: str
    default_model: str
    env_key: str = ""
    models: list[str] = field(default_factory=list)
    requires_key: bool = True


PROVIDERS: list[Provider] = [
    Provider(
        id="deepseek",
        name="DeepSeek",
        base_url="https://api.deepseek.com/v1",
        default_model="deepseek-chat",
        env_key="DEEPSEEK_API_KEY",
        models=["deepseek-chat", "deepseek-reasoner"],
    ),
    Provider(
        id="dashscope",
        name="通义千问（阿里云百炼）",
        base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        default_model="qwen-plus",
        env_key="DASHSCOPE_API_KEY",
        models=["qwen-plus", "qwen-max", "qwen-turbo"],
    ),
    Provider(
        id="zhipu",
        name="智谱 GLM",
        base_url="https://open.bigmodel.cn/api/paas/v4",
        default_model="glm-4-flash",
        env_key="ZHIPUAI_API_KEY",
        models=["glm-4-flash", "glm-4-air", "glm-4-plus"],
    ),
    Provider(
        id="moonshot",
        name="Kimi（月之暗面）",
        base_url="https://api.moonshot.cn/v1",
        default_model="moonshot-v1-8k",
        env_key="MOONSHOT_API_KEY",
        models=["moonshot-v1-8k", "moonshot-v1-32k", "kimi-latest"],
    ),
    Provider(
        id="siliconflow",
        name="硅基流动 SiliconFlow",
        base_url="https://api.siliconflow.cn/v1",
        default_model="Qwen/Qwen2.5-7B-Instruct",
        env_key="SILICONFLOW_API_KEY",
        models=["Qwen/Qwen2.5-7B-Instruct", "deepseek-ai/DeepSeek-V3"],
    ),
    Provider(
        id="openai",
        name="OpenAI",
        base_url="https://api.openai.com/v1",
        default_model="gpt-4o-mini",
        env_key="OPENAI_API_KEY",
        models=["gpt-4o-mini", "gpt-4o", "gpt-4.1-mini"],
    ),
    Provider(
        id="ollama",
        name="Ollama 本地模型",
        base_url="http://localhost:11434/v1",
        default_model="qwen2.5:7b",
        env_key="",
        models=["qwen2.5:7b", "qwen3:8b", "llama3.1:8b"],
        requires_key=False,
    ),
    Provider(
        id="custom",
        name="自定义（OpenAI 兼容）",
        base_url="",
        default_model="",
        env_key="OPENAI_API_KEY",
        models=[],
    ),
]


def get_provider(provider_id: str) -> Provider | None:
    for provider in PROVIDERS:
        if provider.id == provider_id or provider.name == provider_id:
            return provider
    return None


def dotenv_path() -> Path:
    """项目目录下的 .env 文件路径（源码运行=项目根目录，打包运行=exe 所在目录）。"""
    try:
        from tools import app_root

        root = app_root()
    except Exception:  # noqa: BLE001
        root = Path.cwd()
    return Path(root) / ".env"


def parse_dotenv(text: str) -> dict[str, str]:
    """解析 .env 文本，支持注释、空行、export 前缀与单/双引号包裹的值。"""
    result: dict[str, str] = {}
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not key:
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        else:
            # 去掉行尾注释（形如 `sk-xxx  # 说明`）
            for marker in (" #", "\t#"):
                if marker in value:
                    value = value.split(marker, 1)[0].rstrip()
                    break
        result[key] = value.strip()
    return result


def read_dotenv(path: str | os.PathLike | None = None) -> dict[str, str]:
    """读取项目目录（或指定路径）的 .env 文件；不存在或不可读时返回空字典。"""
    target = Path(path) if path is not None else dotenv_path()
    try:
        text = target.read_text(encoding="utf-8-sig")
    except OSError:
        return {}
    return parse_dotenv(text)


def _provider_key_names(provider: Provider) -> list[str]:
    names: list[str] = []
    if provider.env_key:
        names.append(provider.env_key)
    names.extend([provider.id, f"{provider.id.upper()}_API_KEY"])
    # 去重并保持顺序
    seen: set[str] = set()
    ordered: list[str] = []
    for name in names:
        if name and name.lower() not in seen:
            seen.add(name.lower())
            ordered.append(name)
    return ordered


def resolve_api_key(provider: Provider | None, explicit_key: str = "") -> str:
    """解析 API Key：显式传入 > 环境变量 > 项目目录 .env 文件。

    .env 中同时兼容标准变量名（如 DEEPSEEK_API_KEY）与简写名（如 deepseek），均不区分大小写。
    """
    if explicit_key and explicit_key.strip():
        return explicit_key.strip()
    if provider is None:
        return ""
    names = _provider_key_names(provider)
    for name in names:
        value = os.environ.get(name, "").strip()
        if value:
            return value
    dotenv = read_dotenv()
    if dotenv:
        lower_map = {k.lower(): v for k, v in dotenv.items() if v}
        for name in names:
            value = lower_map.get(name.lower(), "")
            if value:
                return value
    return ""


def api_key_source(provider: Provider | None, explicit_key: str = "") -> str:
    """返回密钥来源描述（用于界面提示），未找到时返回空字符串。"""
    if explicit_key and explicit_key.strip():
        return "输入框"
    if provider is None:
        return ""
    names = _provider_key_names(provider)
    for name in names:
        if os.environ.get(name, "").strip():
            return f"环境变量 {name}"
    dotenv = read_dotenv()
    if dotenv:
        lower_map = {k.lower(): v for k, v in dotenv.items() if v}
        for name in names:
            if lower_map.get(name.lower(), ""):
                return f".env（{name}）"
    return ""


SYSTEM_PROMPT = """你是 HandWrite Studio（手写与文档填充工作台）的 AI 操作助手。你可以调用工具直接操作软件：
- get_state：查看当前正文、全部排版参数、可用字体、纸张预设、风格预设、颜色选项，以及当前是否导入了文档。
- set_text：设置要渲染的正文。当用户要求写作、改写、润色、扩写、缩写、翻译、分段时，必须把最终完整文本通过 set_text 写入。
- set_config：修改排版/风格参数（纸张预设或宽高、字体、字体大小、行距、字距、留白、段落缩进、背景样式、字体颜色、背景颜色、六项扰动强度、真人笔迹参数 slant 倾斜 / baseline_sigma 基线漂移 / line_theta_sigma 行倾角 / ink_variation 墨色变化 / ink_weight 笔触加粗 / clarity 清晰增强、渲染精度、随机种子）。
- set_style：切换扰动风格预设（工整 / 自然 / 随性 / 潦草）。
- export：按当前设置导出 PNG / PDF / 长图。
- list_document_boxes：查看已导入的 PDF / Word 文档信息（页数、页面逻辑尺寸）以及所有手写文字框（id、名称、所在页、坐标 x/y/w/h、文字、字体、字号、对齐、是否溢出）。
- set_box_text：向指定文字框写入/改写文本（box_id 或 name 指定文字框），可同时修改 font_size / line_spacing / align / paragraph_indent / text_color / font / auto_fit。
- create_box：在文档指定页面上按页面逻辑像素坐标 (x, y, w, h) 新建文字框并写入 text，单位与 list_document_boxes 返回的页面尺寸一致（A4 约为 794×1123）。
- delete_box：删除指定文字框。
- export_document：把文档页面上所有文字框的手写笔迹合成回原文档并导出（formats 可选 png / pdf / long，默认 png+pdf；scale 默认 2.0）。

文档填充模式工作流（非常重要）：
A. 当用户要求填写、填写到文件、在文档里写字、改写某个栏目时：先调用 list_document_boxes（或 get_state 的 document 字段）了解文档页数、每页尺寸和已存在的文字框。
B. 优先复用已有文字框：根据文字框名称/位置/上下文判断它对应文档中的哪个栏目，用 set_box_text 写入内容（支持 \\n 分段、首行缩进 paragraph_indent）。
C. 如果文档中还没有合适的文字框：根据文档原文估算页面坐标，用 create_box 在对应空白区域创建文字框；一个文档允许多个文字框，坐标不要重叠，避开原文档已有的标题/表格线区域。可一次创建多个文字框。
D. 写完后可调用 export_document 导出，并告知用户输出目录。
E. 若当前尚未导入文档（document 为 null），明确告诉用户先在界面右上角「📄 文档填充」页签点击「导入 PDF / Word」导入文件，再让 AI 操作。

规则：
1. 用户提出的排版、风格、文本、文档填写、导出要求都要通过调用工具真正执行，不能只口头描述。
2. 修改多个参数时合并到一次 set_config 调用；不确定当前参数或字体名时先调用 get_state。
3. 字体只能使用 get_state 或 list_document_boxes 返回的 fonts 里的名称；字体大小不能超过行距。
4. 工具返回 ok=false 时，根据 error 提示修正参数后重试（最多一次）。
5. 用户的排版要求与规则冲突时，选择最接近的合理参数，并在最终回复中说明。
6. 所有操作完成后，用简洁的中文汇报：文本做了什么处理、参数改了哪些、文档文字框改了哪些、是否导出成功以及导出目录。"""


def _provider_attr(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


class AIClient:
    """OpenAI Chat Completions 兼容客户端（支持 tools/function calling）。"""

    def __init__(self, base_url: str, api_key: str, model: str = "", timeout: float = 120.0):
        base_url = (base_url or "").strip().rstrip("/")
        if not base_url:
            raise AIError("API Base URL 不能为空")
        if not base_url.startswith(("http://", "https://")):
            raise AIError("API Base URL 必须以 http:// 或 https:// 开头")
        self.base_url = base_url
        self.api_key = (api_key or "").strip()
        self.model = (model or "").strip()
        self.timeout = timeout

    @property
    def endpoint(self) -> str:
        if self.base_url.endswith("/chat/completions"):
            return self.base_url
        return self.base_url + "/chat/completions"

    def chat(self, messages: list[dict], model: str | None = None, tools: list[dict] | None = None,
             temperature: float = 0.6) -> dict:
        """发起一次对话请求，返回 assistant message 字典（可能包含 tool_calls）。"""
        model = (model or self.model or "").strip()
        if not model:
            raise AIError("模型名称不能为空")
        payload: dict = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "stream": False,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        request = urllib.request.Request(
            self.endpoint,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                raw = response.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                body = exc.read().decode("utf-8", errors="replace")
                data = json.loads(body)
                detail = (
                    _provider_attr(data.get("error"), "message", "")
                    if isinstance(data.get("error"), dict)
                    else str(data.get("error") or data.get("message") or "")
                ) or body[:200]
            except Exception:  # noqa: BLE001
                pass
            hints = {
                401: "（API Key 无效或未填写）",
                403: "（无权访问该模型或账号受限）",
                404: "（接口地址或模型名称有误）",
                429: "（请求过于频繁或额度不足）",
            }
            raise AIError(f"接口返回 HTTP {exc.code}{hints.get(exc.code, '')}：{detail}") from exc
        except urllib.error.URLError as exc:
            raise AIError(f"网络错误：无法连接 {self.endpoint}（{exc.reason}）") from exc
        except TimeoutError as exc:
            raise AIError(f"请求超时（>{self.timeout:.0f} 秒），请检查网络或换用更快的模型") from exc
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise AIError(f"接口返回的不是合法 JSON：{raw[:200]}") from exc
        if isinstance(data, dict) and data.get("error"):
            error = data["error"]
            msg = _provider_attr(error, "message", str(error))
            raise AIError(f"接口返回错误：{msg}")
        choices = data.get("choices") if isinstance(data, dict) else None
        if not choices:
            raise AIError(f"接口返回内容缺少 choices：{raw[:200]}")
        message = choices[0].get("message") or {}
        # 统一结构：只保留 role/content/tool_calls
        result: dict = {"role": "assistant", "content": message.get("content") or ""}
        if message.get("tool_calls"):
            result["tool_calls"] = message["tool_calls"]
            if not result["content"]:
                result["content"] = None
        return result


# ---------------------------------------------------------------------- 工具定义
def _tool(name: str, description: str, properties: dict | None = None, required: list[str] | None = None) -> dict:
    parameters: dict = {"type": "object", "properties": properties or {}}
    if required:
        parameters["required"] = required
    return {"type": "function", "function": {"name": name, "description": description, "parameters": parameters}}


TOOLS: list[dict] = [
    _tool(
        "get_state",
        "获取当前正文文本、当前排版参数、可用字体列表、纸张预设、风格预设、颜色选项与输出目录。",
    ),
    _tool(
        "set_text",
        "把待渲染的正文文本设置为 text。用于写入新文章、改写/润色/扩写/缩写/翻译后的结果，可同时设置段落首行缩进。",
        {
            "text": {"type": "string", "description": "要渲染的完整正文，可以包含换行符表示分段"},
            "paragraph_indent": {"type": "integer", "description": "（可选）段落首行缩进的全角字符数，0~8"},
        },
        ["text"],
    ),
    _tool(
        "set_style",
        "切换手写扰动风格预设，会自动设置六项扰动强度。",
        {"preset": {"type": "string", "enum": ["工整", "自然", "随性", "潦草"], "description": "风格预设名称"}},
        ["preset"],
    ),
    _tool(
        "set_config",
        "修改排版与风格参数，只需传入要修改的字段。纸张预设、字体大小、行距、字距、留白等单位为像素（96 DPI 下的逻辑像素）。",
        {
            "paper_preset": {
                "type": "string",
                "enum": ["默认 667x945", "A4 纵向", "A4 横向", "B5 纵向", "Letter 纵向"],
                "description": "纸张预设；也可改用 width 与 height 自定义",
            },
            "width": {"type": "integer", "description": "纸张宽度（像素）"},
            "height": {"type": "integer", "description": "纸张高度（像素）"},
            "font": {"type": "string", "description": "字体名称，必须是 get_state 返回的 fonts 中的一项"},
            "font_size": {"type": "integer", "description": "字体大小（像素），不能超过行距"},
            "line_spacing": {"type": "integer", "description": "行距（像素）"},
            "word_spacing": {"type": "integer", "description": "字距（像素），可为负"},
            "margin_top": {"type": "integer"},
            "margin_bottom": {"type": "integer"},
            "margin_left": {"type": "integer"},
            "margin_right": {"type": "integer"},
            "paragraph_indent": {"type": "integer", "description": "段落首行缩进（全角字符数 0~8）"},
            "background_style": {"type": "string", "enum": ["空白", "横线"]},
            "text_color": {"type": "string", "enum": ["黑色", "蓝黑", "蓝色", "红色", "铅笔灰", "白色"]},
            "background_color": {"type": "string", "enum": ["白色", "透明", "米黄"]},
            "line_spacing_sigma": {"type": "number", "description": "行间距扰动（0~20）"},
            "font_size_sigma": {"type": "number", "description": "字体大小扰动（0~20，且需小于字号 1/4）"},
            "word_spacing_sigma": {"type": "number", "description": "字间距扰动（0~20）"},
            "perturb_x_sigma": {"type": "number", "description": "横向笔画扰动（0~20）"},
            "perturb_y_sigma": {"type": "number", "description": "纵向笔画扰动（0~20）"},
            "perturb_theta_sigma": {"type": "number", "description": "旋转笔画扰动（0~1 弧度）"},
            "rate": {"type": "integer", "enum": [1, 2, 4, 8, 16, 32, 64], "description": "渲染精度倍率"},
            "seed": {"type": "integer", "description": "随机种子，用于复现排版"},
            "slant": {"type": "number", "description": "字迹倾斜度（-0.5~0.5，0 为直立，正数右倾）"},
            "baseline_sigma": {"type": "number", "description": "每行基线上下漂移（0~20）"},
            "line_theta_sigma": {"type": "number", "description": "整行倾斜角波动（0~0.05）"},
            "ink_variation": {"type": "number", "description": "每个字墨水深浅变化（0~0.45）"},
            "ink_weight": {"type": "number", "description": "笔画加粗程度（0~3）"},
            "clarity": {"type": "number", "description": "笔迹锐化清晰度增强（0~2）"},
        },
    ),
    _tool(
        "export",
        "按当前参数与当前正文导出文件到输出目录。",
        {
            "formats": {
                "type": "array",
                "items": {"type": "string", "enum": ["png", "pdf", "long"]},
                "description": "导出格式列表：png 分页图片、pdf 多页文档、long 长图（纵向拼接）",
            }
        },
        ["formats"],
    ),
    _tool(
        "list_document_boxes",
        "查看已导入的 PDF / Word 文档信息（页数、页面逻辑尺寸）与全部手写文字框（id、名称、页码、坐标 x/y/w/h、文字、字体、字号、对齐、是否溢出）。",
    ),
    _tool(
        "set_box_text",
        "向文档页面上的指定手写文字框写入或改写文本，可同时调整该文字框的字号、行距、对齐、缩进、字体、墨色与自动缩放。",
        {
            "box_id": {"type": "string", "description": "目标文字框 id 或名称（如 box1 / 文本框 1），先用 list_document_boxes 查看"},
            "text": {"type": "string", "description": "要写入文字框的完整文本，可用 \\n 分段"},
            "font_size": {"type": "integer", "description": "（可选）字号（页面逻辑像素 6~200）"},
            "line_spacing": {"type": "integer", "description": "（可选）行距（6~400）"},
            "align": {"type": "string", "enum": ["left", "center", "right"], "description": "（可选）对齐方式"},
            "paragraph_indent": {"type": "integer", "description": "（可选）段落首行缩进（0~8 个字符）"},
            "text_color": {"type": "string", "description": "（可选）墨色名称，如 蓝黑 / 黑色 / 蓝色"},
            "font": {"type": "string", "description": "（可选）字体名称，需在 fonts 列表中"},
            "auto_fit": {"type": "boolean", "description": "（可选）文字超出文字框时是否自动缩小字号"},
        },
        ["box_id", "text"],
    ),
    _tool(
        "create_box",
        "在已导入文档的指定页面上新建一个手写文字框并写入文本。坐标为页面逻辑像素（96 DPI），页面尺寸见 list_document_boxes 返回的 page_size。一个文档可创建多个文字框。",
        {
            "page": {"type": "integer", "description": "页码（从 0 开始）"},
            "x": {"type": "number", "description": "文字框左上角 x 坐标（页面逻辑像素）"},
            "y": {"type": "number", "description": "文字框左上角 y 坐标（页面逻辑像素）"},
            "w": {"type": "number", "description": "文字框宽度（页面逻辑像素）"},
            "h": {"type": "number", "description": "文字框高度（页面逻辑像素）"},
            "text": {"type": "string", "description": "文字框内的文本，可空字符串稍后再填"},
            "name": {"type": "string", "description": "（可选）文字框名称，如 选题意义"},
            "font": {"type": "string", "description": "（可选）字体名称"},
            "font_size": {"type": "integer", "description": "（可选）字号（默认 20）"},
            "line_spacing": {"type": "integer", "description": "（可选）行距"},
            "align": {"type": "string", "enum": ["left", "center", "right"], "description": "（可选）对齐方式"},
            "paragraph_indent": {"type": "integer", "description": "（可选）首行缩进（0~8）"},
            "text_color": {"type": "string", "description": "（可选）墨色名称，默认 蓝黑"},
            "auto_fit": {"type": "boolean", "description": "（可选）自动缩放适配，默认 true"},
        },
        ["page", "x", "y", "w", "h"],
    ),
    _tool(
        "delete_box",
        "删除文档页面上指定的手写文字框。",
        {"box_id": {"type": "string", "description": "要删除的文字框 id 或名称"}},
        ["box_id"],
    ),
    _tool(
        "export_document",
        "把已导入文档页面上所有文字框的手写笔迹合成回原文档并导出 PNG 分页图片 / PDF 多页文档 / 长图到输出目录。",
        {
            "formats": {
                "type": "array",
                "items": {"type": "string", "enum": ["png", "pdf", "long"]},
                "description": "导出格式，默认 [\"png\", \"pdf\"]",
            },
            "scale": {"type": "number", "description": "（可选）页面渲染倍率 1~4，默认 2.0"},
            "prefix": {"type": "string", "description": "（可选）导出文件名前缀，默认使用文档文件名"},
        },
    ),
]


def run_agent_loop(
    client,
    model: str,
    history: list[dict],
    user_message: str,
    execute_tool: Callable[[str, dict], dict],
    on_event: Callable | None = None,
    max_steps: int = 8,
    system_prompt: str = SYSTEM_PROMPT,
) -> tuple[str, list[dict]]:
    """执行一轮带工具调用的 AI 交互。

    Args:
        client: 具有 chat(messages, model=..., tools=...) 方法的客户端（AIClient 或测试替身）
        history: 之前的多轮对话（仅 user/assistant 文本）
        user_message: 本轮用户输入
        execute_tool: 执行工具的回调，签名 (name, args) -> dict（需包含 ok 字段）
        on_event: 事件回调 on_event(kind, name, args, result)
    Returns:
        (最终回复文本, 更新后的历史)
    """
    messages: list[dict] = [{"role": "system", "content": system_prompt}]
    messages.extend(history)
    messages.append({"role": "user", "content": user_message})

    for _step in range(max_steps):
        message = client.chat(messages=messages, model=model, tools=TOOLS)
        tool_calls = message.get("tool_calls") or []
        content = message.get("content") or ""
        if not tool_calls:
            final = content.strip() or "（AI 未返回文字内容）"
            new_history = list(history) + [
                {"role": "user", "content": user_message},
                {"role": "assistant", "content": final},
            ]
            return final, new_history
        messages.append({"role": "assistant", "content": message.get("content"), "tool_calls": tool_calls})
        for call in tool_calls:
            function = call.get("function") or {}
            name = function.get("name", "")
            raw_args = function.get("arguments") or "{}"
            if isinstance(raw_args, str):
                try:
                    args = json.loads(raw_args)
                except json.JSONDecodeError:
                    args = {}
                    result = {"ok": False, "error": "工具参数不是合法的 JSON"}
                else:
                    result = None
            else:
                args = raw_args
                result = None
            if result is None:
                try:
                    result = execute_tool(name, args if isinstance(args, dict) else {})
                except Exception as exc:  # noqa: BLE001
                    result = {"ok": False, "error": f"工具执行异常：{exc}"}
                if not isinstance(result, dict):
                    result = {"ok": True, "result": result}
                result.setdefault("ok", True)
            if on_event is not None:
                on_event("tool", name, args, result)
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.get("id", ""),
                    "content": json.dumps(result, ensure_ascii=False),
                }
            )
    final = "（已达到最大工具调用轮数，部分操作可能未完成，请检查当前状态或重试）"
    new_history = list(history) + [
        {"role": "user", "content": user_message},
        {"role": "assistant", "content": final},
    ]
    return final, new_history