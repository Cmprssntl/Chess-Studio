"""Application entry point."""

from __future__ import annotations

import sys
import traceback
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from . import __app_name__, __version__
from .config import PROJECT_ROOT, AppSettings
from .i18n import set_language
from .ui.main_window import MainWindow


def _install_excepthook() -> None:
    def hook(exc_type, exc_value, exc_tb):
        traceback.print_exception(exc_type, exc_value, exc_tb)
        try:
            from .config import config_dir

            log_dir = config_dir()
            log_dir.mkdir(parents=True, exist_ok=True)
            with (log_dir / "error.log").open("a", encoding="utf-8") as handle:
                traceback.print_exception(exc_type, exc_value, exc_tb, file=handle)
        except OSError:
            pass

    sys.excepthook = hook


def main(argv: list[str] | None = None) -> int:
    _install_excepthook()
    app = QApplication(sys.argv if argv is None else argv)
    app.setApplicationName(__app_name__)
    app.setApplicationDisplayName(__app_name__)
    app.setOrganizationName("Chess Studio")
    app.setApplicationVersion(__version__)

    icon_path = Path(__file__).resolve().parent / "assets" / "icon.svg"
    if not icon_path.is_file():
        icon_path = PROJECT_ROOT / "assets" / "icon.svg"
    if icon_path.is_file():
        app.setWindowIcon(QIcon(str(icon_path)))

    settings = AppSettings.load()
    set_language(settings.language)
    window = MainWindow(settings)
    window.show()
    app._main_window = window  # type: ignore[attr-defined]
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
