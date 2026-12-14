from __future__ import annotations

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

import chess

from chess_studio.config import LLMProfile
from chess_studio.engines.base import EngineError
from chess_studio.engines.llm import LLMClient, LLMCoach, LLMEngine
from chess_studio.i18n import set_language


class _Handler(BaseHTTPRequestHandler):
    replies: list[str] = []
    requests: list[dict] = []

    def do_POST(self):  # noqa: N802 - http.server API
        length = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(self.rfile.read(length) or b"{}")
        type(self).requests.append({"path": self.path, "payload": payload})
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
