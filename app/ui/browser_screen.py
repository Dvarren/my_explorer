import json
from pathlib import PurePosixPath

from PySide6.QtWidgets import (
    QApplication,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QLabel,
    QListView,
    QMessageBox,
    QLineEdit,
    QInputDialog,
    QAbstractItemView,
    QMenu,
)

from PySide6.QtCore import (
    Qt,
    Signal,
    QItemSelectionModel,
    QSize,
    QMimeData,
)

from PySide6.QtGui import (
    QShortcut,
    QKeySequence,
    QDrag,
)

from .preferences import (
    apply_text_preferences,
    PreferenceFileDelegate,
)

from .file_model import FileListModel
from ..providers.local_folder import LocalFolderProvider
from ..providers.cloud import CloudProvider


BUTTON_STYLE = """
    QPushButton {
        color: #004394;
        font-weight: bold;
        font-size: 15px;
        background-color: white;
        border: 2px solid #004394;
        border-radius: 6px;
        padding: 6px 10px;
        min-height: 34px;
    }

    QPushButton:hover {
        background-color: #E0E7FF;
    }

    QPushButton:disabled {
        color: #888888;
        border-color: #BBBBBB;
        background-color: #EEEEEE;
    }
"""


class FileListView(QListView):
    drop_requested = Signal(object, object)

    MIME_TYPE = "application/x-myexplorer-local-items"

    def __init__(self, parent=None):
        super().__init__(parent)

        self._drag_start_position = None

        self.can_drag_items = lambda: False

        self.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection
        )

        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)

        self.setDropIndicatorShown(True)
        self.setDragDropOverwriteMode(False)

        self.setDragDropMode(
            QAbstractItemView.DragDropMode.DragDrop
        )

        self.setDefaultDropAction(
            Qt.DropAction.MoveAction
        )

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_start_position = (
                event.position().toPoint()
            )

        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if (
            self._drag_start_position is not None
            and event.buttons()
            & Qt.MouseButton.LeftButton
        ):
            current_position = (
                event.position().toPoint()
            )

            distance = (
                current_position
                - self._drag_start_position
            ).manhattanLength()

            if distance >= QApplication.startDragDistance():
                start_index = self.indexAt(
                    self._drag_start_position
                )

                if (
                    start_index.isValid()
                    and self.selectionModel().isSelected(
                        start_index
                    )
                    and self.can_drag_items()
                ):
                    self.startDrag(
                        Qt.DropAction.MoveAction
                    )

                    self._drag_start_position = None
                    return

        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        self._drag_start_position = None

    def startDrag(self, supported_actions):
        if not self.can_drag_items():
            return

        paths = []

        for index in self.selectionModel().selectedRows():
            entry = index.data(
                FileListModel.EntryRole
            )

            if entry is not None:
                paths.append(entry.path)

        if not paths:
            return

        mime_data = QMimeData()

        mime_data.setData(
            self.MIME_TYPE,
            json.dumps(
                paths,
                ensure_ascii=False,
            ).encode("utf-8"),
        )

        drag = QDrag(self)
        drag.setMimeData(mime_data)

        drag.exec(
            Qt.DropAction.MoveAction
        )

    def _accepts_drag(self, event):
        return (
            self.can_drag_items()
            and event.mimeData().hasFormat(
                self.MIME_TYPE
            )
        )

    def dragEnterEvent(self, event):
        if not self._accepts_drag(event):
            event.ignore()
            return

        event.setDropAction(
            Qt.DropAction.MoveAction
        )
        event.accept()

    def dragMoveEvent(self, event):
        if not self._accepts_drag(event):
            event.ignore()
            return

        position = event.position().toPoint()
        index = self.indexAt(position)

        if not index.isValid():
            event.ignore()
            return

        target_entry = self.model().data(
            index,
            FileListModel.EntryRole,
        )

        if (
            target_entry is None
            or not target_entry.is_dir
        ):
            event.ignore()
            return

        event.setDropAction(
            Qt.DropAction.MoveAction
        )
        event.accept()

    def dropEvent(self, event):
        if not self._accepts_drag(event):
            event.ignore()
            return

        try:
            raw_data = bytes(
                event.mimeData().data(
                    self.MIME_TYPE
                )
            )

            paths = json.loads(
                raw_data.decode("utf-8")
            )

        except (
            ValueError,
            UnicodeDecodeError,
            TypeError,
        ):
            event.ignore()
            return

        if (
            not isinstance(paths, list)
            or not paths
            or not all(
                isinstance(path, str)
                for path in paths
            )
        ):
            event.ignore()
            return

        position = event.position().toPoint()
        target_index = self.indexAt(position)

        if not target_index.isValid():
            event.ignore()
            return

        target_entry = self.model().data(
            target_index,
            FileListModel.EntryRole,
        )

        if (
            target_entry is None
            or not target_entry.is_dir
        ):
            event.ignore()
            return

        event.setDropAction(
            Qt.DropAction.MoveAction
        )
        event.accept()

        self.drop_requested.emit(
            paths,
            target_index,
        )


