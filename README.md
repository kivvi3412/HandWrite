# **HandWrite Studio** <sub>v2.2</sub>

> 手写工作室：把文字排版成自然的手写图片 / PDF，支持多页预览、随机种子复现、命令行批处理与 AI 自然语言操作；
> v2.2 新增 **PDF / Word 文档导入 + 页面多文字框手写填充**、**真人笔迹渲染引擎** 与 **全新视觉界面**。
> 本项目在原 [kivvi3412/HandWrite](https://github.com/kivvi3412/HandWrite) 基础上进行了 v2.x 全面升级。

![主界面](docs/v2_2_main_handwrite.png)

## **v2.2 新增亮点**

### 📄 文档填充模式（PDF / Word + 多文字框）
- **导入文档**：支持 `.pdf` 与 `.docx`（Word）。PDF 使用 PyMuPDF 渲染，Word 使用自研轻量渲染器（无需安装 Office / LibreOffice），按页面还原段落、表格、列宽、合并单元格、边框与页脚页码
- **页面框选文字框**：在左侧页面上按住鼠标拖拽即可框选文字区域创建文字框，**一个文档可创建任意多个文字框**；拖动移动、拖右下角手柄缩放、`Delete` 删除、双击开始输入
- **文字框内手写排版**：每个文字框独立设置文字内容、手写字体、字号、行距、对齐、首行缩进、墨色与自动缩放；文字超出框时自动缩小字号适配并给出溢出提醒
- **合成导出**：把全部文字框的手写笔迹叠加回原文档页面，导出 PNG 分页图片 / PDF 多页文档；导出倍率可选 x1.5 / x2 / x3
- **高清预览与缩放**：预览底图以 2.5 倍渲染，底部提供 `－` / 百分比 / `＋` / `适应窗口` 缩放控件，也支持 `Ctrl + 滚轮` 以鼠标位置为锚点缩放；已写入的文字框与手写笔迹会跟随页面一起缩放、移动
- **文字框配置持久化**：全部文字框（位置、文字、样式、随机种子）可保存/加载为 JSON，方便复用、分享或交给 AI 批量填写
- **示例模板**：`examples/shanxi_kaiti_boxes.json` 是《山西大学硕士开题报告模板.docx》的 22 个文字框示例配置（学院、日期、学生信息表、论文题目、选题意义、研究内容、研究目标、创新点、工作准备、完成时间、导师/学院意见），导入模板后点「加载文字框配置」即可看到完整效果并自行调整
- **拖放导入**：把 `.pdf` / `.docx` 直接拖进窗口即可进入文档模式；`.txt` / `.md` 拖入则进入手写纸张模式
- **AI 也能填文档**：新增 `list_document_boxes` / `set_box_text` / `create_box` / `delete_box` / `export_document` 五个 AI 工具（详见下文）

![文档填充模式](docs/v2_2_main_document.png)

### ✍ 真人笔迹引擎（`handwriting.py`）
- 自研增强渲染引擎，逐字控制字号、字距、位置、旋转、倾斜、墨色深浅；逐行加入基线漂移与整行轻微倾斜，避免机器排版般的“横平竖直”
- **笔触加粗**（`ink_weight`）与**清晰度增强**（`clarity`）：低倍率渲染时先 2× 超采样再 LANCZOS 缩小，并仅对笔迹层做锐化，边缘更干净锐利而不影响纸张/文档像素
- 风格页签新增 6 个可调参数：字迹倾斜、基线漂移、行倾角、墨色变化、笔触加粗、清晰增强（默认值已调好，直接可用）
- 中文标点避头尾更完善：`，。、；：？！）》」”’…—` 不出现在行首，`“（《「『【` 不出现在行尾

### 🎨 界面升级
- 全新 **渐变 Hero 顶栏** + 模式切换胶囊：`✍ 手写纸张` / `📄 文档填充` 一键切换
- 右侧圆角卡片面板、渐变页签、渐变主按钮、悬停/聚焦反馈、圆角滚动条与统一状态栏配色
- 文档模式三栏式面板：文字框列表（点击切换）、文字框内容与样式编辑区、导出设置与一键导出
- 画布文字框可视化：未选中为紫色虚线边框，选中为橙色实线 + 橙色拖拽手柄 + 名称标签，内容溢出显示红色虚线提醒

## **v2.x 升级亮点（v2.0 / v2.1）**

### 界面升级
- **全新四页签界面**：`内容 / 排版 / 风格 / 导出` 分区清晰，替换原先拥挤的单列布局
- **实时预览**：修改参数后自动刷新预览（400ms 防抖），预览自动降倍率以保证流畅
- **翻页导航**：上一页 / 下一页按钮 + 页码下拉框 + 页数显示
- **后台线程导出**：高倍率渲染不卡界面，实时显示渲染进度、用时与随机种子
- **状态提示**：参数不合法时在底部直接给出中文原因，不再崩溃或静默失败
- **快捷键**：`Ctrl+E` 导出、`Ctrl+S` 保存配置、`F5` 刷新预览
- **应用图标**与现代化 QSS 主题

### 内容升级
- **纸张预设**：默认 667×945、A4 纵/横、B5、Letter，或自定义宽高
- **风格预设**：工整 / 自然（默认）/ 随性 / 潦草，一键切换全部扰动参数，手动修改后自动变为「自定义」
- **更多颜色**：字体色（黑色、蓝黑、蓝色、红色、铅笔灰、白色）、背景色（白色、透明、米黄）
- **横线稿纸背景**：可选「横线」背景样式，自动按行距绘制横线
- **段落首行缩进**：自动为每个自然段添加全角缩进（0~8 字）
- **导入文本**：支持从 `.txt / .md` 导入（自动识别 UTF-8 / GB18030），实时字数统计

### 算法与导出升级
- **修复随机种子缺陷**：原版 `handwrite(text, template, "outpus")` 误把输出目录拼写当作 `seed` 传入——同一进程内每次导出排版完全相同，而跨进程又因字符串哈希随机化而不可复现。现在：
  - 留空 = 自动生成随机整数种子，每次点击「🎲 换一种排版」都会得到新布局
  - 填写整数 = 完全复现同一排版（状态栏会显示本次使用的种子）
- **多格式导出**：
  - `PNG` 分页图片（每次导出到 `outputs/<时间戳>/` 独立子目录，不再清空整个 `outputs` 目录）
  - `PDF` 多页文档（透明背景自动合成白底，页面物理尺寸与纸张一致）
  - `长图`：多页纵向无缝拼接为一张 PNG
- **参数校验**：字体大小 > 行距、纸张高度/宽度不足、字距过小、扰动过大、倍率过高导致输出超过 12000px 等都会给出中文提示
- **文本预处理**：统一换行符、去除行尾空白与末尾空行，按需添加段落缩进

### AI 升级（v2.1）
- **AI 页签**：接入常见大模型接口，用自然语言直接操作软件——改写正文、调整排版/风格参数、导出文件
- **OpenAI 兼容协议**：任何兼容 `/chat/completions` + `tools`（Function Calling）的服务均可接入
- **内置 8 种服务商预设**，自动填好 Base URL 与推荐模型：

  | 服务商 | Base URL | 默认模型 | API Key 环境变量 |
  | --- | --- | --- | --- |
  | DeepSeek | `https://api.deepseek.com/v1` | `deepseek-chat` | `DEEPSEEK_API_KEY` |
  | 通义千问（阿里云百炼） | `https://dashscope.aliyuncs.com/compatible-mode/v1` | `qwen-plus` | `DASHSCOPE_API_KEY` |
  | 智谱 GLM | `https://open.bigmodel.cn/api/paas/v4` | `glm-4-flash` | `ZHIPUAI_API_KEY` |
  | Kimi（月之暗面） | `https://api.moonshot.cn/v1` | `moonshot-v1-8k` | `MOONSHOT_API_KEY` |
  | 硅基流动 SiliconFlow | `https://api.siliconflow.cn/v1` | `Qwen/Qwen2.5-7B-Instruct` | `SILICONFLOW_API_KEY` |
  | OpenAI | `https://api.openai.com/v1` | `gpt-4o-mini` | `OPENAI_API_KEY` |
  | Ollama 本地模型 | `http://localhost:11434/v1` | `qwen2.5:7b` | 无需密钥 |
  | 自定义（OpenAI 兼容） | 自行填写 | 自行填写 | — |

- **默认使用 DeepSeek**：GUI 与 CLI 默认服务商均为 DeepSeek（`deepseek-chat`）
- **API Key 配置（项目目录 `.env`）**：在项目根目录（打包版为 exe 同级目录）新建 `.env` 文件，写入 `deepseek=sk-xxx` 或 `DEEPSEEK_API_KEY=sk-xxx` 即可，`deepseek` 等简写名不区分大小写；`.env` 已被 `.gitignore` 忽略，不会提交到仓库，可参考 `.env.example`
- **密钥解析优先级**：界面输入框 / `--ai-key` > 环境变量 > 项目目录 `.env`；GUI 会自动提示密钥来源
- **AI 可调用的工具（Function Calling）**：
  - `get_state`：读取当前正文、排版参数（含真人笔迹参数）、可用字体、纸张/风格/颜色预设、输出目录与文档状态
  - `set_text`：写入正文（AI 写作、改写、润色、扩写、缩写、翻译的结果直接落入输入框），可同时设置段落缩进
  - `set_config`：修改纸张预设/宽高、字体、字号、行距、字距、留白、缩进、字体色、背景色、背景样式、六项扰动、真人笔迹六项参数（slant / baseline_sigma / line_theta_sigma / ink_variation / ink_weight / clarity）、精度、随机种子
  - `set_style`：切换扰动风格预设（工整 / 自然 / 随性 / 潦草）
  - `export`：按当前设置导出 `png` / `pdf` / `long` 到当前输出目录
  - `list_document_boxes` / `set_box_text` / `create_box` / `delete_box` / `export_document`（v2.2）：查看文档文字框、向文字框写入/改写内容、新建多个文字框、删除文字框、合成导出文档
- **完整 Agent 循环**：支持多轮工具调用、参数越界自动纠错重试、多轮对话历史、对话与工具日志可视化
- **后台线程执行**：AI 请求不卡界面；工具调用通过阻塞信号回到主线程执行，导出期间界面保持响应
- **AI 命令行模式**：`--ai "自然语言指令"`，详见下文
- **安全**：API Key 可通过界面输入（仅保存在内存）、环境变量或项目目录 `.env` 提供（`.env` 默认被 `.gitignore` 忽略），不写入配置文件与日志；界面输入框为密码掩码

![AI 页签](docs/v2_ai_tab.png)

### 工程升级
- **资源路径解析**：打包为 exe 后不再依赖当前工作目录，`ttf_library` 与 `icon` 自动从 exe 同级目录或包内定位
- **字体列表稳定排序**，同时支持 `.ttf` 与 `.otf`
- **配置文件扩展**：新增 `seed`、`paragraph_indent`、`background_style`、`export_*` 字段，旧版 TOML 配置继续可用
- **命令行模式**（`cli.py`）：支持脚本/批处理生成，详见下文
- **自动化测试**：`tests/` 下 77 项单元测试（核心算法 / 导出 / 配置 / CLI / AI 客户端与工具 / GUI 冒烟 / 文档引擎与文档 GUI）
- **打包配置**：`HandWrite.spec`（PyInstaller onedir）+ 更新后的 GitHub Actions 发布工作流（自动测试并上传三平台发行包）

## **使用说明**

### 方式一：下载发行版（推荐）
从 Releases 下载对应平台的压缩包，解压后直接运行 `HandWrite.exe`（Windows）/ `HandWrite`（Linux / macOS）。
`ttf_library` 文件夹位于可执行文件同级目录，可自行增删 `.ttf / .otf` 字体（文件夹不能为空）。

### 方式二：从源码运行
```shell
uv sync
uv run python main.py
```
或使用 pip：
```shell
pip install -e .
python main.py
```

## **界面与功能**

| 页签 | 功能 |
| --- | --- |
| 内容 | 输入/粘贴/导入文字，段落首行缩进，字数统计 |
| 排版 | 纸张预设与宽高、字体、字体大小、行距、字距、上下左右留白 |
| 风格 | 扰动预设与六项扰动强度、真人笔迹六项参数（倾斜/基线漂移/行倾角/墨色变化/笔触加粗/清晰增强）、字体色、背景色、背景样式、随机种子与「换一种排版」 |
| 导出 | 渲染精度（x1~x64）、导出格式（PNG / PDF / 长图）、输出目录、导出按钮 |
| AI | 选择服务商、填写 API 地址 / Key / 模型，用自然语言让 AI 改写正文、改参数、填写文档文字框并导出 |

- 左侧为实时预览，底部可切换页码；右下角显示当前配置与状态信息。
- 「保存配置 / 加载配置」将全部参数存为 TOML 文件，方便复用。
- 顶部可切换 **手写纸张 / 文档填充** 两种模式；文档模式说明见上文 v2.2 亮点。

![风格页签](docs/v2_style_tab.png)

### 示例：A4 横线稿纸 + 米黄背景 + 蓝黑墨水
由命令行生成（`--background-style 横线 --background 米黄 --text-color 蓝黑`）：

![示例](docs/v2_example_ruled.png)

### 文档填充示例（山西大学硕士开题报告模板）
1. 点击顶部「📄 文档填充」→「导入 PDF / Word」，选择 `山西大学硕士开题报告模板.docx`（任意 `.pdf` / `.docx` 同理）；
2. 在左侧页面上**按住鼠标拖拽**框选空白区域，即可创建文字框；在右侧输入文字或让 AI 填写。可重复框选创建多个文字框；
3. 如需直接套用现成示例：点击「加载文字框配置」，选择 `examples/shanxi_kaiti_boxes.json`，22 个文字框会自动铺到 3 页模板对应栏目中；
4. 调整完毕后点击「导出手写文档」，选择精度（x1.5 / x2 / x3）与 PNG/PDF，输出到输出目录；想看细节可用底部 `＋` 或 `Ctrl + 滚轮` 放大页面。

示例配置合成效果（第 1 页，手写字体：上首鸿志手写体）：

![示例第1页](docs/v2_2_example_01.png)

### 排版要点（沿用原版说明）
- 两根横线之间为行距，两个字之间的距离为字距，字体大小不能超过行距；
- 留白分别为上、下、左、右；
- 扰动强度设为 0 可得到整齐的手写体，调大则更随意；
- 背景色选「透明」便于把输出叠加到其他图片/答题卡上打印；导出 PDF 时透明区域会自动铺白。

## **命令行模式**

```shell
# 直接生成（默认 PNG，输出到 outputs/<时间戳>/）
uv run python cli.py essay.txt -o outputs --formats png,pdf,long --rate 4 --seed 2026

# 使用预设与样式参数
uv run python cli.py essay.txt --paper "A4 纵向" --font "薛文轩钢笔楷体" \
    --preset 自然 --indent 2 --text-color 蓝黑 --background 米黄 --background-style 横线

# 查看可用字体 / 预设
uv run python cli.py --list-fonts
uv run python cli.py --list-presets
```
常用参数：`--paper`（预设名或 `宽x高`）、`--font`（字体名）、`--rate`、`--seed`、`--indent`、`--preset`、`--text-color`、`--background`、`--background-style`、`--formats png,pdf,long`、`--result-json`。
打包后的可执行文件同样支持命令行：`HandWrite.exe --cli essay.txt --formats pdf --result-json result.json`。

### 文档填充命令（v2.2）

```shell
# 导入 Word 模板，套用示例文字框 JSON，合成导出 PNG + PDF（倍率 x2）
uv run python cli.py --doc "山西大学硕士开题报告模板.docx" --boxes examples/shanxi_kaiti_boxes.json \
    --formats png,pdf --doc-scale 2 -o outputs

# 导入任意 PDF 文档 + 自备文字框 JSON（JSON 格式见 examples/shanxi_kaiti_boxes.json）
uv run python cli.py --doc report.pdf --boxes my_boxes.json --formats png,pdf,long --doc-scale 2 --result-json result.json

# 文档模式 + AI：让 DeepSeek 读取文字框、改写/填写内容并导出
uv run python cli.py --doc report.pdf --boxes my_boxes.json --ai "把「研究内容」文字框润色成更学术的三段，然后导出 PDF"
```

文档模式参数：`--doc`（PDF/Word 路径）、`--boxes`（文字框 JSON）、`--doc-scale`（导出倍率 1~4，默认 2.0）、`--doc-prefix`（导出文件名前缀）、`--save-boxes`（导出后回写文字框 JSON）、`--formats png,pdf,long`、`--result-json`。

### AI 操作模式

```shell
# 方式一（推荐）：在项目目录 .env 中配置密钥（已被 .gitignore 忽略）
#   deepseek=sk-xxx   或   DEEPSEEK_API_KEY=sk-xxx    （参考 .env.example）
# 方式二：设置环境变量（也可用 --ai-key 传入）
export DEEPSEEK_API_KEY=sk-xxx        # Windows PowerShell: $env:DEEPSEEK_API_KEY="sk-xxx"

# 让 AI 改写正文、设置排版并导出（默认服务商即为 DeepSeek）
uv run python cli.py essay.txt --ai "把正文润色得更口语化，用 A4 横线稿纸、米黄背景、蓝黑墨水、工整风格，导出 PDF 和长图"

# 只让 AI 操作参数（不提供文本文件也行，由 AI 自己写正文）
uv run python cli.py --ai "帮我写一段两百字的《春夜喜雨》赏析，用横线稿纸、蓝黑墨水、工整风格导出 PNG" --ai-provider dashscope --ai-model qwen-plus

# 切换服务商 / 自定义 OpenAI 兼容接口 / 本地 Ollama
uv run python cli.py essay.txt --ai "排版并导出 PDF" --ai-provider openai --ai-model gpt-4o-mini
uv run python cli.py essay.txt --ai "排版并导出 PDF" --ai-provider custom --ai-base-url http://localhost:8000/v1 --ai-model my-model
uv run python cli.py essay.txt --ai "排版并导出 PDF" --ai-provider ollama --ai-model qwen2.5:7b
```
AI 参数：`--ai`（自然语言指令）、`--ai-provider`（`deepseek / dashscope / zhipu / moonshot / siliconflow / openai / ollama / custom`）、`--ai-base-url`、`--ai-key`、`--ai-model`、`--result-json`。
运行过程中会在 stderr 输出每一步工具调用（`[AI 工具] set_config {...} -> 成功`），stdout 输出 AI 的最终回复及导出结果 JSON。

> **提示**：AI 需要模型支持 Function Calling（工具调用）。`deepseek-reasoner` 等推理模型可能不支持工具调用，请使用 `deepseek-chat` 或上表中的默认模型。

## **配置文件（TOML）**

```toml
width = 667
height = 945
ttf_selector = "D:/HandWrite/ttf_library/青叶手写体.ttf"
font_size = 30
line_spacing = 70
char_distance = 1
margin_top = 10
margin_bottom = 10
margin_left = 10
margin_right = 10
char_color = [0, 0, 0, 255]
background_color = [255, 255, 255, 255]
resolution = 4
paragraph_indent = 2
background_style = "横线"
line_spacing_sigma = 1.0
font_size_sigma = 1.0
word_spacing_sigma = 1.0
perturb_x_sigma = 1.0
perturb_y_sigma = 1.0
perturb_theta_sigma = 0.05
seed = 2026
export_png = true
export_pdf = true
export_long_image = false
```

## **开发、测试与打包**

```shell
uv sync --extra dist                # 安装运行 + 打包依赖
uv run python -m unittest discover -s tests -v   # 运行全部测试（Linux 无头环境需 QT_QPA_PLATFORM=offscreen）
uv run pyinstaller HandWrite.spec --noconfirm --clean   # 生成 dist/HandWrite/HandWrite.exe
```

项目结构：
```
main.py            图形界面入口（--cli 转发到命令行；含文档填充模式与 AI 文档工具）
cli.py             命令行模式（渲染参数、--ai 自然语言操作、--doc 文档填充）
ai_client.py       AI 接口：OpenAI 兼容客户端、8 种服务商预设、.env 密钥读取、工具定义与 Agent 循环
handwriting.py     增强手写渲染引擎（真人笔迹、倾斜/基线漂移/墨色变化/笔触加粗/超采样锐化）
document.py        文档填充引擎（PDF/Word 导入、文字框模型、自动缩放适配、笔迹合成导出）
docx_render.py     轻量 DOCX 页面渲染器（Qt 绘制段落/表格/页眉页脚，无需 Office）
doc_canvas.py      文档页面交互画布（QGraphicsView 框选、移动、缩放、删除文字框）
core.py            手写渲染核心（模板、文本预处理、渲染、PNG/PDF/长图导出、参数校验）
config.py          TOML 配置读写（含真人笔迹字段）
tools.py           资源定位、字体枚举、纸张/颜色/风格预设
QT_GUI/qt_gui.py   主界面（PySide6 纯代码构建，渐变主题、双模式切换、文档填充面板与 AI 页签）
examples/          示例：shanxi_kaiti_boxes.json（山西大学开题报告模板文字框配置）
tests/             单元测试（核心 / CLI / AI / GUI / 文档引擎 / 文档 GUI）
HandWrite.spec     PyInstaller 打包配置
ttf_library/       字体库（可自行增删 .ttf / .otf）
```

## **更新日志**

### v2.2.0
- 新增 `handwriting.py` 增强手写引擎：逐字倾斜/抖动/墨色变化、逐行基线漂移与行倾角、笔触加粗、2× 超采样 + 笔迹层锐化清晰度增强；新增 6 个真人笔迹参数并接入 GUI 风格页签、TOML 配置、CLI 与 AI `set_config`
- 新增 `docx_render.py`：纯 PySide6 轻量 DOCX 渲染器（段落/字体/对齐/缩进/颜色、表格列宽/行高/合并单元格/底纹/边框、页脚页码），无需安装 Office/LibreOffice
- 新增 `document.py`：PDF（PyMuPDF）与 Word（.docx）导入、`TextBox`/`DocumentProject` 模型、多文字框增删改查、自动缩放适配与溢出提示、透明笔迹合成、PNG/PDF/长图导出、文字框 JSON 保存/加载
- 新增 `doc_canvas.py` 与 GUI 文档填充模式：页面拖拽框选创建多个文字框、选中/移动/缩放/删除/双击编辑、文字框列表与属性面板、导出精度选择、加载/保存文字框配置 JSON、拖放导入 PDF/Word
- 界面焕新：渐变 Hero 顶栏、模式切换胶囊、圆角卡片面板、渐变页签与主按钮、画布文字框可视化（选中橙色手柄、溢出红色提醒）
- AI 工具新增 `list_document_boxes`、`set_box_text`、`create_box`、`delete_box`、`export_document`，系统提示词补充文档填充工作流；CLI 新增 `--doc / --boxes / --doc-scale / --doc-prefix / --save-boxes`，并支持 `--doc ... --ai ...` 文档模式 AI 操作
- 新增《山西大学硕士开题报告模板.docx》示例配置 `examples/shanxi_kaiti_boxes.json`（22 个文字框，覆盖 3 页全部栏目）
- 测试增至 77 项（新增文档引擎 10 项、文档 GUI 8 项）

### v2.1.0
- 新增 `ai_client.py`：OpenAI 兼容 Chat Completions 客户端（标准库实现，支持 tools/Function Calling）
- 新增 AI 页签：8 种服务商预设（DeepSeek / 通义千问 / 智谱 GLM / Kimi / 硅基流动 / OpenAI / Ollama / 自定义）、模型可编辑、API Key 密码掩码、对话与工具日志、清空对话
- AI 可直接调用 5 个工具：`get_state`、`set_text`、`set_config`、`set_style`、`export`，实现自然语言操作排版、改写正文并导出
- 新增命令行 `--ai` 模式（`--ai-provider / --ai-base-url / --ai-key / --ai-model`）
- 默认服务商为 DeepSeek；支持从项目目录 `.env` 读取 API Key（兼容 `deepseek=xxx` 与 `DEEPSEEK_API_KEY=xxx`，优先级：显式输入 > 环境变量 > `.env`），`.env` 已加入 `.gitignore` 并附带 `.env.example`
- AI 相关测试增至 26 项（HTTP 模拟服务、Agent 循环、`.env` 读取、CLI 与 GUI 全流程），测试总数达到 59 项

### v2.0.0
- 重做 PySide6 界面：四页签布局、实时预览、翻页导航、后台导出、状态提示、快捷键、应用图标
- 修复随机种子被误传为 `"outpus"` 的问题，新增整数种子复现与「换一种排版」
- 新增纸张/风格预设、颜色扩展、横线稿纸背景、段落首行缩进、文本导入
- 新增 PDF 多页导出与长图导出；导出改为时间戳子目录，不再清空 `outputs`
- 新增参数中文校验、渲染尺寸上限保护、CLI 命令行模式
- 新增 33 项单元测试、PyInstaller 打包配置与三平台 Release 工作流
- 保留原版 `handwrite_generator.generate_image` 兼容接口

## **许可证说明**

原仓库 `kivvi3412/HandWrite` **未包含任何开源许可证文件**（无 LICENSE），按著作权法默认「保留所有权利」。
本版本是对原项目的修改建议，原始代码与字体的版权归各自作者所有；在原作者明确补充许可证之前，请勿将本衍生版本用于独立再分发。
第三方依赖：`handright`（BSD-3-Clause）、`PySide6`（LGPL-3.0）、`Pillow`（MIT-CMU）、`toml`（MIT）；`ttf_library` 内字体版权归各字体作者所有。