# -*- coding: utf-8 -*-
import contextlib
import io
import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import ai_client  # noqa: E402
import cli  # noqa: E402
from ai_client import (  # noqa: E402
    AIClient,
    AIError,
    PROVIDERS,
    SYSTEM_PROMPT,
    TOOLS,
    get_provider,
    resolve_api_key,
    run_agent_loop,
)
from core import DEFAULT_PARAMS, validate_params  # noqa: E402
from tools import BasicTools  # noqa: E402


class FakeClient:
    """按脚本返回响应的聊天客户端替身。"""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def chat(self, messages, model=None, tools=None, temperature=0.6):
        self.calls.append({"messages": [dict(m) for m in messages], "model": model, "tools": tools})
        if not self.responses:
            raise AssertionError("FakeClient 响应已用完")
        return self.responses.pop(0)


def tool_call(call_id, name, args):
    return {
        "id": call_id,
        "type": "function",
        "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)},
    }


class ProviderTest(unittest.TestCase):
    def test_common_providers_present(self):
        ids = {p.id for p in PROVIDERS}
        for expected in ("deepseek", "dashscope", "zhipu", "moonshot", "siliconflow", "openai", "ollama", "custom"):
            self.assertIn(expected, ids)
        for provider in PROVIDERS:
            if provider.id != "custom":
                self.assertTrue(provider.base_url.startswith("http"))
                self.assertTrue(provider.default_model)
        self.assertFalse(get_provider("ollama").requires_key)
        self.assertIsNone(get_provider("not-exist"))

    def test_resolve_api_key(self):
        provider = get_provider("deepseek")
        with mock.patch.object(ai_client, "read_dotenv", return_value={}):
            with mock.patch.dict(os.environ, {"DEEPSEEK_API_KEY": "env-key-123"}):
                self.assertEqual(resolve_api_key(provider), "env-key-123")
                self.assertEqual(resolve_api_key(provider, "explicit"), "explicit")
            with mock.patch.dict(os.environ, {}, clear=True):
                self.assertEqual(resolve_api_key(provider), "")
                self.assertEqual(resolve_api_key(None, "x"), "x")
            self.assertEqual(resolve_api_key(get_provider("ollama")), "")

    def test_resolve_api_key_from_dotenv(self):
        provider = get_provider("deepseek")
        with mock.patch.dict(os.environ, {}, clear=True):
            # 标准变量名
            with mock.patch.object(ai_client, "read_dotenv", return_value={"DEEPSEEK_API_KEY": "dotenv-key"}):
                self.assertEqual(resolve_api_key(provider), "dotenv-key")
                self.assertIn(".env", ai_client.api_key_source(provider))
            # 简写名 deepseek（不区分大小写）
            with mock.patch.object(ai_client, "read_dotenv", return_value={"deepseek": "short-key"}):
                self.assertEqual(resolve_api_key(provider), "short-key")
            # 环境变量优先于 .env
            with mock.patch.dict(os.environ, {"DEEPSEEK_API_KEY": "env-key"}):
                with mock.patch.object(ai_client, "read_dotenv", return_value={"deepseek": "short-key"}):
                    self.assertEqual(resolve_api_key(provider), "env-key")
            # 显式传入优先于一切
            with mock.patch.object(ai_client, "read_dotenv", return_value={"deepseek": "short-key"}):
                self.assertEqual(resolve_api_key(provider, "explicit-key"), "explicit-key")
            # 其他服务商的 .env 不应被 DeepSeek 误用
            with mock.patch.object(ai_client, "read_dotenv", return_value={"openai": "sk-openai"}):
                self.assertEqual(resolve_api_key(provider), "")

    def test_dotenv_parsing_and_reading(self):
        parsed = ai_client.parse_dotenv(
            "\n# 注释\nDEEPSEEK_API_KEY=sk-abc  # 行尾注释\nexport deepseek=\"sk-quoted\"\n"
            "EMPTY=\nINVALID_LINE\nSINGLE='sk-single'\n"
        )
        self.assertEqual(parsed["DEEPSEEK_API_KEY"], "sk-abc")
        self.assertEqual(parsed["deepseek"], "sk-quoted")
        self.assertEqual(parsed["EMPTY"], "")
        self.assertEqual(parsed["SINGLE"], "sk-single")
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            env_file.write_text("deepseek=sk-file-key\n", encoding="utf-8")
            self.assertEqual(ai_client.read_dotenv(env_file), {"deepseek": "sk-file-key"})
        self.assertEqual(ai_client.read_dotenv(Path(tmp) / "missing.env"), {})

    def test_client_url_validation(self):
        with self.assertRaises(AIError):
            AIClient("", "k", "m")
        with self.assertRaises(AIError):
            AIClient("ftp://x", "k", "m")
        client = AIClient("https://api.deepseek.com/v1/", "k", "deepseek-chat")
        self.assertEqual(client.endpoint, "https://api.deepseek.com/v1/chat/completions")
        self.assertEqual(AIClient("https://x/v1/chat/completions", "k", "m").endpoint, "https://x/v1/chat/completions")
        with self.assertRaises(AIError):
            client.chat([{"role": "user", "content": "hi"}], model="")


