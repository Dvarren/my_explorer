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
from .preferences import apply_text_preferences


class HomeScreen(QWidget):
    def __init__(self, main_window):
        super().__init__()

        self.main_window = main_window

        self.setAttribute(
            Qt.WidgetAttribute.WA_TranslucentBackground
        )

        # Главный layout.
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 30, 24, 30)
        layout.setSpacing(0)

        # Верхняя пружинка.
        layout.addStretch(1)

        # Центральный контейнер.
        content = QWidget()
        content.setMaximumWidth(520)

        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(12)

        # Заголовок.
        title = QLabel("Выберите папку")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setWordWrap(True)
        title.setStyleSheet("""
            QLabel {
                color: #004394;
                font-size: 32px;
                font-weight: bold;
                padding: 0;
                margin: 0;
            }
        """)

        content_layout.addWidget(title)

        # Строка поиска.
        search_layout = QHBoxLayout()
        search_layout.setSpacing(8)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText(
            "Поиск по имени..."
        )
        self.search_edit.setMinimumHeight(44)
        self.search_edit.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Fixed
        )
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

        self.btn_search.clicked.connect(
            self._start_search
        )

        self.search_edit.returnPressed.connect(
            self._start_search
        )

        search_layout.addWidget(
            self.search_edit,
            1
        )
        search_layout.addWidget(
            self.btn_search
        )

        content_layout.addLayout(search_layout)

        # Подсказка под поиском.
        hint = QLabel(
            "Введите имя файла и нажмите «Найти»"
        )
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hint.setWordWrap(True)
        hint.setStyleSheet("""
            QLabel {
                color: #004394;
                font-size: 14px;
                padding: 0;
                margin: 0;
            }
        """)

        content_layout.addWidget(hint)

        # Кнопки разделов.
        self.btn_bundled = self._create_folder_button(
            "📁  Приложение"
        )
        self.btn_local = self._create_folder_button(
            "💻  Моя папка"
        )
        self.btn_cloud = self._create_folder_button(
            "☁️  Облако"
        )
        self.btn_trash = self._create_folder_button(
            "🗑  Корзина"
        )
        self.btn_settings = self._create_folder_button(
            "⚙️  Настройки"
        )

        self.btn_bundled.clicked.connect(
            lambda: self.main_window.open_folder("bundled")
        )

        self.btn_local.clicked.connect(
            lambda: self.main_window.open_folder("local")
        )

        self.btn_cloud.clicked.connect(
            lambda: self.main_window.open_folder("cloud")
        )

        self.btn_trash.clicked.connect(
            self._open_trash
        )

        self.btn_settings.clicked.connect(
            self._open_settings
        )

        content_layout.addWidget(self.btn_bundled)
        content_layout.addWidget(self.btn_local)
        content_layout.addWidget(self.btn_cloud)
        content_layout.addWidget(self.btn_trash)
        content_layout.addWidget(self.btn_settings)

        # Центрируем контейнер по горизонтали.
        layout.addWidget(
            content,
            alignment=Qt.AlignmentFlag.AlignHCenter
        )

        # Нижняя пружинка.
        layout.addStretch(1)

        self.setStyleSheet("""
            QWidget {
                background-color: transparent;
            }
        """)

    def apply_preferences(self, config):
        apply_text_preferences(self, config)

        icon_size = {
            "small": 24,
            "medium": 40,
            "large": 56,
        }.get(config.get("icon_size"), 40)

        buttons = (
            (
                self.btn_bundled,
                "Приложение",
                QStyle.StandardPixmap.SP_DirIcon,
            ),
            (
                self.btn_local,
                "Моя папка",
                QStyle.StandardPixmap.SP_ComputerIcon,
            ),
            (
                self.btn_cloud,
                "Облако",
                QStyle.StandardPixmap.SP_DriveNetIcon,
            ),
            (
                self.btn_trash,
                "Корзина",
                QStyle.StandardPixmap.SP_TrashIcon,
            ),
            (
                self.btn_settings,
                "Настройки",
                QStyle.StandardPixmap.SP_FileDialogDetailedView,
            ),
        )

        for button, text, standard_icon in buttons:
            # Убираем эмодзи из текста и ставим настоящий QIcon.
            button.setText(text)
            button.setIcon(
                self.style().standardIcon(standard_icon)
            )
            button.setIconSize(
                QSize(icon_size, icon_size)
            )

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
        button.setMinimumWidth(420)

        button.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Fixed
        )

        button.setStyleSheet("""
            QPushButton {
                background-color: #004394;
                color: white;
                border: none;
                border-radius: 14px;
                padding: 8px 18px;
                font-size: 20px;
                font-weight: bold;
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

        handler = getattr(
            self.main_window,
            "open_search_from_home",
            None
        )

        if callable(handler):
            handler(text)
            return

        self.main_window.open_folder("local")

    def _open_trash(self):
        handler = getattr(
            self.main_window,
            "open_trash_from_home",
            None
        )

        if callable(handler):
            handler()

    def _open_settings(self):
        handler = getattr(
            self.main_window,
            "open_settings_from_home",
            None
        )

        if callable(handler):
            handler()
            return

        browser_screen = getattr(
            self.main_window,
            "browser_screen",
            None
        )

        if browser_screen is not None:
            open_settings = getattr(
                browser_screen,
                "open_settings",
                None
            )

            if callable(open_settings):
                open_settings()