"""LLM adapters.

Supports three API styles from one profile list:

* ``openai``    — OpenAI-compatible ``/chat/completions`` (Ollama /v1,
                  LM Studio, llama.cpp, vLLM, DeepSeek, OpenRouter, OpenAI…)
* ``ollama``    — Ollama's native ``/api/chat``
* ``anthropic`` — Anthropic Messages API

The move adapter turns a position into a compact prompt, parses the answer
back into a *legal* :class:`chess.Move`, retries once, and optionally falls back
to a random legal move so a hallucinating model cannot freeze the game.
"""

from __future__ import annotations

import json
import random
import re
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from contextlib import closing
from typing import Any

import chess

from ..config import LLMProfile
from ..i18n import tr
from .base import (
    ChessEngine,
    EngineError,
    EngineResigned,
    EngineResult,
    EngineUnavailable,
)

_UCI_RE = re.compile(
    r"(?<![A-Za-z0-9])([a-h][1-8][a-h][1-8][qrbnQRBN]?)(?![A-Za-z0-9])"
)
_MARKER_RE = re.compile(
    r"(?:bestmove|move|走法|选择)\s*[:：]?\s*([a-h][1-8][a-h][1-8][qrbnQRBN]?)",
    re.IGNORECASE,
)
_CHOICE_RE = re.compile(
    r"(?:i\s+(?:pick|choose|play|select)|pick|choose|play|select|"
    r"best(?:\s+move)?(?:\s+is)?|recommend|选择|推荐|最佳|走)\s*[:：]?\s*"
    r"([a-h][1-8][a-h][1-8][qrbnQRBN]?)",
    re.IGNORECASE,
)
_RESIGN_RE = re.compile(r"\bRESIGN\b|认输")

REASONING_LEVELS = ("unsupported", "off", "on", "low", "high", "max")


def is_resign_answer(text: str) -> bool:
    """Whether a model answer asks to resign (``RESIGN`` or ``认输``)."""
    return bool(_RESIGN_RE.search(text or ""))


def reasoning_params(provider: str, level: str) -> dict[str, Any]:
    """Provider-specific payload keys for a reasoning level.

    ``unsupported`` and ``off`` produce no keys (the provider default), while
    enabled levels map onto each API's own vocabulary.
    """
    if level not in REASONING_LEVELS or level == "unsupported":
        return {}
    provider = provider.lower()
    if level == "off":
        # OpenAI-compatible and Anthropic APIs disable reasoning by omission;
        # Ollama has an explicit switch.
        return {"think": False} if provider == "ollama" else {}
    if provider == "anthropic":
        budget = {"on": 2048, "low": 1024, "high": 4096, "max": 8192}[level]
        return {"thinking": {"type": "enabled", "budget_tokens": budget}}
    if provider == "ollama":
        if level == "on":
            return {"think": True}
        return {"think": "low" if level == "low" else "high"}
    effort = {"on": "medium", "low": "low", "high": "high", "max": "high"}[level]
    return {"reasoning_effort": effort}


