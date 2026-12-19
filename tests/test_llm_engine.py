from __future__ import annotations

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

import chess

from chess_studio.config import AppSettings, LLMProfile
from chess_studio.engines.base import EngineError, EngineResigned
from chess_studio.engines.llm import (
    LLMClient,
    LLMCoach,
    LLMEngine,
    is_resign_answer,
    reasoning_params,
)
from chess_studio.engines.registry import create_engine
from chess_studio.i18n import set_language


class _Handler(BaseHTTPRequestHandler):
    replies: list[str] = []
    requests: list[dict] = []

    def do_POST(self):  # noqa: N802 - http.server API
        length = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(self.rfile.read(length) or b"{}")
        type(self).requests.append({"path": self.path, "payload": payload})
        if payload.get("stream"):
            if self.path.endswith("/api/chat"):
                body = (
                    '{"message":{"content":"MOVE: "},"done":false}\n'
                    '{"message":{"content":"e2e4"},"done":true}\n'
                )
            elif self.path.endswith("/messages"):
                body = (
                    "event: content_block_delta\n"
                    'data: {"type":"content_block_delta","delta":'
                    '{"type":"text_delta","text":"MOVE: "}}\n\n'
                    "event: content_block_delta\n"
                    'data: {"type":"content_block_delta","delta":'
                    '{"type":"text_delta","text":"g1f3"}}\n\n'
                )
            else:
                body = (
                    'data: {"choices":[{"delta":{"content":"MOVE: "}}]}\n\n'
                    'data: {"choices":[{"delta":{"content":"e2e4"}}]}\n\n'
                    "data: [DONE]\n\n"
                )
            data = body.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if self.path.endswith("/api/chat"):
            body = json.dumps(
                {"message": {"role": "assistant", "content": "MOVE: d2d4"}}
            )
        elif self.path.endswith("/messages"):
            body = json.dumps(
                {"content": [{"type": "text", "text": "MOVE: g1f3"}]}
            )
        else:
            index = len(type(self).requests) - 1
            answer = type(self).replies[min(index, len(type(self).replies) - 1)]
            body = json.dumps(
                {"choices": [{"message": {"role": "assistant", "content": answer}}]}
            )
        data = body.encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):  # noqa: N802 - http.server API
        if self.path.endswith("/api/tags"):
            body = json.dumps({"models": [{"name": "test-model"}]})
        else:
            body = json.dumps({"data": [{"id": "test-model"}]})
        data = body.encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_args):  # silence test server
        return


class LLMEngineTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = HTTPServer(("127.0.0.1", 0), _Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.port = cls.server.server_address[1]

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self) -> None:
        set_language("zh")
        _Handler.replies = ["MOVE: e2e4"]
        _Handler.requests = []

    def profile(self, **overrides) -> LLMProfile:
        values = dict(
            id="test-llm",
            name="Test LLM",
            provider="openai",
            base_url=f"http://127.0.0.1:{self.port}/v1",
            model="test-model",
            timeout=5.0,
            max_retries=1,
        )
        values.update(overrides)
        return LLMProfile(**values)

    def test_best_move(self) -> None:
        engine = LLMEngine(self.profile())
        result = engine.best_move(chess.Board(), time_limit=0.1)
        self.assertEqual(result.move, chess.Move.from_uci("e2e4"))
        self.assertIn("MOVE: e2e4", result.comment)
        self.assertEqual(_Handler.requests[0]["payload"]["model"], "test-model")

    def test_retry_then_success(self) -> None:
        _Handler.replies = ["I like pizza", "MOVE: d2d4"]
        engine = LLMEngine(self.profile())
        result = engine.best_move(chess.Board(), time_limit=0.1)
        self.assertEqual(result.move, chess.Move.from_uci("d2d4"))
        self.assertEqual(len(_Handler.requests), 2)
        self.assertIn(
            "not a legal move",
            _Handler.requests[1]["payload"]["messages"][-1]["content"],
        )

    def test_fallback_to_random(self) -> None:
        _Handler.replies = ["no idea"]
        engine = LLMEngine(self.profile(max_retries=0, fallback_to_random=True))
        result = engine.best_move(chess.Board(), time_limit=0.1)
        self.assertIn(result.move, chess.Board().legal_moves)
        self.assertIn("随机", result.comment)

    def test_no_fallback_raises(self) -> None:
        _Handler.replies = ["no idea"]
        engine = LLMEngine(self.profile(max_retries=0, fallback_to_random=False))
        with self.assertRaises(EngineError):
            engine.best_move(chess.Board(), time_limit=0.1)

    def test_ping_and_models(self) -> None:
        ok, message = LLMEngine(self.profile()).ping()
        self.assertTrue(ok)
        self.assertIn("test-model", message)

    def test_coach(self) -> None:
        _Handler.replies = ["这是一步稳健的着法。"]
        coach = LLMCoach(self.profile())
        answer = coach.explain(chess.Board(), question="评价开局")
        self.assertEqual(answer, "这是一步稳健的着法。")

    def test_client_rejects_non_json(self) -> None:
        client = LLMClient(self.profile())
        self.assertEqual(client.list_models(), ["test-model"])

    def test_reasoning_params(self) -> None:
        self.assertEqual(reasoning_params("openai", "unsupported"), {})
        self.assertEqual(reasoning_params("openai", "off"), {})
        self.assertEqual(
            reasoning_params("openai", "high"), {"reasoning_effort": "high"}
        )
        self.assertEqual(
            reasoning_params("ollama", "off"), {"think": False}
        )
        self.assertEqual(reasoning_params("ollama", "on"), {"think": True})
        self.assertEqual(
            reasoning_params("anthropic", "low"),
            {"thinking": {"type": "enabled", "budget_tokens": 1024}},
        )
        self.assertEqual(
            reasoning_params("anthropic", "max"),
            {"thinking": {"type": "enabled", "budget_tokens": 8192}},
        )

    def test_reasoning_sent_in_payload(self) -> None:
        profile = self.profile(reasoning="high")
        LLMEngine(profile).best_move(chess.Board(), time_limit=0.1)
        self.assertEqual(
            _Handler.requests[0]["payload"].get("reasoning_effort"), "high"
        )

    def test_skill_level_is_sent_to_llm(self) -> None:
        engine = LLMEngine(self.profile(), skill_level=17)
        engine.best_move(chess.Board(), time_limit=0.1)
        system = _Handler.requests[0]["payload"]["messages"][0]["content"]
        self.assertIn("17/20", system)

    def test_game_overrides_do_not_mutate_profile(self) -> None:
        settings = AppSettings()
        profile = settings.llm_profiles[0]
        profile.provider = "openai"
        profile.base_url = f"http://127.0.0.1:{self.port}/v1"
        profile.model = "test-model"
        profile.reasoning = "off"
        profile.allow_resign = True
        engine = create_engine(
            f"llm:{profile.id}",
            settings,
            reasoning="high",
            allow_resign=False,
            skill_level=9,
        )
        self.assertIsInstance(engine, LLMEngine)
        assert isinstance(engine, LLMEngine)
        self.assertEqual(engine.profile.reasoning, "high")
        self.assertFalse(engine.profile.allow_resign)
        self.assertEqual(engine.skill_level, 9)
        # The stored profile keeps its original behaviour.
        self.assertEqual(profile.reasoning, "off")
        self.assertTrue(profile.allow_resign)
        engine.best_move(chess.Board(), time_limit=0.1)
        payload = _Handler.requests[0]["payload"]
        self.assertEqual(payload.get("reasoning_effort"), "high")
        system = payload["messages"][0]["content"]
        self.assertIn("9/20", system)
        self.assertNotIn("RESIGN", system)

    def test_resign_detection(self) -> None:
        self.assertTrue(is_resign_answer("RESIGN"))
        self.assertTrue(is_resign_answer("I will RESIGN now."))
        self.assertTrue(is_resign_answer("认输"))
        self.assertFalse(is_resign_answer("MOVE: e2e4"))
        self.assertFalse(is_resign_answer("Do not resign; play on."))

    def test_resign_raises_when_allowed(self) -> None:
        _Handler.replies = ["RESIGN"]
        engine = LLMEngine(self.profile(allow_resign=True))
        with self.assertRaises(EngineResigned):
            engine.best_move(chess.Board(), time_limit=0.1)

    def test_resign_rejected_when_disabled(self) -> None:
        _Handler.replies = ["RESIGN"]
        engine = LLMEngine(
            self.profile(allow_resign=False, max_retries=0, fallback_to_random=False)
        )
        with self.assertRaises(EngineError) as ctx:
            engine.best_move(chess.Board(), time_limit=0.1)
        self.assertNotIsInstance(ctx.exception, EngineResigned)

    def test_context_reaches_prompts(self) -> None:
        engine = LLMEngine(
            self.profile(), context_provider=lambda: "CTX-MARKER"
        )
        engine.best_move(chess.Board(), time_limit=0.1)
        messages = _Handler.requests[0]["payload"]["messages"]
        self.assertIn("CTX-MARKER", messages[1]["content"])
        self.assertIn("RESIGN", messages[0]["content"])

    def test_no_resign_instruction_when_disabled(self) -> None:
        engine = LLMEngine(self.profile(allow_resign=False))
        engine.best_move(chess.Board(), time_limit=0.1)
        messages = _Handler.requests[0]["payload"]["messages"]
        self.assertNotIn("RESIGN", messages[0]["content"])

    def test_stream_providers(self) -> None:
        for provider, base, expected in (
            ("openai", f"http://127.0.0.1:{self.port}/v1", "MOVE: e2e4"),
            ("ollama", f"http://127.0.0.1:{self.port}", "MOVE: e2e4"),
            ("anthropic", f"http://127.0.0.1:{self.port}/v1", "MOVE: g1f3"),
        ):
            profile = self.profile(provider=provider, base_url=base)
            deltas: list[str] = []
            answer = LLMClient(profile).chat_stream(
                [{"role": "user", "content": "hi"}], deltas.append
            )
            self.assertEqual(answer, expected)
            self.assertEqual("".join(deltas), expected)
            self.assertTrue(_Handler.requests[-1]["payload"]["stream"])

    def test_ollama_native_provider(self) -> None:
        profile = self.profile(
            provider="ollama", base_url=f"http://127.0.0.1:{self.port}"
        )
        result = LLMEngine(profile).best_move(chess.Board(), time_limit=0.1)
        self.assertEqual(result.move, chess.Move.from_uci("d2d4"))
        self.assertTrue(_Handler.requests[0]["path"].endswith("/api/chat"))
        ok, _ = LLMEngine(profile).ping()
        self.assertTrue(ok)

    def test_anthropic_provider(self) -> None:
        profile = self.profile(
            provider="anthropic",
            base_url=f"http://127.0.0.1:{self.port}/v1",
            api_key="secret",
        )
        result = LLMEngine(profile).best_move(chess.Board(), time_limit=0.1)
        self.assertEqual(result.move, chess.Move.from_uci("g1f3"))
        self.assertTrue(_Handler.requests[0]["path"].endswith("/messages"))
        ok, _ = LLMEngine(profile).ping()
        self.assertTrue(ok)


if __name__ == "__main__":
    unittest.main()
