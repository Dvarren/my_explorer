import sys
import traceback

from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QIcon


try:
    from app.ui.main_window import MainWindow
    from app.infra.paths import resource_path
except Exception as e:
    print("❌ ОШИБКА ПРИ ИМПОРТЕ ФАЙЛОВ!")
    traceback.print_exc()
    input("Нажмите Enter, чтобы закрыть...")
    sys.exit(1)

if __name__ == "__main__":
    print("1. Старт приложения...")
    app = QApplication(sys.argv)

    try:
        print("2. Поиск иконки...")
        icon_path = resource_path("icon.png")
        if icon_path.exists():
            app.setWindowIcon(QIcon(str(icon_path)))
            print("   Иконка установлена.")
        else:
            print(f"   ⚠️ Иконка не найдена по пути: {icon_path}")

        print("3. Создание окна (MainWindow)...")
        window = MainWindow()
        
        print("4. Показ окна...")
        window.show()
        
        print("5. Запуск цикла событий...")
        sys.exit(app.exec())
        
    except Exception as e:
        print("\n❌ ОШИБКА ПРИ СОЗДАНИИ ОКНА!")
        traceback.print_exc()
        input("Нажмите Enter, чтобы закрыть...")