class LLMClient:
    """A small provider-aware chat client using only the standard library."""

    def __init__(self, profile: LLMProfile) -> None:
        self.profile = profile

    # ------------------------------------------------------------------ URLs
    def _base(self) -> str:
        base = self.profile.base_url.strip().rstrip("/")
        if not base:
            raise EngineUnavailable(tr("llm.empty_url"))
        return base

    def _endpoint(self, suffix: str) -> str:
        base = self._base()
        for marker in ("/chat/completions", "/api/chat", "/messages", "/api"):
            if base.endswith(marker):
                base = base[: -len(marker)]
                break
        return f"{base}/{suffix.lstrip('/')}"

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        provider = self.profile.provider.lower()
        if provider == "anthropic":
            headers["anthropic-version"] = "2023-06-01"
            if self.profile.api_key:
                headers["x-api-key"] = self.profile.api_key
        elif self.profile.api_key:
            headers["Authorization"] = f"Bearer {self.profile.api_key}"
        return headers

    def _request(
        self,
        url: str,
        *,
        method: str = "GET",
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        data = None
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(
            url, data=data, headers=self._headers(), method=method
        )
        try:
            with urllib.request.urlopen(
                request, timeout=self.profile.timeout
            ) as response:
                body = response.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:500]
            raise EngineError(
                tr("llm.http_error", code=exc.code, detail=detail)
            ) from exc
        except urllib.error.URLError as exc:
            raise EngineUnavailable(
                tr("llm.connect_error", url=url, reason=exc.reason)
            ) from exc
        except TimeoutError as exc:
            raise EngineError(
                tr("llm.timeout", seconds=self.profile.timeout)
            ) from exc
        try:
            return json.loads(body)
        except ValueError as exc:
            raise EngineError(tr("llm.bad_json", detail=body[:300])) from exc

    # ------------------------------------------------------------------ API
    def chat(self, messages: list[dict[str, str]]) -> str:
        provider = self.profile.provider.lower()
        if provider == "ollama":
            return self._chat_ollama(messages)
        if provider == "anthropic":
            return self._chat_anthropic(messages)
        return self._chat_openai(messages)

    def chat_stream(
        self,
        messages: list[dict[str, str]],
        on_delta: Callable[[str], None],
    ) -> str:
        """Stream a chat answer, calling *on_delta* for every text chunk."""
        provider = self.profile.provider.lower()
        if provider == "ollama":
            return self._stream_ollama(messages, on_delta)
        if provider == "anthropic":
            return self._stream_anthropic(messages, on_delta)
        return self._stream_openai(messages, on_delta)

    # -------------------------------------------------------------- payloads
    def _openai_payload(self, messages: list[dict[str, str]]) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.profile.model,
            "messages": messages,
            "temperature": float(self.profile.temperature),
            "max_tokens": int(self.profile.max_tokens),
            "stream": False,
        }
        payload.update(
            reasoning_params(self.profile.provider, self.profile.reasoning)
        )
        return payload

    def _ollama_payload(self, messages: list[dict[str, str]]) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.profile.model,
            "messages": messages,
            "stream": False,
            "options": {
                "temperature": float(self.profile.temperature),
                "num_predict": int(self.profile.max_tokens),
            },
        }
        payload.update(
            reasoning_params(self.profile.provider, self.profile.reasoning)
        )
        return payload

    def _anthropic_payload(self, messages: list[dict[str, str]]) -> dict[str, Any]:
        system_parts = [
            item.get("content", "")
            for item in messages
            if item.get("role") == "system"
        ]
        anthropic_messages = [
            item for item in messages if item.get("role") != "system"
        ]
        max_tokens = int(self.profile.max_tokens)
        temperature = float(self.profile.temperature)
        extra = reasoning_params(
            self.profile.provider, self.profile.reasoning
        )
        thinking = extra.get("thinking")
        if isinstance(thinking, dict) and thinking.get("type") == "enabled":
            budget = int(thinking.get("budget_tokens", 1024))
            max_tokens = max(max_tokens, budget + 1024)
            # Extended thinking only accepts the provider's default temperature.
            temperature = 1.0
        payload: dict[str, Any] = {
            "model": self.profile.model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "system": "\n".join(system_parts),
            "messages": anthropic_messages,
            "stream": False,
        }
        payload.update(extra)
        return payload

    # ----------------------------------------------------------- non-stream
    def _chat_openai(self, messages: list[dict[str, str]]) -> str:
        data = self._request(
            self._endpoint("chat/completions"),
            method="POST",
            payload=self._openai_payload(messages),
        )
        try:
            content = data["choices"][0]["message"].get("content", "")
        except (KeyError, IndexError, TypeError) as exc:
            raise EngineError(
                tr("llm.bad_response", detail=str(data)[:300])
            ) from exc
        return _content_text(content)

    def _chat_ollama(self, messages: list[dict[str, str]]) -> str:
        data = self._request(
            self._endpoint("api/chat"),
            method="POST",
            payload=self._ollama_payload(messages),
        )
        try:
            if isinstance(data.get("message"), dict):
                return _content_text(data["message"].get("content", ""))
            return _content_text(data.get("response", ""))
        except (AttributeError, TypeError) as exc:
            raise EngineError(
                tr("llm.bad_response", detail=str(data)[:300])
            ) from exc

    def _chat_anthropic(self, messages: list[dict[str, str]]) -> str:
        data = self._request(
            self._endpoint("messages"),
            method="POST",
            payload=self._anthropic_payload(messages),
        )
        try:
            parts = data.get("content", [])
            if isinstance(parts, list):
                text = "".join(
                    str(part.get("text", ""))
                    for part in parts
                    if isinstance(part, dict) and part.get("type", "text") == "text"
                ).strip()
                if text:
                    return text
        except (AttributeError, TypeError) as exc:
            raise EngineError(
                tr("llm.bad_response", detail=str(data)[:300])
            ) from exc
        raise EngineError(tr("llm.bad_response", detail=str(data)[:300]))

    # -------------------------------------------------------------- streaming
    def _open_stream(self, url: str, payload: dict[str, Any]):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(
            url, data=data, headers=self._headers(), method="POST"
        )
        try:
            return urllib.request.urlopen(request, timeout=self.profile.timeout)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:500]
            raise EngineError(
                tr("llm.http_error", code=exc.code, detail=detail)
            ) from exc
        except urllib.error.URLError as exc:
            raise EngineUnavailable(
                tr("llm.connect_error", url=url, reason=exc.reason)
            ) from exc
        except TimeoutError as exc:
            raise EngineError(
                tr("llm.timeout", seconds=self.profile.timeout)
            ) from exc

    @staticmethod
    def _iter_sse_text(response) -> Iterator[dict[str, Any]]:
        """Yield parsed JSON objects from ``data:`` lines (OpenAI/Anthropic)."""
        for raw in response:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            body = line[5:].strip()
            if not body or body == "[DONE]":
                if body == "[DONE]":
                    return
                continue
            try:
                item = json.loads(body)
            except ValueError:
                continue
            if isinstance(item, dict):
                yield item

    def _stream_openai(
        self,
        messages: list[dict[str, str]],
        on_delta: Callable[[str], None],
    ) -> str:
        payload = self._openai_payload(messages)
        payload["stream"] = True
        parts: list[str] = []
        with closing(self._open_stream(self._endpoint("chat/completions"), payload)) as response:
            for item in self._iter_sse_text(response):
                try:
                    choices = item["choices"]
                    delta = choices[0].get("delta") or {}
                except (KeyError, IndexError, TypeError):
                    continue
                text = delta.get("content") or ""
                if text:
                    parts.append(str(text))
                    on_delta(str(text))
        answer = "".join(parts).strip()
        if not answer:
            raise EngineError(tr("llm.bad_response", detail="empty stream"))
        return answer

    def _stream_ollama(
        self,
        messages: list[dict[str, str]],
        on_delta: Callable[[str], None],
    ) -> str:
        payload = self._ollama_payload(messages)
        payload["stream"] = True
        parts: list[str] = []
        with closing(self._open_stream(self._endpoint("api/chat"), payload)) as response:
            for raw in response:
                line = raw.decode("utf-8", "replace").strip()
                if not line:
                    continue
                try:
                    item = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(item, dict):
                    continue
                message = item.get("message")
                text = ""
                if isinstance(message, dict):
                    text = str(message.get("content") or "")
                elif item.get("response"):
                    text = str(item.get("response"))
                if text:
                    parts.append(text)
                    on_delta(text)
                if item.get("done"):
                    break
        answer = "".join(parts).strip()
        if not answer:
            raise EngineError(tr("llm.bad_response", detail="empty stream"))
        return answer

    def _stream_anthropic(
        self,
        messages: list[dict[str, str]],
        on_delta: Callable[[str], None],
    ) -> str:
        payload = self._anthropic_payload(messages)
        payload["stream"] = True
        parts: list[str] = []
        with closing(self._open_stream(self._endpoint("messages"), payload)) as response:
            for item in self._iter_sse_text(response):
                if item.get("type") != "content_block_delta":
                    continue
                delta = item.get("delta")
                if not isinstance(delta, dict):
                    continue
                text = delta.get("text") or ""
                if delta.get("type") == "text_delta" and text:
                    parts.append(str(text))
                    on_delta(str(text))
        answer = "".join(parts).strip()
        if not answer:
            raise EngineError(tr("llm.bad_response", detail="empty stream"))
        return answer

    def list_models(self) -> list[str]:
        provider = self.profile.provider.lower()
        if provider == "anthropic":
            return []
        if provider == "ollama":
            data = self._request(self._endpoint("api/tags"))
            items = data.get("models") if isinstance(data, dict) else None
            if not isinstance(items, list):
                return []
            return [
                str(item.get("name", ""))
                for item in items
                if isinstance(item, dict) and item.get("name")
            ]

        data = self._request(self._endpoint("models"))
        items = data.get("data") if isinstance(data, dict) else None
        if not isinstance(items, list):
            return []
        return [
            str(item.get("id", ""))
            for item in items
            if isinstance(item, dict) and item.get("id")
        ]


