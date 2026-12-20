"""Dependency-free engines shipped with the app.

They are useful as fallbacks, for testing the GUI, and as examples of how
simple the :class:`ChessEngine` interface is.
"""

from __future__ import annotations

import random
import time

import chess

from ..i18n import tr
from .base import ChessEngine, EngineResult

PIECE_VALUES = {
    chess.PAWN: 100,
    chess.KNIGHT: 320,
    chess.BISHOP: 330,
    chess.ROOK: 500,
    chess.QUEEN: 900,
    chess.KING: 0,
}

# Tiny piece-square table set (values from White's point of view).
PAWN_TABLE = [
    0, 0, 0, 0, 0, 0, 0, 0,
    50, 50, 50, 50, 50, 50, 50, 50,
    10, 10, 20, 30, 30, 20, 10, 10,
    5, 5, 10, 25, 25, 10, 5, 5,
    0, 0, 0, 20, 20, 0, 0, 0,
    5, -5, -10, 0, 0, -10, -5, 5,
    5, 10, 10, -20, -20, 10, 10, 5,
    0, 0, 0, 0, 0, 0, 0, 0,
]
KNIGHT_TABLE = [
    -50, -40, -30, -30, -30, -30, -40, -50,
    -40, -20, 0, 0, 0, 0, -20, -40,
    -30, 0, 10, 15, 15, 10, 0, -30,
    -30, 5, 15, 20, 20, 15, 5, -30,
    -30, 0, 15, 20, 20, 15, 0, -30,
    -30, 5, 10, 15, 15, 10, 5, -30,
    -40, -20, 0, 5, 5, 0, -20, -40,
    -50, -40, -30, -30, -30, -30, -40, -50,
]
BISHOP_TABLE = [
    -20, -10, -10, -10, -10, -10, -10, -20,
    -10, 0, 0, 0, 0, 0, 0, -10,
    -10, 0, 5, 10, 10, 5, 0, -10,
    -10, 5, 5, 10, 10, 5, 5, -10,
    -10, 0, 10, 10, 10, 10, 0, -10,
    -10, 10, 10, 10, 10, 10, 10, -10,
    -10, 5, 0, 0, 0, 0, 5, -10,
    -20, -10, -10, -10, -10, -10, -10, -20,
]
KING_TABLE = [
    -30, -40, -40, -50, -50, -40, -40, -30,
    -30, -40, -40, -50, -50, -40, -40, -30,
    -30, -40, -40, -50, -50, -40, -40, -30,
    -30, -40, -40, -50, -50, -40, -40, -30,
    -20, -30, -30, -40, -40, -30, -30, -20,
    -10, -20, -20, -20, -20, -20, -20, -10,
    20, 20, 0, 0, 0, 0, 20, 20,
    20, 30, 10, 0, 0, 10, 30, 20,
]
TABLES = {
    chess.PAWN: PAWN_TABLE,
    chess.KNIGHT: KNIGHT_TABLE,
    chess.BISHOP: BISHOP_TABLE,
    chess.KING: KING_TABLE,
}


def evaluate(board: chess.Board) -> int:
    """Static evaluation in centipawns, from White's point of view."""
    outcome = board.outcome()
    if outcome is not None:
        if outcome.winner == chess.WHITE:
            return 100_000
        if outcome.winner == chess.BLACK:
            return -100_000
        return 0

    score = 0
    for square, piece in board.piece_map().items():
        value = PIECE_VALUES[piece.piece_type]
        table = TABLES.get(piece.piece_type)
        if table is not None:
            index = square if piece.color == chess.WHITE else chess.square_mirror(square)
            value += table[index]
        elif piece.piece_type == chess.ROOK:
            value += 10 if chess.square_file(square) in (3, 4) else 0
        elif piece.piece_type == chess.QUEEN:
            value += 5
        score += value if piece.color == chess.WHITE else -value

    # A tiny mobility term keeps the engine from shuffling forever.
    if board.turn == chess.WHITE:
        score += board.legal_moves.count()
    else:
        score -= board.legal_moves.count()
    return score


