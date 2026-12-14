"""Move quality annotations derived from live engine analysis.

The engine always reports scores from White's point of view.  To judge a move
we compare the evaluation of the position *before* the move with the position
*after* it, convert the swing to the mover's point of view, and map it to the
usual PGN suffixes (``!``, ``!!``, ``?!``, ``?``, ``??``).

The module is pure Python (no Qt) so the thresholds and PGN helpers can be
unit-tested headlessly.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

import chess
import chess.pgn

from ..engines.base import EngineResult

# Centipawn thresholds.  These are deliberately a little wider than the
# lichess/chess.com defaults so a single shallow analysis cannot turn every
# small fluctuation into an annotation.
INACCURACY_CP = 50
MISTAKE_CP = 150
BLUNDER_CP = 300
BRILLIANT_GAIN_CP = 150

# Mate scores are converted to a large centipawn value so the same loss logic
# works for "had mate, threw it away" as for normal evaluations.
MATE_CP = 10000


@dataclass(frozen=True)
class MoveAnnotation:
    category: str
    symbol: str
    label_key: str
    delta_cp: int | None = None
    loss_cp: int | None = None

    @property
    def is_notable(self) -> bool:
        """Whether this annotation should appear in the move list/PGN."""
        return bool(self.symbol)


@dataclass
class TrackedMove:
    """One played move plus the evaluations and replay metadata around it."""

    before_fen: str
    after_fen: str
    move: chess.Move
    mover: bool
    annotation: MoveAnnotation | None = None
    san: str = ""
    captured: chess.Piece | None = None
    capture_square: int | None = None
    outcome_symbol: str = ""


def _make(
    category: str,
    symbol: str,
    *,
    delta_cp: int | None = None,
    loss_cp: int | None = None,
) -> MoveAnnotation:
    return MoveAnnotation(
        category=category,
        symbol=symbol,
        label_key=f"annotation.{category}",
        delta_cp=delta_cp,
        loss_cp=loss_cp,
    )


def normal(*, delta_cp: int | None = None) -> MoveAnnotation:
    return _make("normal", "", delta_cp=delta_cp, loss_cp=0)


def good(*, delta_cp: int | None = None) -> MoveAnnotation:
    return _make("good", "!", delta_cp=delta_cp, loss_cp=0)


def brilliant(*, delta_cp: int | None = None) -> MoveAnnotation:
    return _make("brilliant", "!!", delta_cp=delta_cp, loss_cp=0)


def inaccuracy(*, delta_cp: int | None = None, loss_cp: int | None = None) -> MoveAnnotation:
    return _make("inaccuracy", "?!", delta_cp=delta_cp, loss_cp=loss_cp)


def mistake(*, delta_cp: int | None = None, loss_cp: int | None = None) -> MoveAnnotation:
    return _make("mistake", "?", delta_cp=delta_cp, loss_cp=loss_cp)


def blunder(*, delta_cp: int | None = None, loss_cp: int | None = None) -> MoveAnnotation:
    return _make("blunder", "??", delta_cp=delta_cp, loss_cp=loss_cp)


def white_cp(result: EngineResult | None) -> int | None:
    """Return an integer White-POV score, converting mate scores as well."""
    if result is None:
        return None
    if result.mate is not None:
        magnitude = MATE_CP - min(abs(int(result.mate)), 100) * 10
        return magnitude if result.mate > 0 else -magnitude
    if result.cp is not None:
        return int(result.cp)
    return None


def classify_move(
    before: EngineResult | None,
    after: EngineResult | None,
    mover: chess.Color,
    played: chess.Move | None = None,
    best: chess.Move | None = None,
) -> MoveAnnotation | None:
    """Classify *played* using the evaluations before and after the move.

    ``before.move`` / ``best`` is the engine's preferred move in the previous
    position.  A missing evaluation returns ``None`` (not enough information).
    """
    before_cp = white_cp(before)
    after_cp = white_cp(after)
    if before_cp is None or after_cp is None:
        return None

    sign = 1 if mover == chess.WHITE else -1
    before_pov = before_cp * sign
    after_pov = after_cp * sign
    delta = after_pov - before_pov
    loss = max(0, -delta)
    is_best = played is not None and best is not None and played == best

    mate_after = after.mate if after is not None else None
    mover_delivers_mate = mate_after is not None and mate_after * sign > 0
    if mover_delivers_mate:
        if is_best or delta >= BRILLIANT_GAIN_CP:
            return brilliant(delta_cp=delta)
        return good(delta_cp=delta)

    # Playing the engine's preferred move is never a mistake, even if the
    # deeper post-move search discovers that the position is worse than the
    # previous evaluation suggested.
    if is_best:
        if delta >= BRILLIANT_GAIN_CP and after_pov >= -50:
            return brilliant(delta_cp=delta)
        return good(delta_cp=delta)

    if loss >= BLUNDER_CP:
        return blunder(delta_cp=delta, loss_cp=loss)
    if loss >= MISTAKE_CP:
        return mistake(delta_cp=delta, loss_cp=loss)
    if loss >= INACCURACY_CP:
        return inaccuracy(delta_cp=delta, loss_cp=loss)
    if delta >= BRILLIANT_GAIN_CP:
        return good(delta_cp=delta)
    return normal(delta_cp=delta)


# PGN NAGs (Numeric Annotation Glyphs).  python-chess exports these as ``$1``
# etc.; :func:`pgn_to_text` turns them back into the familiar suffixes.
NAG_BY_SYMBOL: dict[str, int] = {
    "!": chess.pgn.NAG_GOOD_MOVE,
    "?": chess.pgn.NAG_MISTAKE,
    "!!": chess.pgn.NAG_BRILLIANT_MOVE,
    "??": chess.pgn.NAG_BLUNDER,
    "?!": chess.pgn.NAG_DUBIOUS_MOVE,
}
SYMBOL_BY_NAG: dict[int, str] = {nag: symbol for symbol, nag in NAG_BY_SYMBOL.items()}

_NAG_IN_PGN_RE = re.compile(r" \$(1|2|3|4|5|6)\b")


def apply_pgn_annotations(
    game: chess.pgn.Game,
    annotations: Sequence[MoveAnnotation | None],
) -> None:
    """Attach NAGs to the game's mainline in move order."""
    for node, annotation in zip(game.mainline(), annotations, strict=False):
        if annotation is None or not annotation.symbol:
            continue
        nag = NAG_BY_SYMBOL.get(annotation.symbol)
        if nag is not None:
            node.nags.add(nag)


def pgn_to_text(game: chess.pgn.Game) -> str:
    """Render PGN with symbolic suffixes instead of ``$1``-style NAGs."""
    text = str(game)
    return _NAG_IN_PGN_RE.sub(
        lambda match: SYMBOL_BY_NAG.get(int(match.group(1)), match.group(0)),
        text,
    )
