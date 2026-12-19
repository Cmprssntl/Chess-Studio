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
9. **All UI strings go through `i18n.tr()`.** Add keys to every
   `chess_studio/lang/<BCP 47 tag>.json` (`zh-Hans.json` is the source/default,
   `en.json`, `ja.json`, ...). Files are discovered automatically; keep key sets
   identical across all languages. Do not hard-code user-facing text in widgets.
10. **No chat spam.** The AI coach is on-demand: one concise answer is written
   into the coach view. Do not add system messages, raw `MOVE:` output, or
   automatic coach chatter.

## Layout

```text
chess_studio/
  app.py                 QApplication entry, icon, excepthook
  config.py              UCIProfile, LLMProfile, AppSettings, GameSetup defaults, find_stockfish()
  i18n.py                BCP 47 tag parser/resolver, JSON loader, tr()
  lang/                  zh-Hans.json, en.json, ... (flat key -> text objects)
  engines/base.py        ChessEngine ABC, EngineResult, EngineError
  engines/uci.py         generic UCI adapter
  engines/llm.py         LLMClient (openai/ollama/anthropic, streaming, reasoning), prompts, parser, coach
  engines/download.py    Stockfish downloader (used by script and startup dialog)
  engines/builtin.py     Random / Greedy / Minimax + static evaluation
  engines/registry.py    engine_options(), create_engine()
  game/controller.py     game state machine and engine scheduling
  game/analysis.py       Stockfish analysis service (live analysis/hints)
  game/annotate.py       move quality thresholds, TrackedMove, PGN NAG helpers
  game/clock.py          GameClock (pure Python, injectable time, restore) + format_clock
  game/setup.py          GameSetup, TIME_MODES (realtime/correspondence), TIME_CONTROLS,
                         time_category, default_reminder, normalize_time_mode
  game/autosave.py       SavedGame JSON (config dir), annotation serialization, board validation
  game/workers.py        EngineWorker (resigned signal), AnalysisWorker, CoachWorker (chunk), CallableWorker
  ui/main_window.py      board + FEN strip + panel + replay + clock + setup lock + startup UCI check
  ui/board_view.py       BoardWidget subclass: input lock, on-board promotion picker,
                         hint/replay arrows, piece annotation + outcome badges
  ui/collapsible.py      CollapsibleSection
  ui/game_setup.py       conditional GameSetupDialog (rule/FEN, sides, UCI/LLM params,
                         realtime type/clock/reminder)
  ui/settings_dialog.py  multi-profile UCI/LLM settings + tests
  ui/toast.py            ToastBanner (auto-dismissing banner above the board)
  ui/widgets.py          EvalBar, ClockFace (large top/bottom board clocks)
  ui/theme.py            dark QSS
tests/                   unittest suites
scripts/                 Stockfish downloader (Python + sh wrapper)
```

## Game flow and new-game rules

- `MainWindow.open_new_game_dialog()` opens `GameSetupDialog`; `GameSetup` is applied to
  `AppSettings` and passed to `GameController.new_game(...)`.
- The right sidebar no longer has editable white/black engine combos or per-move time
  spin; it shows a read-only `game_info_label` card (white/black, time control, engine
  params) built by `_update_game_info()`. Configuration changes happen only through
  `GameSetupDialog`; after a game starts `_set_setup_locked` marks it locked.
- A human resign button lives in the Game section (`resign_button`); it is enabled only
  when a human side exists, the game is not over and replay is not active.
- `GameSetup.time_mode` is `realtime` or `correspondence` (default correspondence;
  legacy `unlimited`/`custom`/unknown values migrate to correspondence or realtime
  when they carried a clock > 0). Only `realtime` enables the clock.
- Conditional setup dialog:
  - rule dropdown: standard chess or custom board; custom shows the FEN row;
  - sides: white/black engine combos;
  - engine params shown only when a side is UCI or LLM: skill level (UCI skill and LLM
    strength prompt), UCI-only depth and per-move search time, LLM-only reasoning level
    and allow-resign checkbox; defaults are loaded from the selected profiles;
  - when both sides are UCI/LLM engines, White and Black get separate parameter panels
    (`white_params` / `black_params` on `GameSetup`, `EngineParams`); otherwise the
    legacy shared override fields are used. The info card then lists White params and
    Black params on separate lines;
  - game mode realtime/correspondence; in realtime a type dropdown lists Lichess
    controls `1+0 .. 30+20` plus custom (default rapid `10+0`). Selecting a preset fills
    minutes/increment and the reminder default (bullet 5s, blitz 10s, rapid 30s,
    classical 60s); selecting custom leaves them untouched. 0 disables the reminder.
  - `time_category()` uses estimate `minutes + increment * 2/3` (<3 bullet, <8 blitz,
    <25 rapid, else classical). `TIME_MODES` has only two entries now.
  - Per-game overrides: shared `override_skill/time/depth/reasoning/allow_resign` plus
    per-side `white_params`/`black_params` (`EngineParams`) on `GameSetup`,
    `GameController` and `SavedGame`; `GameController.params_for(color)` resolves them
    per side and `engines/registry.create_engine()` applies them via profile copies so
    stored profiles are never mutated. `LLMEngine` receives `skill_level` and adds
    `prompt.skill_level` to its system prompt. Per-side dicts are also persisted in
    `AppSettings.white_engine_params` / `black_engine_params` for fallback new games.
