from PySide6.QtWidgets import (
    QWidget,
    QStyle,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QLineEdit,
    QSizePolicy,
)
from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QIcon, QPixmap, QPainter, QColor

from .preferences import apply_text_preferences
from ..infra.paths import resource_path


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


class HomeScreen(QWidget):
    def __init__(self, main_window):
        super().__init__()

        self.main_window = main_window

        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        # Главный вертикальный слой
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(24, 30, 24, 30)
        main_layout.setSpacing(0)

        # ===== ОТСТУП СВЕРХУ (опускаем всё вниз) =====
        

        # ===== ВЕРХНЯЯ ЧАСТЬ: Заголовок + Поиск (в одну строку) =====
        top_layout = QHBoxLayout()
        top_layout.setSpacing(20)

        # Заголовок (слева)
        title = QLabel("Выберите папку")
        title.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        title.setStyleSheet("""
            QLabel {
                color: #004394;
                font-size: 32px;
                font-weight: bold;
            }
        """)
        top_layout.addWidget(title)

        # Поиск + кнопка "Найти"
        search_layout = QHBoxLayout()
        search_layout.setSpacing(8)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Поиск по имени...")
        self.search_edit.setMinimumHeight(44)
        
        self.search_edit.setStyleSheet("""
            QLineEdit {
                color: #004394;
                background-color: white;
                border: 2px solid #004394;
                border-radius: 10px;
                padding: 6px 12px;
                font-size: 16px;
            }
            QLineEdit:focus {
                border: 2px solid #2563EB;
            }
        """)

        self.btn_search = QPushButton("Найти")
        self.btn_search.setMinimumSize(105, 44)
        self.btn_search.setStyleSheet("""
            QPushButton {
                background-color: #004394;
                color: white;
                border: none;
                border-radius: 10px;
                padding: 6px 12px;
                font-size: 16px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #2563EB;
            }
            QPushButton:pressed {
                background-color: #00316d;
            }
        """)

        self.btn_search.clicked.connect(self._start_search)
        self.search_edit.returnPressed.connect(self._start_search)

        
        search_layout.addWidget(self.search_edit) 
        search_layout.addWidget(self.btn_search)
        
        self.hint = QLabel("Введите имя файла и нажмите «Найти»")
        self.hint.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.hint.setStyleSheet("QLabel { color: #9fb3c8; font-size: 12px; padding-left: 2px; }")

        search_vertical = QVBoxLayout()
        search_vertical.setSpacing(6)
        search_vertical.setContentsMargins(0, 0, 0, 0)
        
        search_vertical.addLayout(search_layout)
        search_vertical.addWidget(self.hint)

        top_layout.addLayout(search_vertical , 1)  

        main_layout.addLayout(top_layout)
        top_layout.addStretch()
        main_layout.addSpacing(80)  
        
        # ===== КНОПКИ (слева) =====
        buttons_layout = QVBoxLayout()
        buttons_layout.setSpacing(12)

        # Создаём кнопки с текстом (без emoji)
        self.btn_bundled = self._create_folder_button("Приложение")
        self.btn_local = self._create_folder_button("Моя папка")
        self.btn_cloud = self._create_folder_button("Облако")
        self.btn_trash = self._create_folder_button("Корзина")
        self.btn_settings = self._create_folder_button("Настройки")

        # Применяем светло-серые SVG-иконки
        self._apply_icons()

        self.btn_bundled.clicked.connect(lambda: self.main_window.open_folder("bundled"))
        self.btn_local.clicked.connect(lambda: self.main_window.open_folder("local"))
        self.btn_cloud.clicked.connect(lambda: self.main_window.open_folder("cloud"))
        self.btn_trash.clicked.connect(self._open_trash)
        self.btn_settings.clicked.connect(self._open_settings)

        buttons_layout.addWidget(self.btn_bundled, alignment=Qt.AlignmentFlag.AlignLeft)
        buttons_layout.addWidget(self.btn_local, alignment=Qt.AlignmentFlag.AlignLeft)
        buttons_layout.addWidget(self.btn_cloud, alignment=Qt.AlignmentFlag.AlignLeft)
        buttons_layout.addWidget(self.btn_trash, alignment=Qt.AlignmentFlag.AlignLeft)
        buttons_layout.addWidget(self.btn_settings, alignment=Qt.AlignmentFlag.AlignLeft)

        main_layout.addLayout(buttons_layout)

        # Пружинка снизу
        main_layout.addStretch()

        self.setStyleSheet("QWidget { background-color: transparent; }")

    def _apply_icons(self):
        """Применяет светло-серые SVG-иконки к кнопкам."""
        icons = (
            (self.btn_bundled, "icons/folder.svg"),
            (self.btn_local, "icons/monitor.svg"),
            (self.btn_cloud, "icons/cloud.svg"),
            (self.btn_trash, "icons/trash.svg"),
            (self.btn_settings, "icons/settings.svg"),
        )
        for button, path in icons:
            button.setIcon(colored_icon(path, "#a0a0a0"))
            button.setIconSize(QSize(24, 24))

    def apply_preferences(self, config):
        apply_text_preferences(self, config)

        icon_size = {
            "small": 24,
            "medium": 40,
            "large": 56,
        }.get(config.get("icon_size"), 40)

        buttons = (
            (self.btn_bundled, "Приложение", "icons/folder.svg"),
            (self.btn_local, "Моя папка", "icons/monitor.svg"),
            (self.btn_cloud, "Облако", "icons/cloud.svg"),
            (self.btn_trash, "Корзина", "icons/trash.svg"),
            (self.btn_settings, "Настройки", "icons/settings.svg"),
        )

        for button, text, icon_path in buttons:
            button.setText(text)
            button.setIcon(colored_icon(icon_path, "#a0a0a0"))
            button.setIconSize(QSize(icon_size, icon_size))

            minimum_height = max(
                60,
                icon_size + 24,
                button.fontMetrics().height() + 24,
            )
            button.setMinimumHeight(minimum_height)
            button.updateGeometry()

        self.updateGeometry()
        self.update()

    def _create_folder_button(self, text):
        button = QPushButton(text)
        button.setMinimumHeight(60)
        button.setFixedWidth(300)
        button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        button.setStyleSheet("""
            QPushButton {
                background-color: #004394;
                color: white;
                border: none;
                border-radius: 14px;
                padding: 8px 18px;
                font-size: 20px;
                font-weight: bold;
                text-align: left;
            }
            QPushButton:hover {
                background-color: #2563EB;
            }
            QPushButton:pressed {
                background-color: #00316d;
            }
        """)
        return button

    def _start_search(self):
        text = self.search_edit.text().strip()
        handler = getattr(self.main_window, "open_search_from_home", None)
        if callable(handler):
            handler(text)
            return
        self.main_window.open_folder("local")

    def _open_trash(self):
        handler = getattr(self.main_window, "open_trash_from_home", None)
        if callable(handler):
            handler()

    def _open_settings(self):
        handler = getattr(self.main_window, "open_settings_from_home", None)
        if callable(handler):
            handler()
            return

        browser_screen = getattr(self.main_window, "browser_screen", None)
        if browser_screen is not None:
            open_settings = getattr(browser_screen, "open_settings", None)
            if callable(open_settings):
                open_settings()