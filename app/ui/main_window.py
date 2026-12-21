from PySide6.QtWidgets import (
    QMainWindow,
    QStackedWidget,
    QMessageBox,
    QLabel,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QDialog,
    QApplication,
)

from PySide6.QtGui import (
    QPixmap,
    QPalette,
    QBrush,
    QIcon,
    QPainter,
    QColor,
)

from PySide6.QtCore import Qt, QSize

from .home_screen import HomeScreen
from .browser_screen import BrowserScreen
from .cloud_dialog import CloudDialog
from .settings_dialog import SettingsDialog
from .trash_dialog import TrashDialog

from ..infra.config import load_config, save_config
from ..infra.paths import resource_path

from ..providers.bundled import BundledProvider
from ..providers.local_folder import LocalFolderProvider
from ..providers.cloud import CloudProvider


def colored_icon(path: str, color: str = "#a0a0a0") -> QIcon:
    """Загружает SVG/PNG и перекрашивает его в указанный цвет."""
    pixmap = QPixmap(str(resource_path(path)))
    if pixmap.isNull():
        return QIcon()
    colored = QPixmap(pixmap.size())
    colored.fill(Qt.GlobalColor.transparent)
    painter = QPainter(colored)
    painter.drawPixmap(0, 0, pixmap)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    painter.fillRect(colored.rect(), QColor(color))
    painter.end()
    return QIcon(colored)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()

        self.setWindowTitle("Мой Проводник")
        self.resize(1100, 780)

        bg_path = resource_path("logo.jpg.png")

        palette = self.palette()
        palette.setBrush(
            QPalette.ColorRole.Window,
            QBrush(Qt.GlobalColor.white),
        )
        self.setPalette(palette)

        self.config = load_config()
        cfg = self.config

        self.providers = {
            "bundled": BundledProvider(),
            "local": LocalFolderProvider(
                cfg["local_folder"]
            ),
            "cloud": CloudProvider(),
        }

        self.background_label = QLabel()
        
        # ИЗМЕНЕНИЕ: Выравниваем картинку по центру (было AlignRight)
        self.background_label.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )
        self.background_label.setStyleSheet(
            "background-color: #2b2b2b;"
        )

        if bg_path.exists():
            pixmap = QPixmap(str(bg_path))
            pixmap = pixmap.scaled(
                650,
                650,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            self._logo_pixmap = pixmap
            self.background_label.setPixmap(pixmap)
        else:
            print(
                f"Фоновое изображение не найдено: {bg_path}"
            )

        self.stack = QStackedWidget()
        self.stack.setStyleSheet(
            "background-color: transparent;"
        )

        layout = QVBoxLayout(self.background_label)
        
        # Если логотип встал ровно по центру, но вам нужно сдвинуть его чуть ЛЕВЕЕ,
        # раскомментируйте строку ниже и меняйте число 150 (отступ справа):
        # layout.setContentsMargins(0, 0, 150, 0) 
        
        layout.addWidget(self.stack)

        # --- Кнопка "Выйти" со светло-серой иконкой и текстом ---
        exit_layout = QHBoxLayout()
        exit_layout.addStretch()

        self.btn_exit = QPushButton("  Выйти")
        self.btn_exit.setFixedSize(120, 35)
        self.btn_exit.setStyleSheet("""
            QPushButton {
                background-color: #d9534f;
                color: #a0a0a0;
                border: none;
                border-radius: 5px;
                font-weight: bold;
                padding-left: 6px;
                text-align: left;
            }
            QPushButton:hover {
                background-color: #c9302c;
                color: #c0c0c0;
            }
        """)
        self.btn_exit.setIcon(colored_icon("icons/logout.svg", "#a0a0a0"))
        self.btn_exit.setIconSize(QSize(18, 18))
        self.btn_exit.clicked.connect(self.close)

        exit_layout.addWidget(self.btn_exit)
        layout.addLayout(exit_layout)

        self.setCentralWidget(self.background_label)

        self.home_screen = HomeScreen(self)
        self.browser_screen = BrowserScreen(self)

        self.stack.addWidget(self.home_screen)
        self.stack.addWidget(self.browser_screen)
        self.apply_preferences()

    def _ensure_cloud_connection(self) -> bool:
        provider = self.providers["cloud"]

        try:
            connected = (
                bool(provider.token)
                and provider.ping()
            )
        except Exception:
            connected = False

        if connected:
            return True

        dialog = CloudDialog(
            url=provider.base or "http://localhost:8765",
            token=provider.token,
            parent=self,
        )

        if dialog.exec() != QDialog.DialogCode.Accepted:
            return False

        try:
            save_config({
                "cloud_url": dialog.result_url,
                "cloud_token": dialog.result_token,
            })

            self.providers["cloud"] = CloudProvider()
            return True

        except Exception as error:
            QMessageBox.critical(
                self,
                "Ошибка подключения",
                str(error),
            )
            return False

    def open_folder(
        self,
        provider_id: str,
        search: str = "",
    ):
        if provider_id == "cloud":
            if not self._ensure_cloud_connection():
                return

        provider = self.providers.get(provider_id)

        if provider is None:
            return

        self.browser_screen.open_provider(
            provider,
            "",
        )

        self.stack.setCurrentWidget(
            self.browser_screen
        )

        if search.strip():
            self.browser_screen._run_search(
                search.strip()
            )

    def open_search_from_home(self, text=""):
        text = text.strip()

        if not text:
            self.show_home()
            return

        self.stack.setCurrentWidget(
            self.browser_screen
        )

        self.browser_screen.open_global_search(
            text
        )

    def open_trash_from_home(self):
        provider = self.providers.get("local")

        if not isinstance(
            provider,
            LocalFolderProvider,
        ):
            QMessageBox.warning(
                self,
                "Корзина",
                "Локальная папка недоступна.",
            )
            return

        trash_providers = [("Моя папка", provider)]
        cloud = self.providers.get("cloud")

        if (
            isinstance(cloud, CloudProvider)
            and cloud.base
            and cloud.token
        ):
            trash_providers.append(("Облако", cloud))

        dialog = TrashDialog(
            provider,
            self,
            providers=trash_providers,
        )

        dialog.exec()

        current = self.browser_screen.provider

        if (
            isinstance(
                current,
                (LocalFolderProvider, CloudProvider),
            )
            and not self.browser_screen._global_search
        ):
            self.browser_screen.refresh()

    def apply_preferences(self):
        cfg = self.config

        app = QApplication.instance()

        if app is not None:
            font = app.font()
            font.setPointSize(
                {
                    "small": 10,
                    "normal": 12,
                    "large": 15,
                }.get(cfg.get("text_size"), 12)
            )
            app.setFont(font)

        if hasattr(self, "_logo_pixmap"):
            if cfg.get("show_logo", True):
                self.background_label.setPixmap(
                    self._logo_pixmap
                )
            else:
                self.background_label.clear()

        self.home_screen.apply_preferences(cfg)
        self.browser_screen.apply_preferences(cfg)

    def open_settings(self):
        cfg = load_config()
        dialog = SettingsDialog(local_folder=cfg["local_folder"], config=cfg, parent=self)
        if dialog.exec() != QDialog.DialogCode.Accepted: return
        old_local = self.providers.get("local")
        try:
            new_provider = LocalFolderProvider(dialog.result_folder)
            save_config(dialog.result_config)
            self.config = load_config()
        except Exception as error:
            QMessageBox.critical(self, "Ошибка", f"Не удалось сохранить настройки:\n{error}"); return
        self.providers["local"] = new_provider
        self.apply_preferences()
        if old_local is not None and old_local.root == new_provider.root:
            # Настройки вида не должны выбрасывать из текущей папки.
            # BundledProvider тоже наследник LocalFolderProvider, но его
            # подменять на «Мою папку» нельзя.
            self.browser_screen.replace_provider(old_local, new_provider)
        elif self.browser_screen.provider is old_local:
            self.browser_screen.open_provider(new_provider)
            if self.browser_screen._copy_provider is old_local:
                self.browser_screen._copy_provider = None
                self.browser_screen._copy_paths = []

    def open_settings_from_home(self):
        self.open_settings()

    def show_home(self):
        self.stack.setCurrentWidget(
            self.home_screen
        )
