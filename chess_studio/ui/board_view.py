"""BoardWidget subclass with input locking and a hint arrow."""

from __future__ import annotations

import math
from collections.abc import Sequence

import chess
from chess_widgets import BoardWidget
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPaintEvent, QPen, QPolygonF


class BoardView(BoardWidget):
    def __init__(self, parent=None, board: chess.Board | None = None) -> None:
        super().__init__(parent, board)
        self.input_enabled = True
        self.show_legal_moves = True
        self._hint_move: chess.Move | None = None
        self._replay_move: chess.Move | None = None
        self._capture_square: int | None = None
        self._piece_annotation: str | None = None
        self._piece_annotation_color: QColor | None = None
        self._piece_annotation_square: int | None = None
        self._outcome_badges: list[tuple[str, int | None]] = []
        self.setMinimumSize(360, 360)
        self.setMouseTracking(True)

    # ------------------------------------------------------------------ API
    def set_input_enabled(self, enabled: bool) -> None:
        self.input_enabled = bool(enabled)
        if not self.input_enabled:
            self._clear_selection()
        self.setCursor(
            Qt.CursorShape.ArrowCursor if enabled else Qt.CursorShape.ForbiddenCursor
        )
        self.update()

    @property
    def flipped(self) -> bool:
        return self._flipped

    def set_hint(self, move: chess.Move | None) -> None:
        self._hint_move = move
        self.update()

    def clear_hint(self) -> None:
        self._hint_move = None
        self.update()

    def set_replay_overlay(
        self,
        move: chess.Move | None,
        capture_square: int | None = None,
    ) -> None:
        """Draw the move being inspected in the game replay."""
        self._replay_move = move
        self._capture_square = capture_square
        self.update()

    def clear_replay_overlay(self) -> None:
        self._replay_move = None
        self._capture_square = None
        self.update()

    def set_piece_annotation(
        self,
        symbol: str | None,
        color: str | QColor | None = None,
        square: int | None = None,
    ) -> None:
        """Draw a move annotation at the bottom-right of the moved piece."""
        self._piece_annotation = symbol
        self._piece_annotation_color = QColor(color) if color else None
        self._piece_annotation_square = square
        self.update()

    def set_outcome_badge(
        self,
        symbol: str | None,
        squares: int | Sequence[int] | None = None,
    ) -> None:
        """Show ``#`` for checkmate or ``=`` for a draw.

        *squares* places a badge at the top-right of each square (the mated
        king for ``#``, both kings for ``=``); ``None`` draws a single badge at
        the board's top-right.  Passing ``symbol=None`` clears all badges.
        """
        if symbol is None:
            self._outcome_badges = []
        elif squares is None:
            self._outcome_badges = [(symbol, None)]
        elif isinstance(squares, int):
            self._outcome_badges = [(symbol, squares)]
        else:
            self._outcome_badges = [(symbol, square) for square in squares]
        self.update()

    # -------------------------------------------------------------- override
    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if not self.input_enabled:
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if not self.input_enabled:
            return
        super().mouseReleaseEvent(event)

    def _find_move(self, from_sq: int, to_sq: int) -> chess.Move | None:
        candidates = [
            move
            for move in self._board.legal_moves
            if move.from_square == from_sq and move.to_square == to_sq
        ]
        if not candidates:
            return None
        # Auto-promote to a queen (the most common choice) instead of letting
        # python-chess's arbitrary first move win.
        for move in candidates:
            if move.promotion == chess.QUEEN:
                return move
        return candidates[0]

    # ------------------------------------------------------------------ paint
    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        if (
            self._hint_move is None
            and self._replay_move is None
            and self._capture_square is None
            and self._piece_annotation is None
            and not self._outcome_badges
        ):
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self._get_board_rect()
        square_size = rect.width() / 8

        if self._hint_move is not None:
            start = self._square_center(self._hint_move.from_square)
            end = self._square_center(self._hint_move.to_square)
            self._draw_arrow(
                painter, start, end, square_size, QColor(38, 196, 168, 205)
            )

        if self._replay_move is not None:
            start = self._square_center(self._replay_move.from_square)
            end = self._square_center(self._replay_move.to_square)
            self._draw_arrow(
                painter, start, end, square_size, QColor(245, 158, 11, 215)
            )

        if self._capture_square is not None:
            square_rect = self._square_rect(self._capture_square, square_size)
            painter.setPen(QPen(QColor(220, 76, 76, 220), max(1.5, square_size * 0.035)))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(square_rect.adjusted(1, 1, -1, -1), 4, 4)
            self._draw_badge(
                painter,
                self._top_right_point(self._capture_square, square_size),
                "×",
                QColor(220, 76, 76, 235),
                square_size * 0.17,
            )

        if (
            self._piece_annotation is not None
            and self._piece_annotation_square is not None
        ):
            self._draw_badge(
                painter,
                self._bottom_right_point(
                    self._piece_annotation_square, square_size
                ),
                self._piece_annotation,
                self._piece_annotation_color or QColor(139, 147, 165),
                square_size * 0.20,
            )

        for symbol, square in self._outcome_badges:
            if square is not None:
                center = self._top_right_point(square, square_size)
            else:
                center = QPointF(
                    rect.right() - square_size * 0.28,
                    rect.top() + square_size * 0.28,
                )
            color = (
                QColor(220, 76, 76, 240)
                if symbol == "#"
                else QColor(76, 127, 220, 240)
            )
            self._draw_badge(painter, center, symbol, color, square_size * 0.22)

        painter.end()

    def _square_center(self, square: int) -> QPointF:
        rect = self._get_board_rect()
        square_size = rect.width() / 8
        row, col = self._renderer.get_visual_coordinates(square, self._flipped)
        return QPointF(
            rect.x() + col * square_size + square_size / 2,
            rect.y() + row * square_size + square_size / 2,
        )

    def _square_rect(self, square: int, square_size: float) -> QRectF:
        rect = self._get_board_rect()
        row, col = self._renderer.get_visual_coordinates(square, self._flipped)
        return QRectF(
            rect.x() + col * square_size,
            rect.y() + row * square_size,
            square_size,
            square_size,
        )

    def _top_right_point(self, square: int, square_size: float) -> QPointF:
        square_rect = self._square_rect(square, square_size)
        return QPointF(
            square_rect.right() - square_size * 0.18,
            square_rect.top() + square_size * 0.18,
        )

    def _bottom_right_point(self, square: int, square_size: float) -> QPointF:
        square_rect = self._square_rect(square, square_size)
        return QPointF(
            square_rect.right() - square_size * 0.18,
            square_rect.bottom() - square_size * 0.18,
        )

    @staticmethod
    def _draw_badge(
        painter: QPainter,
        center: QPointF,
        text: str,
        color: QColor,
        radius: float,
    ) -> None:
        painter.setPen(QPen(QColor(22, 24, 29, 210), 1))
        painter.setBrush(color)
        painter.drawEllipse(center, radius, radius)
        font = QFont(painter.font())
        font.setBold(True)
        font.setPixelSize(max(8, int(radius * 1.15)))
        painter.setFont(font)
        painter.setPen(QColor("#ffffff"))
        painter.drawText(
            QRectF(
                center.x() - radius,
                center.y() - radius,
                radius * 2,
                radius * 2,
            ),
            Qt.AlignmentFlag.AlignCenter,
            text,
        )
        painter.setBrush(Qt.BrushStyle.NoBrush)

    @staticmethod
    def _draw_arrow(
        painter: QPainter,
        start: QPointF,
        end: QPointF,
        square_size: float,
        color: QColor,
    ) -> None:
        dx = end.x() - start.x()
        dy = end.y() - start.y()
        length = math.hypot(dx, dy)
        if length < 1:
            return
        ux, uy = dx / length, dy / length
        px, py = -uy, ux

        head_len = square_size * 0.42
        head_width = square_size * 0.30
        shaft_width = square_size * 0.13
        tip = end
        base = QPointF(end.x() - ux * head_len, end.y() - uy * head_len)
        shaft_end = QPointF(end.x() - ux * head_len * 0.8, end.y() - uy * head_len * 0.8)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)

        head = QPolygonF(
            [
                tip,
                QPointF(base.x() + px * head_width, base.y() + py * head_width),
                QPointF(base.x() - px * head_width, base.y() - py * head_width),
            ]
        )
        painter.drawPolygon(head)

        pen = QPen(color, shaft_width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawLine(start, shaft_end)

        # Small origin dot makes the arrow readable on busy positions.
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        radius = square_size * 0.10
        painter.drawEllipse(start, radius, radius)