def _content_text(content: Any) -> str:
    if isinstance(content, list):
        return "".join(
            part.get("text", "") if isinstance(part, dict) else str(part)
            for part in content
        ).strip()
    return str(content or "").strip()


def _history_san(board: chess.Board) -> list[str]:
    """Replay the move stack from the root, returning SAN tokens."""
    if not board.move_stack:
        return []
    replay = board.root().copy(stack=False)
    result: list[str] = []
    for move in board.move_stack:
        try:
            result.append(replay.san(move))
            replay.push(move)
        except (ValueError, AssertionError):
            break
    return result


def _legal_maps(
    board: chess.Board,
) -> tuple[dict[str, chess.Move], dict[str, chess.Move]]:
    by_uci: dict[str, chess.Move] = {}
    by_san: dict[str, chess.Move] = {}
    for move in board.legal_moves:
        by_uci[move.uci().lower()] = move
        try:
            san = board.san(move)
        except (ValueError, AssertionError):
            san = ""
        if san:
            by_san[_normalise_san(san)] = move
    return by_uci, by_san


def _normalise_san(san: str) -> str:
    return (
        san.replace("+", "")
        .replace("#", "")
        .replace("!", "")
        .replace("?", "")
        .strip()
        .lower()
    )


def parse_uci_move(text: str, board: chess.Board) -> chess.Move | None:
    """Extract the first legal move from a free-form model answer."""
    if not text:
        return None
    by_uci, by_san = _legal_maps(board)
    cleaned = text.replace("’", "'").replace("`", " ")

    # 1. Explicit ``MOVE: e2e4`` style markers.
    for match in _MARKER_RE.finditer(cleaned):
        candidate = match.group(1).lower()
        if candidate in by_uci:
            return by_uci[candidate]

    # 1b. Natural-language choices such as "I pick d2d4" or "选择 e2e4".
    for match in _CHOICE_RE.finditer(cleaned):
        candidate = match.group(1).lower()
        if candidate in by_uci:
            return by_uci[candidate]

    # 2. Any legal UCI token (also accepts e2-e4 and e2 e4).
    for match in _UCI_RE.finditer(cleaned):
        candidate = match.group(1).lower()
        if candidate in by_uci:
            return by_uci[candidate]

    # 3. SAN tokens, including answers like "Nf3" or "1... Nf6".
    tokens = re.findall(
        r"[KQRBN]?[a-h]?[1-8]?x?[a-h][1-8](?:=[QRBN])?[+#]?", cleaned
    )
    for token in tokens:
        candidate = _normalise_san(token)
        if candidate in by_san:
            return by_san[candidate]

    # 4. Last resort: check whether a normalised SAN appears anywhere.
    normalised = _normalise_san(cleaned)
    for san, move in sorted(by_san.items(), key=lambda item: -len(item[0])):
        if san and san in normalised:
            return move
    return None


