import sys
import ctypes
from pathlib import Path

from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QIcon
from app.infra.paths import resource_path
from app.ui.main_window import MainWindow

if __name__ == "__main__":
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("my.explorer.app")
    except Exception:
        pass

    app = QApplication(sys.argv)
    icon_path = resource_path("icon.png.png")
    icon = QIcon(str(icon_path))

    if not icon.isNull():
        app.setWindowIcon(icon)

    window = MainWindow()

    if not icon.isNull():
        window.setWindowIcon(icon)

    window.show()
    sys.exit(app.exec())
