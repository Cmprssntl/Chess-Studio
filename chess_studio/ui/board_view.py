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
        # Promotion picker is painted directly on the board; it cannot be
        # cancelled -- a piece must be chosen so the game can continue.
        self._pending_promotion: tuple[int, int, chess.Color] | None = None
        self._promotion_hover: int | None = None
        self._hint_move: chess.Move | None = None
        self._replay_move: chess.Move | None = None
        self._capture_square: int | None = None
        self._piece_annotation: str | None = None
        self._piece_annotation_color: QColor | None = None
        self._piece_annotation_square: int | None = None
        self._outcome_badges: list[tuple[str, int | None]] = []
        self.setMinimumSize(360, 360)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    # ------------------------------------------------------------------ API
    def set_board(self, board: chess.Board) -> None:
        self._pending_promotion = None
        self._promotion_hover = None
        super().set_board(board)

    def set_input_enabled(self, enabled: bool) -> None:
        self.input_enabled = bool(enabled)
        if not self.input_enabled:
            self._pending_promotion = None
            self._promotion_hover = None
            self._clear_selection()
        self.setCursor(
            Qt.CursorShape.ArrowCursor if enabled else Qt.CursorShape.ForbiddenCursor
        )
        self.update()

    @property
    def promotion_pending(self) -> bool:
        return self._pending_promotion is not None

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
        if self._pending_promotion is not None:
            if event.button() == Qt.MouseButton.LeftButton:
                position = event.position()
                for piece_type, cell in self._promotion_rects():
                    if cell.contains(position):
                        self._commit_promotion(piece_type)
                        return
            # Clicking anywhere else must not cancel the promotion.
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # type: ignore[override]
        if self._pending_promotion is not None:
            position = event.position()
            hover = None
            for index, (_piece_type, cell) in enumerate(self._promotion_rects()):
                if cell.contains(position):
                    hover = index
                    break
            if hover != self._promotion_hover:
                self._promotion_hover = hover
                self.update()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if not self.input_enabled or self._pending_promotion is not None:
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event) -> None:  # type: ignore[override]
        if self._pending_promotion is not None:
            shortcuts = {
                Qt.Key.Key_Q: chess.QUEEN,
                Qt.Key.Key_R: chess.ROOK,
                Qt.Key.Key_B: chess.BISHOP,
                Qt.Key.Key_N: chess.KNIGHT,
            }
            piece_type = shortcuts.get(event.key())
            if piece_type is not None:
                self._commit_promotion(piece_type)
                return
            # Escape and other keys are deliberately ignored while choosing.
            return
        super().keyPressEvent(event)

    def _find_move(self, from_sq: int, to_sq: int) -> chess.Move | None:
        candidates = [
            move
            for move in self._board.legal_moves
            if move.from_square == from_sq and move.to_square == to_sq
        ]
        if not candidates:
            return None
        # The actual piece is chosen in the on-board picker after the move is
        # attempted; this method is also used while painting hover highlights.
        for move in candidates:
            if move.promotion == chess.QUEEN:
                return move
        return candidates[0]

    def _make_interactive_move(self, move: chess.Move) -> None:
        if move.promotion:
            self._pending_promotion = (
                move.from_square,
                move.to_square,
                self._board.turn,
            )
            self._promotion_hover = None
            self._clear_selection()
            self.update()
            return
        self.play_move(move, animate=False, interactive=True)

    def _promotion_rects(self) -> list[tuple[int, QRectF]]:
        if self._pending_promotion is None:
            return []
        _from_sq, to_sq, _color = self._pending_promotion
        rect = self._get_board_rect()
        square_size = rect.width() / 8
        row, col = self._renderer.get_visual_coordinates(to_sq, self._flipped)
        # Promotion always lands on a back rank (visual row 0 or 7).  Stack
        # the choices inward from that edge so they stay on the board.
        direction = 1 if row <= 3 else -1
        cells: list[tuple[int, QRectF]] = []
        for index, piece_type in enumerate(
            (chess.QUEEN, chess.ROOK, chess.BISHOP, chess.KNIGHT)
        ):
            cell_row = max(0, min(7, row + direction * index))
            cells.append(
                (
                    piece_type,
                    QRectF(
                        rect.x() + col * square_size,
                        rect.y() + cell_row * square_size,
                        square_size,
                        square_size,
                    ),
                )
            )
        return cells

    def _commit_promotion(self, piece_type: int) -> None:
        if self._pending_promotion is None:
            return
        from_sq, to_sq, _color = self._pending_promotion
        self._pending_promotion = None
        self._promotion_hover = None
        move = chess.Move(from_sq, to_sq, promotion=piece_type)
        if move in self._board.legal_moves:
            self.play_move(move, animate=False, interactive=True)
        else:
            self.update()

    # ------------------------------------------------------------------ paint
    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        if (
            self._hint_move is None
            and self._replay_move is None
            and self._capture_square is None
            and self._piece_annotation is None
            and not self._outcome_badges
            and self._pending_promotion is None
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

        if self._pending_promotion is not None:
            self._draw_promotion_overlay(painter, square_size)

        painter.end()

    def _draw_promotion_overlay(self, painter: QPainter, square_size: float) -> None:
        cells = self._promotion_rects()
        if not cells or self._pending_promotion is None:
            return
        _from_sq, _to_sq, color = self._pending_promotion
        backdrop = QRectF(cells[0][1])
        for _piece_type, cell in cells[1:]:
            backdrop = backdrop.united(cell)
        margin = max(2.0, square_size * 0.05)
        backdrop = backdrop.adjusted(-margin, -margin, margin, margin)
        radius = max(4.0, square_size * 0.16)

        painter.setPen(
            QPen(QColor(47, 158, 127, 235), max(2.0, square_size * 0.045))
        )
        painter.setBrush(QColor(15, 17, 23, 242))
        painter.drawRoundedRect(backdrop, radius, radius)

        inset = max(2.0, square_size * 0.05)
        for index, (piece_type, cell) in enumerate(cells):
            if index == self._promotion_hover:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(47, 158, 127, 165))
                painter.drawRoundedRect(
                    cell.adjusted(inset, inset, -inset, -inset),
                    radius * 0.7,
                    radius * 0.7,
                )
            piece = chess.Piece(piece_type, color)
            code = ("w" if color == chess.WHITE else "b") + piece.symbol().upper()
            renderer = self._renderer.piece_renderers.get(code)
            if renderer is None:
                continue
            piece_margin = square_size * 0.08
            renderer.render(
                painter,
                cell.adjusted(
                    piece_margin,
                    piece_margin,
                    -piece_margin,
                    -piece_margin,
                ),
            )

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