class LLMEngine(ChessEngine):
    def __init__(
        self,
        profile: LLMProfile,
        *,
        seed: int | None = None,
        context_provider: Callable[[], str] | None = None,
        skill_level: int | None = None,
    ) -> None:
        self.profile = profile
        self.id = f"llm:{profile.id}"
        self.name = profile.name or tr("engine.llm")
        self.client = LLMClient(profile)
        self._rng = random.Random(seed)
        self.context_provider = context_provider
        self.skill_level = (
            None if skill_level is None else max(0, min(20, int(skill_level)))
        )

    def _context(self) -> str:
        if self.context_provider is None:
            return "-"
        try:
            return self.context_provider() or "-"
        except Exception:  # noqa: BLE001 - context must never break a move
            return "-"

    def _system_prompt(self) -> str:
        text = tr("prompt.move_system")
        if self.skill_level is not None:
            text = f"{text}\n{tr('prompt.skill_level', skill=self.skill_level)}"
        if self.profile.allow_resign:
            text = f"{text}\n{tr('prompt.move_resign')}"
        return text

    def _messages(
        self, board: chess.Board, *, correction: str | None = None
    ) -> list[dict[str, str]]:
        legal = " ".join(move.uci() for move in board.legal_moves)
        history = " ".join(_history_san(board)) or "-"
        side = tr("side.white") if board.turn == chess.WHITE else tr("side.black")
        last_move = board.peek().uci() if board.move_stack else "-"
        user = tr(
            "prompt.move_user",
            fen=board.fen(),
            side=side,
            last_move=last_move,
            history=history,
            board=board,
            legal=legal,
            context=self._context(),
        )
        messages = [
            {"role": "system", "content": self._system_prompt()},
            {"role": "user", "content": user},
        ]
        if correction:
            messages.append({"role": "assistant", "content": correction})
            messages.append(
                {"role": "user", "content": tr("prompt.move_correction")}
            )
        return messages

    def best_move(
        self,
        board: chess.Board,
        *,
        time_limit: float = 1.0,
        depth: int | None = None,
    ) -> EngineResult:
        started = time.perf_counter()
        legal_moves = list(board.legal_moves)
        if not legal_moves:
            return EngineResult(
                engine_name=self.name, comment=tr("error.no_legal_moves")
            )

        raw_answers: list[str] = []
        for _ in range(max(0, int(self.profile.max_retries)) + 1):
            try:
                answer = self.client.chat(
                    self._messages(
                        board, correction=raw_answers[-1] if raw_answers else None
                    )
                )
            except EngineError:
                if self.profile.fallback_to_random:
                    move = self._rng.choice(legal_moves)
                    return EngineResult(
                        move=move,
                        engine_name=self.name,
                        elapsed=time.perf_counter() - started,
                        comment=tr("llm.failed_fallback_comment"),
                    )
                raise
            raw_answers.append(answer)
            if self.profile.allow_resign and is_resign_answer(answer):
                raise EngineResigned(tr("llm.resigned"))
            move = parse_uci_move(answer, board)
            if move is not None:
                return EngineResult(
                    move=move,
                    engine_name=self.name,
                    elapsed=time.perf_counter() - started,
                    comment=answer,
                    raw=answer,
                )

        if not self.profile.fallback_to_random:
            raise EngineError(
                tr("llm.invalid_moves", answers="\n---\n".join(raw_answers))
            )
        move = self._rng.choice(legal_moves)
        return EngineResult(
            move=move,
            engine_name=self.name,
            elapsed=time.perf_counter() - started,
            comment=tr("llm.fallback_comment"),
            raw="\n---\n".join(raw_answers),
        )

    def ping(self) -> tuple[bool, str]:
        try:
            if self.profile.provider.lower() == "anthropic":
                self.client.chat(
                    [
                        {"role": "system", "content": "Reply with OK."},
                        {"role": "user", "content": "OK"},
                    ]
                )
                return True, tr("llm.ready_no_models")
            models = self.client.list_models()
        except Exception as exc:
            return False, str(exc)
        if models:
            return True, tr("llm.ready", models=", ".join(models[:5]))
        return True, tr("llm.ready_no_models")


