from __future__ import annotations

from pathlib import Path

from PyQt5.QtCore import QElapsedTimer, QEventLoop, QTimer, Qt
from PyQt5.QtGui import QPixmap
from PyQt5.QtWidgets import QApplication, QSplashScreen, QWidget


class StartupSplash:
    def __init__(
        self,
        app: QApplication,
        base_dir: Path,
        image_name: str,
        minimum_ms: int = 1500,
    ) -> None:
        self._app = app
        self._minimum_ms = max(0, minimum_ms)
        self._timer = QElapsedTimer()
        self._splash = self._build_splash(base_dir, image_name)

    def _build_splash(self, base_dir: Path, image_name: str) -> QSplashScreen | None:
        image_path = base_dir / "Icons" / image_name
        if not image_path.exists():
            return None

        pixmap = QPixmap(str(image_path))
        if pixmap.isNull():
            return None

        max_width = 520
        max_height = 320
        if pixmap.width() > max_width or pixmap.height() > max_height:
            pixmap = pixmap.scaled(max_width, max_height, Qt.KeepAspectRatio, Qt.SmoothTransformation)

        splash = QSplashScreen(pixmap, Qt.WindowStaysOnTopHint | Qt.FramelessWindowHint)
        splash.setAttribute(Qt.WA_TranslucentBackground)
        return splash

    def show(self) -> None:
        if not self._splash:
            return
        self._splash.show()
        self._app.processEvents()
        self._timer.start()

    def finish(self, widget: QWidget | None = None) -> None:
        if not self._splash:
            return

        remaining_ms = max(0, self._minimum_ms - self._timer.elapsed()) if self._timer.isValid() else 0
        if remaining_ms:
            loop = QEventLoop()
            QTimer.singleShot(remaining_ms, loop.quit)
            loop.exec_()

        if widget is not None:
            self._splash.finish(widget)
        else:
            self._splash.close()
        self._app.processEvents()
