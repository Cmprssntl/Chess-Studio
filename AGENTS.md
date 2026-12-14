# AGENTS.md

Guidance for coding agents working in this repository.

## Project

**Chess Studio** — a PySide6 desktop chess GUI that plays against and analyses
with multiple UCI engines (Stockfish, lc0, …), multiple LLM providers
(OpenAI-compatible, Ollama native, Anthropic), and built-in engines.

- Language: Python 3.10+ (developed on 3.12)
- UI: PySide6 + `chess-widgets` (Lichess-style board)
- Rules/state: `python-chess` (`chess.Board` is the single source of truth)
- No web server, database, or network service of its own.

## Commands

```bash
# Run (creates .venv on first use)
./run.sh

# Run without the wrapper
.venv/bin/python -m chess_studio

# Tests (pure Python, no display needed)
.venv/bin/python -m unittest discover -s tests -v

# Headless smoke test
QT_QPA_PLATFORM=offscreen .venv/bin/python -m chess_studio

# Lint (optional; install with: .venv/bin/pip install ruff)
.venv/bin/ruff check chess_studio tests
```

Install runtime deps if needed:

```bash
.venv/bin/pip install "PySide6-Essentials>=6.8" "chess>=2.0"
.venv/bin/pip install --no-deps "chess-widgets>=0.5"
```

`chess-widgets` declares full `PySide6` but only needs Essentials; do not add
the heavyweight Addons/WebEngine packages unless a feature truly requires them.

## Architecture invariants

1. **One board object.** `GameController.board` is created once and shared with
   `BoardView` via `set_board()`. Mouse moves and engine moves both go through
   `BoardWidget.play_move()`. Never create a second authoritative board in the
   UI layer.
2. **Profiles, not singletons.** UCI and LLM configurations are lists of
   `UCIProfile` / `LLMProfile` in `AppSettings`. Engine ids are
   `uci:<profile-id>` and `llm:<profile-id>`; built-ins are `human`, `minimax`,
   `greedy`, `random`. Add new profiles in the settings dialog, never by
   hard-coding paths in widgets.
3. **UI talks to engines only through `ChessEngine`.** Do not import
   `UCIEngine`/`LLMEngine` in widgets except the settings dialog's test helpers.
   Add new engines in `engines/` and register them in `engines/registry.py`.
4. **Never block the Qt event loop.** Stockfish (`SimpleEngine.play/analyse`),
   LLM HTTP calls, and pings run in `QThread` workers (`game/workers.py`).
   Results are guarded by `GameController._generation` and
   `MainWindow._analysis_request_fen`; stale results are ignored after new
   game/undo/profile switches.
5. **Engine results are normalized.** `EngineResult.cp`/`mate` are always from
   White's point of view, even though UCI reports from the side to move.
6. **LLM output is untrusted.** Always parse through `parse_uci_move()` and keep
   the random-legal-move fallback. Never push a move without a
   `move in board.legal_moves` check.
7. **Annotations stay pure and White-POV-normalised.** `game/annotate.py` only
   consumes `EngineResult.cp`/`mate` (White POV), converts the swing to the
   mover's side, and maps it to PGN NAGs. Keep thresholds there, not in the UI.
   `AnalysisService.evaluation_ready` intentionally emits stale evaluations so
   moves can still be annotated after fast engine replies.
8. **One engine process per engine selection.** `UCIEngine` owns a
   `SimpleEngine` and is closed via `stop()` + background `close()` when a game
   is replaced or the app exits. Analysis uses a separate Stockfish process.
9. **All UI strings go through `i18n.tr()`.** Add keys to both
   `chess_studio/lang/zh.json` and `chess_studio/lang/en.json` (plain JSON, one
   file per language). Do not hard-code user-facing English/Chinese in widgets.
10. **No chat spam.** The AI coach is on-demand: one concise answer is written
   into the coach view. Do not add system messages, raw `MOVE:` output, or
   automatic coach chatter.

## Layout

```text
chess_studio/
  app.py                 QApplication entry, icon, excepthook
  config.py              UCIProfile, LLMProfile, AppSettings, find_stockfish()
  i18n.py                JSON loader + tr(); strings live in lang/*.json
  lang/                  zh.json, en.json (flat key -> text objects)
  engines/base.py        ChessEngine ABC, EngineResult, EngineError
  engines/uci.py         generic UCI adapter
  engines/llm.py         LLMClient (openai/ollama/anthropic), prompts, parser, coach
  engines/builtin.py     Random / Greedy / Minimax + static evaluation
  engines/registry.py    engine_options(), create_engine()
  game/controller.py     game state machine and engine scheduling
  game/analysis.py       Stockfish analysis service (live analysis/hints)
  game/annotate.py       move quality thresholds, TrackedMove, PGN NAG helpers
  game/workers.py        EngineWorker, AnalysisWorker, CoachWorker, CallableWorker
  ui/main_window.py      board + FEN strip + collapsible panel + replay controller
  ui/board_view.py       BoardWidget subclass: input lock, hint/replay arrows,
                         piece annotation + outcome badges (mated king, both kings on draw)
  ui/collapsible.py      CollapsibleSection
  ui/settings_dialog.py  multi-profile UCI/LLM settings + tests
  ui/widgets.py          EvalBar
  ui/theme.py            dark QSS
tests/                   unittest suites
scripts/                 Stockfish downloader (Python + sh wrapper)
```