class BrowserScreen(QWidget):
    def __init__(self, main_window):
        super().__init__()

        self.main_window = main_window
        self.provider = None
        self.current_path = ""

        self._copy_provider = None
        self._copy_paths = []

        self._history = []
        self._history_index = -1

        self._search_query = ""
        self._global_search = False
        self._global_query = ""

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        navigation_bar = QHBoxLayout()
        navigation_bar.setSpacing(6)

        self.btn_back = QPushButton("←")
        self.btn_back.setToolTip("Назад")
        self.btn_back.setStyleSheet(BUTTON_STYLE)
        self.btn_back.clicked.connect(self._go_back)

        self.btn_forward = QPushButton("→")
        self.btn_forward.setToolTip("Вперёд")
        self.btn_forward.setStyleSheet(BUTTON_STYLE)
        self.btn_forward.clicked.connect(self._go_forward)

        self.btn_up = QPushButton("↑")
        self.btn_up.setToolTip("На уровень выше")
        self.btn_up.setStyleSheet(BUTTON_STYLE)
        self.btn_up.clicked.connect(self._go_up)

        self.btn_home = QPushButton("⌂")
        self.btn_home.setToolTip("Главный экран")
        self.btn_home.setStyleSheet(BUTTON_STYLE)
        self.btn_home.clicked.connect(
            self.main_window.show_home
        )

        self.path_edit = QLineEdit()
        self.path_edit.setPlaceholderText(
            "Введите путь и нажмите Enter"
        )
        self.path_edit.setMinimumHeight(38)
        self.path_edit.setStyleSheet("""
            QLineEdit {
                color: #004394;
                background-color: white;
                border: 2px solid #004394;
                border-radius: 6px;
                padding: 5px 9px;
                font-size: 16px;
            }
        """)
        self.path_edit.returnPressed.connect(
            self._go_to_address
        )

        self.btn_settings = QPushButton("Настройки")
        self.btn_settings.setStyleSheet(BUTTON_STYLE)
        self.btn_settings.clicked.connect(
            self.main_window.open_settings
        )

        navigation_bar.addWidget(self.btn_back)
        navigation_bar.addWidget(self.btn_forward)
        navigation_bar.addWidget(self.btn_up)
        navigation_bar.addWidget(self.btn_home)
        navigation_bar.addWidget(self.path_edit, 1)
        navigation_bar.addWidget(self.btn_settings)

        layout.addLayout(navigation_bar)

        search_bar = QHBoxLayout()
        search_bar.setSpacing(6)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText(
            "Поиск по всем вложенным папкам..."
        )
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setMinimumHeight(40)
        self.search_edit.setStyleSheet("""
            QLineEdit {
                color: #004394;
                background-color: white;
                border: 2px solid #004394;
                border-radius: 6px;
                padding: 5px 9px;
                font-size: 16px;
            }
        """)

        self.btn_search = QPushButton("Найти")
        self.btn_search.setStyleSheet(BUTTON_STYLE)
        self.btn_search.clicked.connect(
            self._run_search_from_input
        )

        self.search_edit.returnPressed.connect(
            self._run_search_from_input
        )

        search_bar.addWidget(self.search_edit, 1)
        search_bar.addWidget(self.btn_search)

        layout.addLayout(search_bar)

        self.btn_create = QPushButton("Создать файл")
        self.btn_copy = QPushButton("Копировать")
        self.btn_paste = QPushButton("Вставить")
        self.btn_delete = QPushButton("Удалить")
        self.btn_rename = QPushButton("Переименовать")
        self.btn_move = QPushButton("Переместить")
        self.btn_trash = QPushButton("В корзину")
        self.btn_refresh = QPushButton("Обновить")

        for button in (
            self.btn_create,
            self.btn_copy,
            self.btn_paste,
            self.btn_delete,
            self.btn_rename,
            self.btn_move,
            self.btn_trash,
            self.btn_refresh,
        ):
            button.hide()

        self.btn_create.clicked.connect(
            self._create_file
        )
        self.btn_copy.clicked.connect(
            self._copy_selected
        )
        self.btn_paste.clicked.connect(
            self._paste
        )
        self.btn_delete.clicked.connect(
            self._delete_selected
        )
        self.btn_rename.clicked.connect(
            self._rename_selected
        )
        self.btn_move.clicked.connect(
            self._move_selected
        )
        self.btn_trash.clicked.connect(
            self._trash_selected
        )
        self.btn_refresh.clicked.connect(
            self.refresh
        )

        self.model = FileListModel()

        self.view = FileListView()
        self.view.setModel(self.model)

        self.view.can_drag_items = lambda: (
            isinstance(
                self.provider,
                LocalFolderProvider,
            )
            and not self._global_search
            and not self._search_query
        )

        self.view.drop_requested.connect(
            self._drop_items
        )

        self.file_delegate = PreferenceFileDelegate(
            self.view
        )

        self.view.setItemDelegate(
            self.file_delegate
        )

        self.view.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection
        )

        self.view.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )

        self.view.setContextMenuPolicy(
            Qt.ContextMenuPolicy.CustomContextMenu
        )

        self.view.customContextMenuRequested.connect(
            self._show_context_menu
        )

        self.view.setStyleSheet("""
            QListView {
                font-size: 18px;
                padding: 10px;
                background-color: white;
                color: #004394;
            }
        """)

        self.view.doubleClicked.connect(
            self._on_double_click
        )

        self.view.selectionModel().selectionChanged.connect(
            self._update_buttons
        )

        self.rename_shortcut = QShortcut(
            QKeySequence("F2"),
            self.view,
        )
        self.rename_shortcut.activated.connect(
            self._rename_selected
        )

        self.trash_shortcut = QShortcut(
            QKeySequence("Delete"),
            self.view,
        )
        self.trash_shortcut.activated.connect(
            self._trash_selected
        )

        self.copy_shortcut = QShortcut(
            QKeySequence("Ctrl+C"),
            self.view,
        )
        self.copy_shortcut.activated.connect(
            self._copy_selected
        )

        self.paste_shortcut = QShortcut(
            QKeySequence("Ctrl+V"),
            self.view,
        )
        self.paste_shortcut.activated.connect(
            self._paste
        )

        layout.addWidget(self.view, 1)

        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        self.status_label.setStyleSheet(
            "font-size: 14px; color: #004394;"
        )

        layout.addWidget(self.status_label)

        self._update_buttons()

    def apply_preferences(self, config):
        apply_text_preferences(self, config)

        icon_size = {
            "small": 24,
            "medium": 48,
            "large": 72,
        }.get(config.get("icon_size"), 48)

        self.view.setIconSize(
            QSize(icon_size, icon_size)
        )

        mode = config.get("view_mode", "list")
        self.view.setWordWrap(False)
        self.view.setTextElideMode(
            Qt.TextElideMode.ElideRight
        )

        if mode == "tile":
            self.view.setViewMode(
                QListView.ViewMode.IconMode
            )
            self.view.setFlow(
                QListView.Flow.LeftToRight
            )
            self.view.setWrapping(True)
            self.view.setResizeMode(
                QListView.ResizeMode.Adjust
            )
            self.view.setMovement(
                QListView.Movement.Static
            )
            self.view.setSpacing(10)

            text_height = self.view.fontMetrics().height()

            self.view.setGridSize(
                QSize(
                    max(180, icon_size + 100),
                    icon_size + text_height + 28,
                )
            )

        else:
            self.view.setViewMode(
                QListView.ViewMode.ListMode
            )
            self.view.setFlow(
                QListView.Flow.TopToBottom
            )
            self.view.setWrapping(False)
            self.view.setResizeMode(
                QListView.ResizeMode.Adjust
            )
            self.view.setMovement(
                QListView.Movement.Static
            )
            self.view.setGridSize(QSize())
            self.view.setSpacing(
                4 if mode == "table" else 1
            )

        self.view.doItemsLayout()
        self.view.updateGeometry()
        self.view.viewport().update()

    def _normalize_path(self, path: str) -> str:
        value = str(path or "").replace("\\", "/").strip("/")

        if not value or value == ".":
            return ""

        return str(PurePosixPath(value))

    def _set_search_text(self, text: str):
        old_state = self.search_edit.blockSignals(True)
        self.search_edit.setText(text)
        self.search_edit.blockSignals(old_state)

    def _selected_entries(self):
        entries = []

        selection_model = self.view.selectionModel()

        if selection_model is None:
            return entries

        indexes = selection_model.selectedRows()

        for index in indexes:
            entry = self.model.data(
                index,
                FileListModel.EntryRole,
            )

            if entry is not None:
                entries.append(entry)

        return entries

    def _selected_entry(self):
        entries = self._selected_entries()

        if not entries:
            return None

        return entries[0]

    def _update_buttons(self, *_):
        is_local = isinstance(
            self.provider,
            LocalFolderProvider,
        )

        is_managed = isinstance(
            self.provider,
            (
                LocalFolderProvider,
                CloudProvider,
            ),
        )

        entries = self._selected_entries()
        has_selection = bool(entries)
        only_one = len(entries) == 1

        has_copy = bool(
            self._copy_provider is not None
            and self._copy_paths
        )

        in_global_search = self._global_search

        self.btn_back.setEnabled(
            self._history_index > 0
        )

        self.btn_forward.setEnabled(
            0 <= self._history_index
            < len(self._history) - 1
        )

        self.btn_up.setEnabled(
            self.provider is not None
            and bool(self.current_path)
            and not in_global_search
        )

        self.btn_create.setEnabled(
            is_local
            and not in_global_search
        )

        self.btn_copy.setEnabled(
            is_local
            and has_selection
            and not in_global_search
        )

        self.btn_paste.setEnabled(
            is_local
            and has_copy
            and not in_global_search
        )

        self.btn_delete.setEnabled(
            is_local
            and has_selection
            and not in_global_search
        )

        self.btn_rename.setEnabled(
            is_managed
            and only_one
            and not in_global_search
        )

        self.btn_move.setEnabled(
            is_managed
            and has_selection
            and not in_global_search
        )

        self.btn_trash.setEnabled(
            is_managed
            and has_selection
            and not in_global_search
        )

        self.btn_refresh.setEnabled(
            self.provider is not None
            or self._global_search
        )

    def open_provider(
        self,
        provider,
        path: str = "",
    ):
        self._history = [
            (
                provider,
                self._normalize_path(path),
            )
        ]
        self._history_index = 0

        self._show_location(
            provider,
            path,
        )

    def _show_location(
        self,
        provider,
        path: str,
    ):
        self.provider = provider
        self.current_path = self._normalize_path(path)

        self._global_search = False
        self._global_query = ""
        self._search_query = ""

        self._set_search_text("")
        self.model.set_show_paths(False)

        self.refresh()

    def _navigate_to(
        self,
        provider,
        path: str,
    ):
        path = self._normalize_path(path)

        current = (
            self.provider,
            self.current_path,
        )

        if current == (provider, path):
            return

        self._history = self._history[
            : self._history_index + 1
        ]

        self._history.append(
            (provider, path)
        )
        self._history_index += 1

        self._show_location(
            provider,
            path,
        )

    def refresh(self):
        if self._global_search:
            self._run_global_search()
            return

        if self.provider is None:
            self.model.set_entries([])
            self._update_buttons()
            return

        if self._search_query:
            self._run_search(
                self._search_query
            )
            return

        self._update_path_edit()

        try:
            entries = self.provider.list_dir(
                self.current_path
            )

            self.model.set_entries(entries)

            self.status_label.setText(
                f"Элементов: {len(entries)}"
            )

        except Exception as error:
            self.model.set_entries([])

            QMessageBox.critical(
                self,
                "Ошибка",
                f"Не удалось прочитать папку:\n{error}",
            )

        self._update_buttons()

    def _update_path_edit(self):
        if self._global_search:
            self.path_edit.setText(
                "Все разделы — поиск: "
                f"{self._global_query}"
            )
            return

        if self.provider is None:
            self.path_edit.clear()
            return

        parts = [self.provider.root_label]

        if self.current_path:
            parts.extend(
                PurePosixPath(
                    self.current_path
                ).parts
            )

        self.path_edit.setText(
            " / ".join(parts)
        )

    def _go_back(self):
        if self._history_index <= 0:
            return

        self._history_index -= 1

        provider, path = self._history[
            self._history_index
        ]

        self._show_location(
            provider,
            path,
        )

    def _go_forward(self):
        if (
            self._history_index < 0
            or self._history_index
            >= len(self._history) - 1
        ):
            return

        self._history_index += 1

        provider, path = self._history[
            self._history_index
        ]

        self._show_location(
            provider,
            path,
        )

    def _go_up(self):
        if self.provider is None:
            return

        if not self.current_path:
            return

        parent = PurePosixPath(
            self.current_path
        ).parent

        if str(parent) == ".":
            parent_path = ""
        else:
            parent_path = str(parent)

        self._navigate_to(
            self.provider,
            parent_path,
        )

    def _go_to_address(self):
        if self.provider is None:
            return

        value = self.path_edit.text().strip()

        if not value:
            self._navigate_to(
                self.provider,
                "",
            )
            return

        value = value.replace("\\", "/")
        root_label = self.provider.root_label

        if value.casefold().startswith(
            root_label.casefold()
        ):
            value = value[len(root_label):]

        value = value.strip(" /")
        parts = PurePosixPath(value).parts

        if ".." in parts:
            QMessageBox.warning(
                self,
                "Недопустимый путь",
                "Нельзя перейти выше корневой папки.",
            )
            self._update_path_edit()
            return

        self._navigate_to(
            self.provider,
            self._normalize_path(value),
        )

    def _run_search_from_input(self):
        query = self.search_edit.text().strip()

        if not query:
            self._search_query = ""
            self.model.set_show_paths(False)
            self.refresh()
            return

        if self._global_search:
            self.main_window.open_search_from_home(
                query
            )
            return

        if self.provider is None:
            self.main_window.open_search_from_home(
                query
            )
            return

        self._run_search(query)

    def _run_search(self, query: str):
        if self.provider is None:
            return

        query = query.strip()

        if not query:
            self._search_query = ""
            self.model.set_show_paths(False)
            self.refresh()
            return

        self._global_search = False
        self._search_query = query
        self.model.set_show_paths(True)

        try:
            results = self.provider.search(
                query,
                self.current_path,
            )

            self.model.set_entries(results)

            self._update_path_edit()
            self.path_edit.setText(
                self.path_edit.text()
                + f" — найдено: {len(results)}"
            )

            self.status_label.setText(
                f"Найдено: {len(results)}"
            )

        except Exception as error:
            self.model.set_entries([])

            QMessageBox.critical(
                self,
                "Ошибка поиска",
                f"Не удалось выполнить поиск:\n{error}",
            )

        self._update_buttons()

    def open_global_search(self, query: str):
        query = query.strip()

        if not query:
            return

        self.provider = None
        self.current_path = ""
        self._global_search = True
        self._global_query = query
        self._search_query = ""

        self._set_search_text(query)
        self._run_global_search()

    def _run_global_search(self):
        if not self._global_search:
            return

        all_results = []
        errors = []

        providers = self.main_window.providers

        enabled_sources = self.main_window.config.get(
            "search_sources",
            {},
        )

        for provider_id, provider in providers.items():
            if not enabled_sources.get(provider_id, True):
                continue

            try:
                results = provider.search(
                    self._global_query,
                    "",
                )
                all_results.extend(results)

            except Exception as error:
                errors.append(
                    f"{provider.display_name}: {error}"
                )

        all_results.sort(
            key=lambda entry: (
                entry.provider_id,
                not entry.is_dir,
                entry.path.casefold(),
            )
        )

        self.model.set_show_paths(
            True,
            show_providers=True,
        )
        self.model.set_entries(all_results)

        self._update_path_edit()

        message = (
            "Найдено во всех разделах: "
            f"{len(all_results)}"
        )

        if errors:
            message += (
                "\nНе удалось проверить: "
                + "; ".join(errors)
            )

        self.status_label.setText(message)
        self._update_buttons()

    def _on_double_click(self, index):
        if not index.isValid():
            return

        entry = self.model.data(
            index,
            FileListModel.EntryRole,
        )

        if entry is None:
            return

        if self._global_search:
            provider = self.main_window.providers.get(
                entry.provider_id
            )

            if provider is None:
                return
        else:
            provider = self.provider

        if entry.is_dir:
            self.open_provider(
                provider,
                entry.path,
            )
            return

        try:
            provider.open_file(entry.path)

        except Exception as error:
            QMessageBox.critical(
                self,
                "Ошибка",
                f"Не удалось открыть файл:\n{error}",
            )

    def _create_file(self):
        if not isinstance(
            self.provider,
            LocalFolderProvider,
        ):
            return

        name, accepted = QInputDialog.getText(
            self,
            "Создать файл",
            "Имя файла с расширением:",
            text="Новый файл.txt",
        )

        if not accepted:
            return

        name = name.strip()

        if not name:
            return

        try:
            self.provider.create_file(
                self.current_path,
                name,
            )

        except FileExistsError:
            QMessageBox.warning(
                self,
                "Файл уже существует",
                "Файл или папка с таким именем "
                "уже существует.",
            )
            return

        except Exception as error:
            QMessageBox.critical(
                self,
                "Ошибка",
                f"Не удалось создать файл:\n{error}",
            )
            return

        self._set_search_text("")
        self._search_query = ""
        self.refresh()

        self.status_label.setText(
            f"Создан файл: {name}"
        )

    def _copy_selected(self):
        if not isinstance(
            self.provider,
            LocalFolderProvider,
        ):
            return

        entries = self._selected_entries()

        if not entries:
            return

        self._copy_provider = self.provider
        self._copy_paths = [
            entry.path
            for entry in entries
        ]

        self.status_label.setText(
            f"Выбрано объектов для копирования: "
            f"{len(entries)}. Перейдите в папку "
            "назначения и нажмите «Вставить»."
        )

        self._update_buttons()

    def _paste(self):
        if not isinstance(
            self.provider,
            LocalFolderProvider,
        ):
            return

        if (
            self._copy_provider is None
            or not self._copy_paths
        ):
            return

        copied_names = []
        errors = []

        for path in list(self._copy_paths):
            try:
                copied_names.append(
                    self._copy_provider.copy_to(
                        path,
                        self.provider,
                        self.current_path,
                    )
                )

            except Exception as error:
                errors.append(str(error))

        self._set_search_text("")
        self._search_query = ""
        self.refresh()

        if copied_names:
            self.status_label.setText(
                f"Скопировано объектов: "
                f"{len(copied_names)}"
            )

        if errors:
            QMessageBox.warning(
                self,
                "Ошибка копирования",
                "\n".join(errors),
            )

    def _rename_selected(self):
        if not isinstance(
            self.provider,
            (
                LocalFolderProvider,
                CloudProvider,
            ),
        ):
            return

        entries = self._selected_entries()

        if len(entries) != 1:
            QMessageBox.information(
                self,
                "Переименование",
                "Выберите только один объект.",
            )
            return

        entry = entries[0]

        name, accepted = QInputDialog.getText(
            self,
            "Переименовать",
            "Новое имя:",
            text=entry.name,
        )

        if not accepted:
            return

        name = name.strip()

        if not name or name == entry.name:
            return

        try:
            self.provider.rename(
                entry.path,
                name,
            )

            self.refresh()

            self.status_label.setText(
                f"Переименовано: {name}"
            )

        except Exception as error:
            QMessageBox.critical(
                self,
                "Ошибка переименования",
                str(error),
            )

    def _move_selected(self):
        if not isinstance(
            self.provider,
            (
                LocalFolderProvider,
                CloudProvider,
            ),
        ):
            return

        entries = self._selected_entries()

        if not entries:
            return

        destination, accepted = QInputDialog.getText(
            self,
            "Переместить",
            "Путь папки назначения "
            "относительно корня:",
            text=self.current_path,
        )

        if not accepted:
            return

        destination = destination.strip()
        errors = []
        moved = 0

        for entry in entries:
            try:
                self.provider.move(
                    entry.path,
                    destination,
                )
                moved += 1

            except Exception as error:
                errors.append(
                    f"{entry.name}: {error}"
                )

        self.refresh()

        if moved:
            self.status_label.setText(
                f"Перемещено объектов: {moved}"
            )

        if errors:
            QMessageBox.warning(
                self,
                "Ошибка перемещения",
                "\n".join(errors),
            )

    def _trash_selected(self):
        if not isinstance(
            self.provider,
            (
                LocalFolderProvider,
                CloudProvider,
            ),
        ):
            return

        entries = self._selected_entries()

        if not entries:
            return

        names = "\n".join(
            f"• {entry.name}"
            for entry in entries
        )

        answer = QMessageBox.question(
            self,
            "Перемещение в корзину",
            "Переместить выбранные объекты "
            "в корзину?\n\n" + names,
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        errors = []
        moved = 0

        for entry in entries:
            try:
                self.provider.trash(
                    entry.path
                )
                moved += 1

            except Exception as error:
                errors.append(
                    f"{entry.name}: {error}"
                )

        self.refresh()

        if moved:
            self.status_label.setText(
                f"Перемещено в корзину: {moved}"
            )

        if errors:
            QMessageBox.warning(
                self,
                "Ошибка корзины",
                "\n".join(errors),
            )

    def _delete_selected(self):
        if not isinstance(
            self.provider,
            LocalFolderProvider,
        ):
            return

        entries = self._selected_entries()

        if not entries:
            return

        names = "\n".join(
            f"• {entry.name}"
            for entry in entries
        )

        answer = QMessageBox.warning(
            self,
            "Подтверждение удаления",
            "Удалить выбранные объекты "
            "без возможности восстановления?\n\n"
            + names,
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        errors = []
        deleted_paths = []

        for entry in entries:
            try:
                self.provider.delete(
                    entry.path
                )
                deleted_paths.append(entry.path)

            except Exception as error:
                errors.append(
                    f"{entry.name}: {error}"
                )

        for deleted_path in deleted_paths:
            deleted = PurePosixPath(
                deleted_path
            )

            self._copy_paths = [
                path
                for path in self._copy_paths
                if (
                    PurePosixPath(path) != deleted
                    and deleted
                    not in PurePosixPath(path).parents
                )
            ]

        if not self._copy_paths:
            self._copy_provider = None

        self.refresh()

        if errors:
            QMessageBox.warning(
                self,
                "Ошибка удаления",
                "\n".join(errors),
            )

    def _show_context_menu(self, position):
        index = self.view.indexAt(position)

        if index.isValid():
            selected = (
                self.view.selectionModel()
                .selectedRows()
            )

            if index not in selected:
                self.view.clearSelection()

                self.view.selectionModel().select(
                    index,
                    QItemSelectionModel.SelectionFlag.Select
                    | QItemSelectionModel.SelectionFlag.Rows,
                )

        menu = QMenu(self)

        create_action = menu.addAction(
            "Создать файл"
        )
        copy_action = menu.addAction(
            "Копировать"
        )
        paste_action = menu.addAction(
            "Вставить"
        )
        delete_action = menu.addAction(
            "Удалить"
        )
        rename_action = menu.addAction(
            "Переименовать"
        )
        move_action = menu.addAction(
            "Переместить"
        )
        trash_action = menu.addAction(
            "В корзину"
        )

        menu.addSeparator()

        refresh_action = menu.addAction(
            "Обновить"
        )

        entries = self._selected_entries()
        has_selection = bool(entries)
        only_one = len(entries) == 1

        is_local = isinstance(
            self.provider,
            LocalFolderProvider,
        )

        is_managed = isinstance(
            self.provider,
            (
                LocalFolderProvider,
                CloudProvider,
            ),
        )

        is_global = self._global_search

        create_action.setEnabled(
            is_local and not is_global
        )

        copy_action.setEnabled(
            is_local
            and has_selection
            and not is_global
        )

        paste_action.setEnabled(
            is_local
            and bool(self._copy_paths)
            and not is_global
        )

        delete_action.setEnabled(
            is_local
            and has_selection
            and not is_global
        )

        rename_action.setEnabled(
            is_managed
            and only_one
            and not is_global
        )

        move_action.setEnabled(
            is_managed
            and has_selection
            and not is_global
        )

        trash_action.setEnabled(
            is_managed
            and has_selection
            and not is_global
        )
        menu.setStyleSheet("""
            QMenu {
                background-color: white;
                color: #004394;
                border: 1px solid #004394;
                border-radius: 6px;
                padding: 4px 0;
            }
            QMenu::item {
                padding: 6px 24px;
                background-color: transparent;
            }
            QMenu::item:selected {
                background-color: #E0E7FF;
                color: #004394;
            }
            QMenu::item:disabled {
                color: #AAAAAA;
            }
            QMenu::separator {
                height: 1px;
                background: #D0D7E5;
                margin: 4px 8px;
            }
        """)
        chosen_action = menu.exec(
            self.view.viewport().mapToGlobal(
                position
            )
        )

        if chosen_action == create_action:
            self._create_file()

        elif chosen_action == copy_action:
            self._copy_selected()

        elif chosen_action == paste_action:
            self._paste()

        elif chosen_action == delete_action:
            self._delete_selected()

        elif chosen_action == rename_action:
            self._rename_selected()

        elif chosen_action == move_action:
            self._move_selected()

        elif chosen_action == trash_action:
            self._trash_selected()

        elif chosen_action == refresh_action:
            self.refresh()

    def _drop_items(
        self,
        source_paths,
        target_index,
    ):
        if not isinstance(
            self.provider,
            LocalFolderProvider,
        ):
            return

        if self._global_search or self._search_query:
            return

        if not source_paths:
            return

        target_entry = self.model.data(
            target_index,
            FileListModel.EntryRole,
        )

        if (
            target_entry is None
            or not target_entry.is_dir
        ):
            return

        destination = target_entry.path

        source_paths = list(
            dict.fromkeys(source_paths)
        )

        selected_paths = {
            PurePosixPath(path)
            for path in source_paths
        }

        paths_to_move = []

        for path in source_paths:
            current_path = PurePosixPath(path)

            has_selected_parent = any(
                parent in selected_paths
                for parent in current_path.parents
            )

            if not has_selected_parent:
                paths_to_move.append(path)

        destination_path = PurePosixPath(
            destination
        )

        errors = []
        moved = 0

        for path in paths_to_move:
            source_path = PurePosixPath(path)

            if source_path.parent == destination_path:
                continue

            if (
                source_path == destination_path
                or source_path in destination_path.parents
            ):
                errors.append(
                    f"{source_path.name}: нельзя переместить "
                    "папку в саму себя или внутрь неё."
                )
                continue

            try:
                self.provider.move(
                    path,
                    destination,
                )
                moved += 1

            except Exception as error:
                errors.append(
                    f"{source_path.name}: {error}"
                )

        self.refresh()

        if moved:
            self.status_label.setText(
                f"Перемещено объектов: {moved}"
            )

        if errors:
            QMessageBox.warning(
                self,
                "Ошибка перемещения",
                "\n".join(errors),
            )