class RandomEngine(ChessEngine):
    id = "random"

    def __init__(self, seed: int | None = None) -> None:
        self.name = tr("engine.random")
        self._rng = random.Random(seed)

    def best_move(
        self,
        board: chess.Board,
        *,
        time_limit: float = 1.0,
        depth: int | None = None,
    ) -> EngineResult:
        started = time.perf_counter()
        moves = list(board.legal_moves)
        if not moves:
            return EngineResult(engine_name=self.name, comment=tr("error.no_legal_moves"))
        move = self._rng.choice(moves)
        return EngineResult(
            move=move,
            engine_name=self.name,
            elapsed=time.perf_counter() - started,
            comment=tr("engine.random_comment"),
        )


class GreedyEngine(ChessEngine):
    id = "greedy"

    def __init__(self, seed: int | None = None) -> None:
        self.name = tr("engine.greedy")
        self._rng = random.Random(seed)

    def best_move(
        self,
        board: chess.Board,
        *,
        time_limit: float = 1.0,
        depth: int | None = None,
    ) -> EngineResult:
        started = time.perf_counter()
        best_score = -10**9
        best_moves: list[chess.Move] = []
        sign = 1 if board.turn == chess.WHITE else -1
        for move in board.legal_moves:
            board.push(move)
            score = evaluate(board) * sign
            board.pop()
            if score > best_score:
                best_score = score
                best_moves = [move]
            elif score == best_score:
                best_moves.append(move)
        if not best_moves:
            return EngineResult(engine_name=self.name, comment=tr("error.no_legal_moves"))
        move = self._rng.choice(best_moves)
        return EngineResult(
            move=move,
            engine_name=self.name,
            cp=evaluate(board),
            elapsed=time.perf_counter() - started,
            comment=tr("engine.greedy_comment"),
        )


class MinimaxEngine(ChessEngine):
    id = "minimax"

    def __init__(self, depth: int = 2, seed: int | None = None) -> None:
        self.name = tr("engine.minimax")
        self.depth = max(1, min(4, depth))
        self._rng = random.Random(seed)

    def _ordered_moves(self, board: chess.Board) -> list[chess.Move]:
        moves = list(board.legal_moves)
        moves.sort(
            key=lambda m: (
                board.is_capture(m),
                m.promotion is not None,
            ),
            reverse=True,
        )
        return moves

    def _search(
        self,
        board: chess.Board,
        depth: int,
        alpha: int,
        beta: int,
    ) -> int:
        if depth == 0 or board.is_game_over():
            return evaluate(board)
        if board.turn == chess.WHITE:
            value = -10**9
            for move in self._ordered_moves(board):
                board.push(move)
                value = max(value, self._search(board, depth - 1, alpha, beta))
                board.pop()
                alpha = max(alpha, value)
                if alpha >= beta:
                    break
            return value
        value = 10**9
        for move in self._ordered_moves(board):
            board.push(move)
            value = min(value, self._search(board, depth - 1, alpha, beta))
            board.pop()
            beta = min(beta, value)
            if alpha >= beta:
                break
        return value

    def best_move(
        self,
        board: chess.Board,
        *,
        time_limit: float = 1.0,
        depth: int | None = None,
    ) -> EngineResult:
        started = time.perf_counter()
        search_depth = self.depth if depth is None else max(1, min(4, depth))
        sign = 1 if board.turn == chess.WHITE else -1
        best_value = -10**9
        best_moves: list[chess.Move] = []
        for move in self._ordered_moves(board):
            board.push(move)
            value = self._search(board, search_depth - 1, -10**9, 10**9) * sign
            board.pop()
            if value > best_value:
                best_value = value
                best_moves = [move]
            elif value == best_value:
                best_moves.append(move)
        if not best_moves:
            return EngineResult(engine_name=self.name, comment=tr("error.no_legal_moves"))
        move = self._rng.choice(best_moves)
        return EngineResult(
            move=move,
            engine_name=self.name,
            cp=evaluate(board),
            depth=search_depth,
            elapsed=time.perf_counter() - started,
            comment=tr("engine.minimax_comment", depth=search_depth),
        )
