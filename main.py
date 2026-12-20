import sys
from pathlib import Path
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QIcon

from app.ui.main_window import MainWindow

if __name__ == "__main__":
    app = QApplication(sys.argv)

    
    icon_path = Path(__file__).resolve().parent / "icon.png"
    print("Путь к иконке:", icon_path)


    icon = QIcon(str(icon_path))
    not icon.isNull()

    if not icon.isNull():
        app.setWindowIcon(icon)

    window = MainWindow()

    if not icon.isNull():
        window.setWindowIcon(icon)

    window.show()
    sys.exit(app.exec())