class _Handler(BaseHTTPRequestHandler):
    mode = "ok"
    captured = {}

    def log_message(self, *args):  # 静默日志
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length).decode("utf-8")
        type(self).captured = {"path": self.path, "headers": dict(self.headers), "body": json.loads(body)}
        if type(self).mode == "ok":
            payload = {
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "你好，我是测试模型",
                            "tool_calls": [
                                {"id": "call_1", "type": "function", "function": {"name": "get_state", "arguments": "{}"}}
                            ],
                        }
                    }
                ]
            }
            data = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        elif type(self).mode == "unauthorized":
            data = json.dumps({"error": {"message": "Authentication Fails"}}).encode("utf-8")
            self.send_response(401)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        else:
            data = b"not json"
            self.send_response(500)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)


class AIClientHttpTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        _Handler.mode = "ok"
        _Handler.captured = {}
        self.client = AIClient(f"http://127.0.0.1:{self.port}/v1", "secret-key", "test-model", timeout=10)

    def test_chat_request_and_parse(self):
        message = self.client.chat(
            [{"role": "user", "content": "你好"}], tools=TOOLS, model="my-model"
        )
        captured = _Handler.captured
        self.assertEqual(captured["path"], "/v1/chat/completions")
        self.assertEqual(captured["headers"].get("Authorization"), "Bearer secret-key")
        self.assertEqual(captured["body"]["model"], "my-model")
        self.assertTrue(captured["body"]["stream"] is False)
        self.assertEqual(len(captured["body"]["tools"]), len(TOOLS))
        self.assertEqual(captured["body"]["tool_choice"], "auto")
        self.assertEqual(captured["body"]["messages"], [{"role": "user", "content": "你好"}])
        self.assertEqual(message["role"], "assistant")
        self.assertIn("tool_calls", message)
        self.assertEqual(message["content"], "你好，我是测试模型")

    def test_chat_plain_response(self):
        class PlainHandler(_Handler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                self.rfile.read(length)
                data = json.dumps({"choices": [{"message": {"role": "assistant", "content": "纯文本回复"}}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        server = ThreadingHTTPServer(("127.0.0.1", 0), PlainHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            client = AIClient(f"http://127.0.0.1:{server.server_address[1]}/v1", "", "m", timeout=10)
            message = client.chat([{"role": "user", "content": "hi"}])
            self.assertEqual(message, {"role": "assistant", "content": "纯文本回复"})
        finally:
            server.shutdown()
            server.server_close()

    def test_http_error_hints(self):
        _Handler.mode = "unauthorized"
        with self.assertRaises(AIError) as ctx:
            self.client.chat([{"role": "user", "content": "hi"}])
        self.assertIn("401", str(ctx.exception))
        self.assertIn("API Key", str(ctx.exception))
        self.assertIn("Authentication Fails", str(ctx.exception))
        _Handler.mode = "broken"
        with self.assertRaises(AIError) as ctx:
            self.client.chat([{"role": "user", "content": "hi"}])
        self.assertIn("500", str(ctx.exception))

    def test_network_error(self):
        client = AIClient("http://127.0.0.1:1/v1", "", "m", timeout=2)
        with self.assertRaises(AIError) as ctx:
            client.chat([{"role": "user", "content": "hi"}])
        self.assertIn("网络错误", str(ctx.exception))


class AgentLoopTest(unittest.TestCase):
    def test_tool_calls_then_final(self):
        client = FakeClient(
            [
                {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        tool_call("c1", "set_text", {"text": "改写后的文本"}),
                        tool_call("c2", "set_config", {"paper_preset": "A4 纵向", "font_size": 26}),
                    ],
                },
                {"role": "assistant", "content": "已完成改写与排版设置。"},
            ]
        )
        executed = []

        def execute(name, args):
            executed.append((name, args))
            return {"ok": True, "applied": args}

        events = []
        final, history = run_agent_loop(client, "m", [], "帮我改写并用 A4 纸", execute, on_event=lambda *e: events.append(e))
        self.assertEqual(final, "已完成改写与排版设置。")
        self.assertEqual(executed, [("set_text", {"text": "改写后的文本"}), ("set_config", {"paper_preset": "A4 纵向", "font_size": 26})])
        self.assertEqual(len(events), 2)
        self.assertEqual(events[0][1], "set_text")
        # 历史只保存可见对话
        self.assertEqual(history[-2], {"role": "user", "content": "帮我改写并用 A4 纸"})
        self.assertEqual(history[-1], {"role": "assistant", "content": "已完成改写与排版设置。"})
        # 第二次请求中包含 system + user + assistant(tool_calls) + 两个 tool 结果
        second_messages = client.calls[1]["messages"]
        self.assertEqual(second_messages[0]["role"], "system")
        self.assertEqual(second_messages[0]["content"], SYSTEM_PROMPT)
        self.assertEqual([m["role"] for m in second_messages], ["system", "user", "assistant", "tool", "tool"])
        self.assertEqual(second_messages[3]["tool_call_id"], "c1")
        self.assertEqual(second_messages[4]["tool_call_id"], "c2")
        self.assertTrue(json.loads(second_messages[3]["content"])["ok"])
        self.assertEqual(client.calls[0]["model"], "m")
        self.assertIs(client.calls[0]["tools"], TOOLS)

    def test_invalid_json_arguments(self):
        bad_call = {
            "id": "c1",
            "type": "function",
            "function": {"name": "set_config", "arguments": "{not valid json"},
        }
        client = FakeClient(
            [
                {"role": "assistant", "content": None, "tool_calls": [bad_call]},
                {"role": "assistant", "content": "参数格式错误，已跳过"},
            ]
        )
        executed = []
        final, _ = run_agent_loop(client, "m", [], "x", lambda n, a: executed.append(n) or {"ok": True})
        self.assertEqual(executed, [])
        self.assertEqual(final, "参数格式错误，已跳过")
        tool_message = client.calls[1]["messages"][-1]
        self.assertFalse(json.loads(tool_message["content"])["ok"])

    def test_tool_exception_is_reported(self):
        client = FakeClient(
            [
                {"role": "assistant", "content": None, "tool_calls": [tool_call("c1", "export", {"formats": ["png"]})]},
                {"role": "assistant", "content": "导出时出错"},
            ]
        )

        def execute(name, args):
            raise RuntimeError("磁盘已满")

        final, _ = run_agent_loop(client, "m", [], "x", execute)
        self.assertEqual(final, "导出时出错")
        result = json.loads(client.calls[1]["messages"][-1]["content"])
        self.assertFalse(result["ok"])
        self.assertIn("磁盘已满", result["error"])

    def test_max_steps(self):
        responses = [
            {"role": "assistant", "content": None, "tool_calls": [tool_call(f"c{i}", "get_state", {})]}
            for i in range(3)
        ]
        client = FakeClient(responses)
        final, history = run_agent_loop(client, "m", [], "x", lambda n, a: {"ok": True}, max_steps=2)
        self.assertIn("最大工具调用轮数", final)
        self.assertEqual(len(client.calls), 2)
        self.assertEqual(history[-1]["role"], "assistant")

    def test_history_is_preserved(self):
        client = FakeClient([{"role": "assistant", "content": "第二轮回复"}])
        history = [{"role": "user", "content": "第一轮"}, {"role": "assistant", "content": "第一轮回复"}]
        final, new_history = run_agent_loop(client, "m", history, "第二轮", lambda n, a: {"ok": True})
        self.assertEqual(final, "第二轮回复")
        self.assertEqual(len(new_history), 4)
        roles = [m["role"] for m in client.calls[0]["messages"]]
        self.assertEqual(roles, ["system", "user", "assistant", "user"])


class CliAITest(unittest.TestCase):
    def test_apply_params_helper(self):
        basic = BasicTools()
        params = dict(DEFAULT_PARAMS)
        params["default_font"] = BasicTools.get_ttf_file_path()[1][0]
        result = cli._ai_apply_params(params, {"paper_preset": "A4 纵向", "text_color": "蓝黑", "seed": 9}, basic)
        self.assertTrue(result["ok"], result)
        self.assertEqual((params["default_paper_x"], params["default_paper_y"]), (794, 1123))
        self.assertEqual(params["default_fill"], basic.font_color_dict["蓝黑"])
        self.assertEqual(params["default_seed"], 9)
        self.assertEqual(validate_params(params), [])
        # 错误场景
        self.assertFalse(cli._ai_apply_params(params, {"unknown_key": 1}, basic)["ok"])
        self.assertFalse(cli._ai_apply_params(params, {"font": "不存在的字体"}, basic)["ok"])
        self.assertFalse(cli._ai_apply_params(params, {"rate": 3}, basic)["ok"])
        self.assertFalse(cli._ai_apply_params(params, {"paper_preset": "自定义"}, basic)["ok"])
        self.assertFalse(cli._ai_apply_params(params, {"text_color": "彩虹色"}, basic)["ok"])
        self.assertFalse(cli._ai_apply_params(params, {"font_size": 40, "line_spacing": 30}, basic)["ok"])

    def test_cli_ai_missing_key(self):
        with mock.patch.object(ai_client, "read_dotenv", return_value={}):
            with mock.patch.dict(os.environ, {}, clear=True):
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = cli.main(["--ai", "帮我排版", "--ai-provider", "deepseek"])
        self.assertEqual(code, 2)
        self.assertIn("缺少 API Key", err.getvalue())

    def test_cli_ai_key_from_dotenv(self):
        captured = {}

        def fake_chat(self, **kw):
            captured["base_url"] = self.base_url
            captured["api_key"] = self.api_key
            captured["model"] = kw.get("model")
            return {"role": "assistant", "content": "已读取 .env 密钥"}

        with mock.patch.object(ai_client, "read_dotenv", return_value={"deepseek": "sk-from-dotenv"}):
            with mock.patch.dict(os.environ, {}, clear=True):
                with mock.patch.object(ai_client.AIClient, "chat", autospec=True, side_effect=fake_chat):
                    out, err = io.StringIO(), io.StringIO()
                    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                        code = cli.main(["--ai", "你好"])
        self.assertEqual(code, 0, err.getvalue())
        self.assertEqual(captured["api_key"], "sk-from-dotenv")
        self.assertEqual(captured["base_url"], "https://api.deepseek.com/v1")
        self.assertEqual(captured["model"], "deepseek-chat")
        self.assertIn("已读取 .env 密钥", out.getvalue())

    def test_cli_ai_unknown_provider(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["--ai", "x", "--ai-provider", "nope"])
        self.assertEqual(code, 2)
        self.assertIn("未知 AI 服务商", err.getvalue())

    def test_cli_ai_operates(self):
        responses = [
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    tool_call("c1", "get_state", {}),
                    tool_call("c2", "set_text", {"text": "AI 改写后的正文。\n第二段内容。", "paragraph_indent": 2}),
                    tool_call(
                        "c3",
                        "set_config",
                        {"paper_preset": "A4 纵向", "font_size": 22, "line_spacing": 40, "rate": 1,
                         "background_style": "横线", "background_color": "米黄", "text_color": "蓝黑", "seed": 77},
                    ),
                    tool_call("c4", "set_style", {"preset": "工整"}),
                    tool_call("c5", "export", {"formats": ["png", "pdf", "long"]}),
                ],
            },
            {"role": "assistant", "content": "已用 A4 横线稿纸导出 PNG、PDF 和长图。"},
        ]
        fake = FakeClient(responses)
        with tempfile.TemporaryDirectory() as tmp:
            out, err = io.StringIO(), io.StringIO()
            with mock.patch.object(ai_client.AIClient, "chat", autospec=True, side_effect=lambda self, **kw: fake.chat(**kw)):
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = cli.main(
                        ["--ai", "把文字改成两段，用 A4 横线米黄纸蓝黑墨水工整风格导出", "--ai-key", "test-key",
                         "--ai-provider", "deepseek", "-o", tmp]
                    )
            self.assertEqual(code, 0, err.getvalue())
            text_out = out.getvalue()
            self.assertIn("已用 A4 横线稿纸导出", text_out)
            self.assertIn("[AI 工具] set_config", err.getvalue())
            json_start = text_out.index("{")
            summary = json.loads(text_out[json_start:])
            self.assertEqual(summary["seed"], 77)
            self.assertEqual(summary["pages"], 1)
            self.assertTrue(Path(summary["png"][0]).is_file())
            self.assertTrue(Path(summary["pdf"]).is_file())
            self.assertTrue(Path(summary["long_image"]).is_file())
            # 验证工具调用时 AI 收到的状态里包含字体与预设
            tool_msgs = {m["tool_call_id"]: m for m in fake.calls[1]["messages"] if m.get("role") == "tool"}
            state_result = json.loads(tool_msgs["c1"]["content"])
            self.assertTrue(state_result["ok"])
            self.assertIn("fonts", state_result)
            self.assertIn("A4 纵向", state_result["paper_presets"])

    def test_cli_ai_invalid_tool_then_fix(self):
        responses = [
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [tool_call("c1", "set_config", {"font_size": 999})],
            },
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [tool_call("c2", "set_config", {"font_size": 24}), tool_call("c3", "set_text", {"text": "修正后的文字。"}), tool_call("c4", "export", {"formats": ["png"]})],
            },
            {"role": "assistant", "content": "已修正并导出。"},
        ]
        fake = FakeClient(responses)
        with tempfile.TemporaryDirectory() as tmp:
            out, err = io.StringIO(), io.StringIO()
            with mock.patch.object(ai_client.AIClient, "chat", autospec=True, side_effect=lambda self, **kw: fake.chat(**kw)):
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = cli.main(["--ai", "排版并导出", "--ai-key", "k", "-o", tmp, "--rate", "1", "--paper", "420x320",
                                     "--font-size", "20", "--line-spacing", "34"])
            self.assertEqual(code, 0, err.getvalue())
            self.assertIn("失败", err.getvalue())
            # 第一条 tool 消息应返回 ok=false
            tool_messages = [m for m in fake.calls[1]["messages"] if m.get("role") == "tool"]
            first_result = json.loads(tool_messages[0]["content"])
            self.assertFalse(first_result["ok"])
            self.assertIn("超出范围", first_result["error"])


if __name__ == "__main__":
    unittest.main()