## UI structure

Right side is **not** a tab widget. It is a `QScrollArea` with collapsible
sections:

- `对局 / Game` — side engine combos, time, start, flip/undo/hint/pause.
- `引擎实时分析 / Live engine analysis` — analysis-profile combo, live toggle,
  eval, depth/nodes, PV, status, analyze-now.
- `AI 教练 / AI coach` — coach-profile combo, explain-position, explain-last,
  one answer view.
- `棋谱 / Moves` — standard two-column table (`1.` | White | Black), replay
  controls, copy/save PGN, resign. Clicking either half-move cell replays that
  ply. Move-quality annotations are drawn on the board at the bottom-right of
  the moved piece, not in the table; checkmate shows via SAN's `#` and draws
  append `=`. On the board, checkmate marks the mated king and a draw marks both
  kings (top-right corner).

Replay never mutates the authoritative board. `MainWindow._board_at_ply()` builds
a temporary display board, swaps it into `BoardView` with input disabled, and
restores `controller.board` on exit. Always exit replay before starting a new
game, undoing, opening settings, or resuming engines.

The FEN strip is always visible above the scroll area and has a copy button.

## Conventions

- Code, identifiers, comments: English. User-facing strings: `tr()` keys.
- Use dataclasses for config/results; type hints on public functions.
- Keep the engine layer free of Qt imports (only `game/` and `ui/` may import
  PySide6). `engines/` is pure Python + `chess` and unit-testable headless.
- Settings are additive: add fields to the dataclasses with defaults; unknown
  JSON keys are ignored on load. Migrate old single-profile configs in
  `AppSettings.load()`.
- Do not store secrets in the repo. API keys live in
  `~/.config/chess-studio/settings.json` (plain text, documented in README).
- UI text is localized; keep new user-visible errors actionable (say what is
  missing and how to fix it).

## Tests to add/update

- New engine: legal-move test and registry option assertion.
- New LLM answer format/provider: add cases to `tests/test_llm_parser.py` /
  `tests/test_llm_engine.py`.
- Annotation/NAG changes: extend `tests/test_annotation.py` (loss thresholds,
  Black/White perspective, mate scores, symbolic PGN output).
- Replay/badge changes: exercise click-to-replay on both table columns,
  prev/next/first/last, capture metadata, the `#`/`=` markers, the
  piece-corner annotation badge, and its toggle in an offscreen smoke test.
- New UI strings: add the key to both `lang/zh.json` and `lang/en.json`;
  `tests/test_i18n.py` enforces key parity and `tr()` literal coverage.
- Config field/profile migration: extend `tests/test_config.py`.
- UI changes: run the offscreen smoke test and an engine-vs-engine session
  (below). Check that live analysis starts on a new game.

Ad-hoc engine-vs-engine smoke test:

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python - <<'PY'
from PySide6.QtWidgets import QApplication
from chess_studio.config import AppSettings
from chess_studio.ui.main_window import MainWindow
app = QApplication([])
w = MainWindow(AppSettings.load())
w.white_combo.setCurrentIndex(w.white_combo.findData("minimax"))
w.black_combo.setCurrentIndex(w.black_combo.findData("random"))
w.time_spin.setValue(0.05)
w.start_new_game()
from PySide6.QtCore import QTimer
QTimer.singleShot(2000, app.quit)
app.exec()
print("plies:", len(w.board.move_stack))
w.close()
PY
```

## Known caveats

- Undo in human-vs-engine games rewinds to the human's turn (one or two plies).
- Promotion is auto-queen; extend `BoardView._find_move()` for a chooser.
- `AnalysisService` uses a second Stockfish process so analysis does not block
  the playing engine. In very fast engine-vs-engine games some evals may be
  discarded as stale; the last settled position is still analyzed.
- Changing language rebuilds the main window automatically (settings are saved
  first).
- On close, background workers get a short graceful wait, then forced
  shutdown for an in-flight search; long LLM requests may be cut off.
- `chess` 2.x is required; older 1.x may work but is not tested.