class LLMCoach:
    """Turns a position and engine analysis into a concise explanation."""

    def __init__(self, profile: LLMProfile) -> None:
        self.profile = profile
        self.client = LLMClient(profile)

    def _messages(
        self,
        board: chess.Board,
        *,
        analysis: EngineResult | None = None,
        question: str = "",
        last_move_san: str = "",
        context: str = "",
    ) -> list[dict[str, str]]:
        history = " ".join(_history_san(board)) or "-"
        side = tr("side.white") if board.turn == chess.WHITE else tr("side.black")
        engine_block = ""
        if analysis is not None:
            pv = " ".join(analysis.pv_san(board)) or "-"
            engine_block = (
                f"\nEval: {analysis.score_text()}\n"
                f"PV: {pv}\n"
                f"Depth: {analysis.depth or '-'}"
            )
        user_question = question.strip() or tr("prompt.coach_question")
        context_block = f"\nGame context:\n{context}" if context else ""
        prompt = (
            f"FEN: {board.fen()}\nSide to move: {side}\n"
            f"History (SAN): {history}\nLast move: {last_move_san or '-'}\n"
            f"{engine_block}{context_block}\n\nBoard:\n{board}\n\n"
            f"Question: {user_question}"
        )
        return [
            {"role": "system", "content": tr("prompt.coach_system")},
            {"role": "user", "content": prompt},
        ]

    def explain(
        self,
        board: chess.Board,
        *,
        analysis: EngineResult | None = None,
        question: str = "",
        last_move_san: str = "",
        context: str = "",
    ) -> str:
        return self.client.chat(
            self._messages(
                board,
                analysis=analysis,
                question=question,
                last_move_san=last_move_san,
                context=context,
            )
        )

    def explain_stream(
        self,
        board: chess.Board,
        on_delta: Callable[[str], None],
        *,
        analysis: EngineResult | None = None,
        question: str = "",
        last_move_san: str = "",
        context: str = "",
    ) -> str:
        return self.client.chat_stream(
            self._messages(
                board,
                analysis=analysis,
                question=question,
                last_move_san=last_move_san,
                context=context,
            ),
            on_delta,
        )


# Backwards-compatible name used by a few tests and older integrations.
OpenAICompatClient = LLMClient