- Clock: `GameClock` in `game/clock.py`; controller presses the clock on every move and
  starts/stops it on new game, pause/resume, undo, replay and game over. `MainWindow`'s
  200 ms `_on_clock_tick` updates the display, handles flag-fall loss and per-move reminder.
  The clock is rendered as two large `ClockFace` cards above/below the board; top/bottom
  swap with board orientation (white bottom when unflipped) and the active side is green.
  Reminder uses `_show_toast(..., 3000, kind="warning", sound=True)` (beep + banner above
  the board).
- Autosave: `SavedGame` in `game/autosave.py` is written to `<config>/autosave.json` (never
  in the repo) by `MainWindow._save_autosave()` on `closeEvent` (and before language
  reload). `_restore_autosave()` runs before the default `start_new_game()` on startup and
  uses `GameController.restore_game(saved)` to rebuild the single shared `chess.Board`
  (validated via `SavedGame.board()`), recreate engines, restore the clock without ticking
  during downtime, emit signals, and resume/pause/finish appropriately. Invalid saves are
  cleared and fall back to a fresh game. Annotations are serialized per move and reapplied
  after `_sync_move_tracking()`. Clock restore uses `GameClock.restore()`. Overrides
  (`override_skill/time/depth/reasoning/allow_resign`) are serialized and restored too.
- Promotion is chosen directly on the board: `BoardView._make_interactive_move()` stores
  `_pending_promotion` for promotion moves, paints a vertical Q/R/B/N overlay anchored on
  the destination square, and commits on click or Q/R/B/N key. It must not be cancellable
  (clicks outside are ignored; only `set_board`/input disable clears it). `_find_move()`
  must stay dialog-free because it is called during hover painting (defaults to queen).
- Startup: 500 ms after the window opens, `_check_engine_on_startup()` asks if no UCI
  engine is available: download Stockfish (background `CallableWorker`), open settings,
  or postpone. Downloaded paths are written back into profiles with empty/missing paths,
  but the game is NOT restarted; a 5 s toast announces the install. Choosing "No, I have
  my own" sets `AppSettings.engine_prompt_suppressed` and persists it so the prompt never
  appears again.
- UCI auto-resign: `UCIProfile.auto_resign_cp` (default 1500 = 15 pawns, 0 disables).
  Checked against the engine's own `EngineResult` in `_should_engine_resign()` and against
  live analysis in `GameController.maybe_auto_resign()`.
- LLM context/resign/reasoning/streaming: `GameController.llm_context()` feeds
  `LLMEngine.context_provider` and `LLMCoach(... context=...)`; `LLMProfile.allow_resign`
  gates the `RESIGN` instruction and `EngineResigned` handling; `LLMProfile.reasoning`
  maps via `reasoning_params()`; `AppSettings.stream_coach` uses `CoachWorker.chunk`
  (`LLMClient.chat_stream`) with automatic fallback to a normal request.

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
- New UI strings: add the key to every `lang/<tag>.json`;
  `tests/test_i18n.py` enforces key parity across all languages and `tr()`
  literal coverage. New language files are auto-discovered (BCP 47 filename).
- Clock/setup/LLM changes: extend `tests/test_clock.py`, `tests/test_setup.py`,
  `tests/test_llm_engine.py`; autosave changes should extend `tests/test_autosave.py`.
  UI setup/clock/startup/promotion/toast/autosave changes should be checked in an
  offscreen smoke test.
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
from chess_studio.game.setup import GameSetup
from PySide6.QtCore import QTimer
w.start_new_game(GameSetup(
    white_engine="minimax", black_engine="random",
    time_limit=0.05, time_mode="correspondence",
))
QTimer.singleShot(2000, app.quit)
app.exec()
print("plies:", len(w.board.move_stack))
w.close()
PY
```

## Known caveats

- Undo in human-vs-engine games rewinds to the human's turn (one or two plies).
- Undo does not refund clock time; it just resyncs the side to move.
- Game setup time presets cover Lichess bullet/blitz/rapid/classical controls; chess
  variants (Chess960, Crazyhouse, etc.) are not implemented. Correspondence is currently
  treated as untimed.
- `AnalysisService` uses a second Stockfish process so analysis does not block
  the playing engine. In very fast engine-vs-engine games some evals may be
  discarded as stale; the last settled position is still analyzed.
- Changing language rebuilds the main window automatically (settings are saved
  first).
- On close, background workers get a short graceful wait, then forced
  shutdown for an in-flight search; long LLM requests may be cut off.
- `chess` 2.x is required; older 1.x may work but is not tested.
