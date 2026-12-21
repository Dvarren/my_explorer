import threading
from pathlib import PurePosixPath

from PySide6.QtWidgets import (
    QApplication,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QLabel,
    QListView,
    QLineEdit,
    QAbstractItemView,
    QMenu,
    QProgressDialog,
)

from PySide6.QtCore import (
    Qt,
    Signal,
    QItemSelectionModel,
    QSize,
)

from PySide6.QtGui import (
    QShortcut,
    QKeySequence,
    QPainter,
    QColor,
)

from .preferences import (
    apply_text_preferences,
    PreferenceFileDelegate,
)

from .file_model import FileListModel
from .trash_dialog import ConfirmDialog, InfoDialog, InputDialog
from ..providers.base import FileEntry
from ..providers.local_folder import LocalFolderProvider
from ..providers.cloud import CloudProvider
from ..providers.transfer import transfer_entries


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

    def __init__(self, parent=None):
        super().__init__(parent)

        self._drag_start_position = None
        self._drag_candidate_paths = []
        self._drag_paths = []
        self._drag_target_index = None
        self._dragging = False

        self.can_drag_items = lambda: False
        self.can_drop_items = lambda paths, target: True

        self.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection
        )

        self.setDragEnabled(False)
        self.setAcceptDrops(False)
        self.viewport().setAcceptDrops(False)
        self.setDropIndicatorShown(False)
        self.setDragDropOverwriteMode(False)
        self.setDragDropMode(
            QAbstractItemView.DragDropMode.NoDragDrop
        )

    def _selected_drag_paths(self):
        paths = []

        for index in self.selectionModel().selectedRows():
            entry = index.data(FileListModel.EntryRole)
            if entry is not None:
                paths.append(entry.path)

        return paths

    def _reset_drag_state(self):
        self._drag_start_position = None
        self._drag_candidate_paths = []
        self._drag_paths = []
        self._drag_target_index = None
        self._dragging = False
        self.viewport().unsetCursor()
        self.viewport().update()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._reset_drag_state()
            self._drag_start_position = event.position().toPoint()
            index = self.indexAt(self._drag_start_position)

            if (
                index.isValid()
                and self.selectionModel().isSelected(index)
            ):
                self._drag_candidate_paths = (
                    self._selected_drag_paths()
                )

        super().mousePressEvent(event)

        if (
            event.button() == Qt.MouseButton.LeftButton
            and self._drag_start_position is not None
            and not self._drag_candidate_paths
        ):
            index = self.indexAt(self._drag_start_position)

            if (
                index.isValid()
                and self.selectionModel().isSelected(index)
            ):
                self._drag_candidate_paths = (
                    self._selected_drag_paths()
                )

    def _update_drag_target(self, position):
        index = self.indexAt(position)
        target_index = None

        if index.isValid():
            entry = self.model().data(
                index,
                FileListModel.EntryRole,
            )

            if (
                entry is not None
                and entry.is_dir
                and self.can_drop_items(self._drag_paths, entry)
            ):
                target_index = index

        changed = target_index != self._drag_target_index
        self._drag_target_index = target_index

        if target_index is not None:
            self.viewport().setCursor(
                Qt.CursorShape.DragMoveCursor
            )
        elif index.isValid():
            self.viewport().setCursor(
                Qt.CursorShape.ForbiddenCursor
            )
        else:
            self.viewport().setCursor(
                Qt.CursorShape.ClosedHandCursor
            )

        if changed:
            self.viewport().update()

    def mouseMoveEvent(self, event):
        if self._dragging:
            if not (
                event.buttons() & Qt.MouseButton.LeftButton
            ):
                self._reset_drag_state()
                return

            event.accept()
            self._update_drag_target(
                event.position().toPoint()
            )
            return

        if (
            self._drag_start_position is not None
            and event.buttons()
            & Qt.MouseButton.LeftButton
        ):
            current_position = event.position().toPoint()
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
                    and self.selectionModel().isSelected(start_index)
                    and self.can_drag_items()
                    and self._drag_candidate_paths
                ):
                    self._dragging = True
                    self._drag_paths = list(
                        self._drag_candidate_paths
                    )
                    self._drag_target_index = None
                    self._update_drag_target(current_position)
                    event.accept()
                    return

        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if not self._dragging:
            self._drag_start_position = None
            self._drag_candidate_paths = []
            super().mouseReleaseEvent(event)
            return

        position = event.position().toPoint()
        target_index = self.indexAt(position)
        paths = list(self._drag_paths)
        valid_drop = False

        if target_index.isValid():
            entry = self.model().data(
                target_index,
                FileListModel.EntryRole,
            )
            valid_drop = (
                entry is not None
                and entry.is_dir
                and self.can_drop_items(paths, entry)
            )

        self._reset_drag_state()
        event.accept()

        if valid_drop:
            self.drop_requested.emit(
                paths,
                target_index,
            )

    def keyPressEvent(self, event):
        if (
            self._dragging
            and event.key() == Qt.Key.Key_Escape
        ):
            self._reset_drag_state()
            event.accept()
            return

        super().keyPressEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)

        if (
            not self._dragging
            or self._drag_target_index is None
            or not self._drag_target_index.isValid()
        ):
            return

        rect = self.visualRect(self._drag_target_index)

        if rect.isEmpty():
            return

        painter = QPainter(self.viewport())
        painter.setRenderHint(
            QPainter.RenderHint.Antialiasing
        )
        painter.setPen(QColor("#2563EB"))
        painter.setBrush(QColor(224, 231, 255, 170))
        painter.drawRoundedRect(
            rect.adjusted(1, 1, -1, -1),
            6,
            6,
        )
        painter.end()


class BrowserScreen(QWidget):
    _search_finished = Signal(object)
    _operation_progress = Signal(object)
    _operation_finished = Signal(object)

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
        self._search_generation = 0
        self._search_cancel_event = None
        self._search_in_progress = False
        self._search_finished.connect(self._on_search_finished)

        self._copy_mode = "copy"
        self._operation_generation = 0
        self._operation_in_progress = False
        self._operation_cancel_event = None
        self._operation_dialog = None
        self._operation_callback = None
        self._operation_progress.connect(
            self._on_operation_progress
        )
        self._operation_finished.connect(
            self._on_operation_finished
        )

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
        self.btn_create_folder = QPushButton("Создать папку")
        self.btn_copy = QPushButton("Копировать")
        self.btn_cut = QPushButton("Вырезать")
        self.btn_paste = QPushButton("Вставить")
        self.btn_delete = QPushButton("Удалить")
        self.btn_rename = QPushButton("Переименовать")
        self.btn_move = QPushButton("Переместить")
        self.btn_trash = QPushButton("В корзину")
        self.btn_refresh = QPushButton("Обновить")

        for button in (
            self.btn_create,
            self.btn_create_folder,
            self.btn_copy,
            self.btn_cut,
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
        self.btn_create_folder.clicked.connect(
            self._create_folder
        )
        self.btn_copy.clicked.connect(
            self._copy_selected
        )
        self.btn_cut.clicked.connect(
            self._cut_selected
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
                (
                    LocalFolderProvider,
                    CloudProvider,
                ),
            )
            and not self._global_search
            and not self._search_query
            and not self._operation_in_progress
        )
        self.view.can_drop_items = self._can_drop_on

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

        self.cut_shortcut = QShortcut(
            QKeySequence("Ctrl+X"),
            self.view,
        )
        self.cut_shortcut.activated.connect(
            self._cut_selected
        )

        self.refresh_shortcut = QShortcut(
            QKeySequence("F5"),
            self.view,
        )
        self.refresh_shortcut.activated.connect(
            self.refresh
        )

        self.select_all_shortcut = QShortcut(
            QKeySequence("Ctrl+A"),
            self.view,
        )
        self.select_all_shortcut.activated.connect(
            self.view.selectAll
        )

        self.new_folder_shortcut = QShortcut(
            QKeySequence("Ctrl+Shift+N"),
            self.view,
        )
        self.new_folder_shortcut.activated.connect(
            self._create_folder
        )

        self.open_shortcut = QShortcut(
            QKeySequence("Return"),
            self.view,
        )
        self.open_shortcut.activated.connect(
            self._open_selected
        )

        self.back_shortcut = QShortcut(
            QKeySequence("Backspace"),
            self.view,
        )
        self.back_shortcut.activated.connect(
            self._go_back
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
        busy = self._operation_in_progress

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
            is_managed
            and not in_global_search
            and not busy
        )

        self.btn_create_folder.setEnabled(
            is_managed
            and not in_global_search
            and not busy
        )

        self.btn_copy.setEnabled(
            is_managed
            and has_selection
            and not in_global_search
            and not busy
        )

        self.btn_cut.setEnabled(
            is_managed
            and has_selection
            and not in_global_search
            and not busy
        )

        self.btn_paste.setEnabled(
            is_managed
            and has_copy
            and not in_global_search
            and not busy
        )

        self.btn_delete.setEnabled(
            is_managed
            and has_selection
            and not in_global_search
            and not busy
        )

        self.btn_rename.setEnabled(
            is_managed
            and only_one
            and not in_global_search
            and not busy
        )

        self.btn_move.setEnabled(
            is_managed
            and has_selection
            and not in_global_search
            and not busy
        )

        self.btn_trash.setEnabled(
            is_managed
            and has_selection
            and not in_global_search
            and not busy
        )

        self.btn_refresh.setEnabled(
            not busy
            and (
                self.provider is not None
                or self._global_search
            )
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
        self._cancel_pending_search()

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

    def replace_provider(self, old_provider, new_provider):
        """Заменяет провайдер после смены настроек, сохраняя место и поиск."""
        changed_current = self.provider is old_provider

        if changed_current:
            self.provider = new_provider

        if self._copy_provider is old_provider:
            self._copy_provider = new_provider

        self._history = [
            (
                new_provider if provider is old_provider else provider,
                path,
            )
            for provider, path in self._history
        ]

        if changed_current:
            self.refresh()
        else:
            self._update_buttons()

    def refresh(self):
        if self._global_search:
            self._run_global_search()
            return

        if self.provider is None:
            self._cancel_pending_search()
            self.model.set_entries([])
            self._update_buttons()
            return

        if self._search_query:
            self._run_search(
                self._search_query
            )
            return

        self._cancel_pending_search()

        if isinstance(self.provider, CloudProvider):
            self.provider.invalidate_cache()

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

            InfoDialog.show(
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
            InfoDialog.show(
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

    def _cancel_pending_search(self):
        self._search_generation += 1
        self._search_in_progress = False

        if self._search_cancel_event is not None:
            self._search_cancel_event.set()
            self._search_cancel_event = None

    def _start_search_worker(self, work):
        self._cancel_pending_search()

        generation = self._search_generation
        cancel_event = threading.Event()
        self._search_cancel_event = cancel_event
        self._search_in_progress = True

        def runner():
            results = None
            error = None

            try:
                results = work(cancel_event)
            except Exception as exc:
                error = str(exc) or type(exc).__name__

            try:
                self._search_finished.emit(
                    (generation, results, error)
                )
            except RuntimeError:
                pass

        threading.Thread(
            target=runner,
            name="myexplorer-search",
            daemon=True,
        ).start()

    def _run_search(self, query: str):
        if self.provider is None:
            return

        query = query.strip()

        if not query:
            self._cancel_pending_search()
            self._search_query = ""
            self.model.set_show_paths(False)
            self.refresh()
            return

        self._global_search = False
        self._search_query = query
        self.model.set_show_paths(True)
        self.model.set_entries([])
        self._update_path_edit()
        self.path_edit.setText(
            self.path_edit.text() + " — идёт поиск…"
        )
        self.status_label.setText("Идёт поиск…")
        self._update_buttons()

        provider = self.provider
        start_path = self.current_path

        def work(cancel_event):
            return provider.search(
                query,
                start_path,
                cancel_event=cancel_event,
            )

        self._start_search_worker(work)

    def _on_search_finished(self, payload):
        generation, results, error = payload

        if generation != self._search_generation:
            return

        self._search_in_progress = False
        self._search_cancel_event = None

        if self._global_search:
            if error is not None:
                self.model.set_entries([])
                self._update_path_edit()
                self.status_label.setText(
                    f"Ошибка поиска: {error}"
                )
                self._update_buttons()
                InfoDialog.show(
                    self,
                    "Ошибка поиска",
                    f"Не удалось выполнить поиск:\n{error}",
                )
                return

            all_results, errors = results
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
            return

        if error is not None:
            self.model.set_entries([])
            self._update_path_edit()
            self.status_label.setText("Ошибка поиска")
            self._update_buttons()
            InfoDialog.show(
                self,
                "Ошибка поиска",
                f"Не удалось выполнить поиск:\n{error}",
            )
            return

        self.model.set_entries(results)
        self._update_path_edit()
        self.path_edit.setText(
            self.path_edit.text()
            + f" — найдено: {len(results)}"
        )
        self.status_label.setText(
            f"Найдено: {len(results)}"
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

        query = self._global_query
        enabled_sources = self.main_window.config.get(
            "search_sources",
            {},
        )
        selected_providers = [
            (provider_id, provider)
            for provider_id, provider in self.main_window.providers.items()
            if enabled_sources.get(provider_id, True)
        ]

        self.model.set_show_paths(
            True,
            show_providers=True,
        )
        self.model.set_entries([])
        self._update_path_edit()
        self.status_label.setText(
            "Идёт поиск по всем разделам…"
        )
        self._update_buttons()

        def work(cancel_event):
            all_results = []
            errors = []

            for _provider_id, provider in selected_providers:
                if cancel_event.is_set():
                    return [], []

                try:
                    results = provider.search(
                        query,
                        "",
                        cancel_event=cancel_event,
                    )
                except Exception as error:
                    errors.append(
                        f"{provider.display_name}: {error}"
                    )
                    continue

                if cancel_event.is_set():
                    return [], []

                all_results.extend(results)

            all_results.sort(
                key=lambda entry: (
                    entry.provider_id,
                    not entry.is_dir,
                    entry.path.casefold(),
                )
            )

            return all_results, errors

        self._start_search_worker(work)

    def _start_operation(self, title, label, work, on_finished):
        if self._operation_in_progress:
            InfoDialog.show(
                self,
                "Подождите",
                "Другая операция ещё выполняется.",
            )
            return False

        self._cancel_pending_search()
        self._operation_generation += 1
        generation = self._operation_generation
        cancel_event = threading.Event()
        self._operation_cancel_event = cancel_event
        self._operation_in_progress = True
        self._operation_callback = on_finished

        dialog = QProgressDialog(label, "Отменить", 0, 0, self)
        dialog.setWindowTitle(title)
        dialog.setWindowModality(Qt.WindowModality.WindowModal)
        dialog.setMinimumDuration(0)
        dialog.setAutoClose(False)
        dialog.setAutoReset(False)
        dialog.setValue(0)
        dialog.canceled.connect(cancel_event.set)
        self._operation_dialog = dialog
        self._update_buttons()
        dialog.show()

        def report(done, total, text):
            self._operation_progress.emit(
                (generation, done, total, text)
            )

        def runner():
            result = None
            error = None

            try:
                result = work(cancel_event, report)
            except Exception as exc:
                error = str(exc) or type(exc).__name__

            try:
                self._operation_finished.emit(
                    (generation, result, error)
                )
            except RuntimeError:
                pass

        threading.Thread(
            target=runner,
            name="myexplorer-file-operation",
            daemon=True,
        ).start()
        return True

    def _on_operation_progress(self, payload):
        generation, done, total, text = payload
        dialog = self._operation_dialog

        if (
            generation != self._operation_generation
            or dialog is None
        ):
            return

        if text:
            dialog.setLabelText(text)

        if total and total > 0:
            value = int(
                max(0, min(done, total)) * 1000 / total
            )
            dialog.setRange(0, 1000)
            dialog.setValue(value)
        else:
            dialog.setRange(0, 0)

    def _on_operation_finished(self, payload):
        generation, result, error = payload

        if generation != self._operation_generation:
            return

        dialog = self._operation_dialog
        self._operation_dialog = None
        self._operation_in_progress = False
        self._operation_cancel_event = None
        callback = self._operation_callback
        self._operation_callback = None

        if dialog is not None:
            dialog.close()
            dialog.deleteLater()

        if error is not None:
            self._update_buttons()
            InfoDialog.show(
                self,
                "Ошибка операции",
                f"Не удалось выполнить операцию:\n{error}",
            )
            if self.provider is not None or self._global_search:
                self.refresh()
            return

        if callback is not None:
            callback(result)

        self._update_buttons()

    def _start_entry_operation(
        self,
        title: str,
        label: str,
        entries,
        action,
        on_finished,
    ):
        items = [
            (entry.name, entry.path)
            for entry in entries
        ]

        def work(cancel_event, report):
            total = len(items)
            report(0, total, label)
            result = {
                "completed": [],
                "errors": [],
                "cancelled": False,
            }

            for index, (name, path) in enumerate(items):
                if cancel_event.is_set():
                    result["cancelled"] = True
                    break

                try:
                    value = action(path)
                except Exception as exc:
                    result["errors"].append(
                        f"{name}: {exc}"
                    )
                else:
                    result["completed"].append(
                        {
                            "name": name,
                            "path": path,
                            "value": value,
                        }
                    )

                report(
                    index + 1,
                    total,
                    f"{label}: {name}",
                )

            return result

        return self._start_operation(
            title,
            label,
            work,
            on_finished,
        )

    def _on_double_click(self, index):
        if not index.isValid():
            return

        entry = self.model.data(
            index,
            FileListModel.EntryRole,
        )

        if entry is None:
            return

        self._open_entry(entry)

    def _open_selected(self):
        entries = self._selected_entries()

        if entries:
            self._open_entry(entries[0])

    def _open_entry(self, entry):
        if self._global_search:
            provider = self.main_window.providers.get(
                entry.provider_id
            )

            if provider is None:
                return
        else:
            provider = self.provider

        if entry.is_dir:
            self._navigate_to(
                provider,
                entry.path,
            )
            return

        try:
            provider.open_file(entry.path)

        except Exception as error:
            InfoDialog.show(
                self,
                "Ошибка",
                f"Не удалось открыть файл:\n{error}",
            )

    def _create_file(self):
        if not isinstance(
            self.provider,
            (
                LocalFolderProvider,
                CloudProvider,
            ),
        ):
            return

        name, accepted = InputDialog.get_text(
            self,
            "Создать файл",
            "Имя файла с расширением:",
            "Новый файл.txt",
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
            InfoDialog.show(
                self,
                "Файл уже существует",
                "Файл или папка с таким именем "
                "уже существует.",
            )
            return

        except Exception as error:
            InfoDialog.show(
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

    def _create_folder(self):
        if not isinstance(
            self.provider,
            (
                LocalFolderProvider,
                CloudProvider,
            ),
        ):
            return

        name, accepted = InputDialog.get_text(
            self,
            "Создать папку",
            "Имя папки:",
            "Новая папка",
        )

        if not accepted:
            return

        name = name.strip()

        if not name:
            return

        try:
            self.provider.create_folder(
                self.current_path,
                name,
            )

        except FileExistsError:
            InfoDialog.show(
                self,
                "Папка уже существует",
                "Файл или папка с таким именем "
                "уже существует.",
            )
            return

        except Exception as error:
            InfoDialog.show(
                self,
                "Ошибка",
                f"Не удалось создать папку:\n{error}",
            )
            return

        self._set_search_text("")
        self._search_query = ""
        self.refresh()

        self.status_label.setText(
            f"Создана папка: {name}"
        )

    def _copy_selected(self):
        self._set_clipboard("copy")

    def _cut_selected(self):
        self._set_clipboard("move")

    def _set_clipboard(self, mode: str):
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

        self._copy_provider = self.provider
        self._copy_paths = [
            entry.path
            for entry in entries
        ]
        self._copy_mode = mode

        if mode == "move":
            self.status_label.setText(
                f"Выбрано объектов для перемещения: "
                f"{len(entries)}. Перейдите в папку "
                "назначения и нажмите «Вставить»."
            )
        else:
            self.status_label.setText(
                f"Выбрано объектов для копирования: "
                f"{len(entries)}. Перейдите в папку "
                "назначения и нажмите «Вставить»."
            )

        self._update_buttons()

    def _paste(self):
        if self._operation_in_progress:
            return

        destination_provider = self.provider

        if not isinstance(
            destination_provider,
            (
                LocalFolderProvider,
                CloudProvider,
            ),
        ):
            return

        source_provider = self._copy_provider

        if (
            not isinstance(
                source_provider,
                (
                    LocalFolderProvider,
                    CloudProvider,
                ),
            )
            or not self._copy_paths
        ):
            return

        source_paths = list(self._copy_paths)
        destination_dir = self.current_path
        move = self._copy_mode == "move"
        title = "Перемещение" if move else "Копирование"
        label = "Перемещение…" if move else "Копирование…"

        def work(cancel_event, report):
            return transfer_entries(
                source_provider,
                source_paths,
                destination_provider,
                destination_dir,
                move=move,
                progress=report,
                cancel_event=cancel_event,
            )

        def finish(result):
            completed = result.get("completed", [])
            errors = result.get("errors", [])
            cancelled = bool(result.get("cancelled"))
            count = len(completed)

            if move and completed:
                self._copy_provider = None
                self._copy_paths = []
                self._copy_mode = "copy"

            self._set_search_text("")
            self._search_query = ""
            self.refresh()

            if cancelled:
                self.status_label.setText(
                    "Операция отменена. "
                    f"Обработано объектов: {count}"
                )
            elif move:
                self.status_label.setText(
                    f"Перемещено объектов: {count}"
                )
            else:
                self.status_label.setText(
                    f"Скопировано объектов: {count}"
                )

            if errors:
                InfoDialog.show(
                    self,
                    (
                        "Ошибка перемещения"
                        if move
                        else "Ошибка копирования"
                    ),
                    "\n".join(errors),
                )

            self._update_buttons()

        self._start_operation(title, label, work, finish)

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
            InfoDialog.show(
                self,
                "Переименование",
                "Выберите только один объект.",
            )
            return

        entry = entries[0]

        name, accepted = InputDialog.get_text(
            self,
            "Переименовать",
            "Новое имя:",
            entry.name,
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
            InfoDialog.show(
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

        destination, accepted = InputDialog.get_text(
            self,
            "Переместить",
            "Путь папки назначения "
            "относительно корня:",
            self.current_path,
        )

        if not accepted:
            return

        destination = destination.strip()
        provider = self.provider

        def action(path):
            return provider.move(path, destination)

        def finish(result):
            completed = result.get("completed", [])
            errors = result.get("errors", [])
            cancelled = bool(result.get("cancelled"))
            count = len(completed)

            self.refresh()

            if cancelled:
                self.status_label.setText(
                    "Перемещение отменено. "
                    f"Обработано объектов: {count}"
                )
            elif count or not errors:
                self.status_label.setText(
                    f"Перемещено объектов: {count}"
                )

            if errors:
                InfoDialog.show(
                    self,
                    "Ошибка перемещения",
                    "\n".join(errors),
                )

            self._update_buttons()

        self._start_entry_operation(
            "Перемещение",
            "Перемещение",
            entries,
            action,
            finish,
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

        if not ConfirmDialog.ask(
            self,
            "Перемещение в корзину",
            "Переместить выбранные объекты "
            "в корзину?\n\n" + names,
        ):
            return

        provider = self.provider

        def action(path):
            return provider.trash(path)

        def finish(result):
            completed = result.get("completed", [])
            errors = result.get("errors", [])
            cancelled = bool(result.get("cancelled"))
            count = len(completed)

            self.refresh()

            if cancelled:
                self.status_label.setText(
                    "Операция отменена. "
                    f"В корзину перемещено: {count}"
                )
            elif count or not errors:
                self.status_label.setText(
                    f"Перемещено в корзину: {count}"
                )

            if errors:
                InfoDialog.show(
                    self,
                    "Ошибка корзины",
                    "\n".join(errors),
                )

            self._update_buttons()

        self._start_entry_operation(
            "Перемещение в корзину",
            "Перемещение в корзину",
            entries,
            action,
            finish,
        )

    def _delete_selected(self):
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

        if not ConfirmDialog.ask(
            self,
            "Подтверждение удаления",
            "Удалить выбранные объекты "
            "без возможности восстановления?\n\n"
            + names,
        ):
            return

        provider = self.provider

        def action(path):
            return provider.delete(path)

        def finish(result):
            completed = result.get("completed", [])
            errors = result.get("errors", [])
            cancelled = bool(result.get("cancelled"))
            count = len(completed)

            if self._copy_provider is provider:
                for item in completed:
                    deleted = PurePosixPath(item["path"])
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
                    self._copy_mode = "copy"

            self.refresh()

            if cancelled:
                self.status_label.setText(
                    "Удаление отменено. "
                    f"Удалено объектов: {count}"
                )
            elif count or not errors:
                self.status_label.setText(
                    f"Удалено объектов: {count}"
                )

            if errors:
                InfoDialog.show(
                    self,
                    "Ошибка удаления",
                    "\n".join(errors),
                )

            self._update_buttons()

        self._start_entry_operation(
            "Удаление",
            "Удаление",
            entries,
            action,
            finish,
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

        create_folder_action = menu.addAction(
            "Создать папку"
        )
        create_action = menu.addAction(
            "Создать файл"
        )
        copy_action = menu.addAction(
            "Копировать"
        )
        cut_action = menu.addAction(
            "Вырезать"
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

        is_managed = isinstance(
            self.provider,
            (
                LocalFolderProvider,
                CloudProvider,
            ),
        )

        is_global = self._global_search
        busy = self._operation_in_progress

        create_folder_action.setEnabled(
            is_managed and not is_global and not busy
        )

        create_action.setEnabled(
            is_managed and not is_global and not busy
        )

        copy_action.setEnabled(
            is_managed
            and has_selection
            and not is_global
            and not busy
        )

        cut_action.setEnabled(
            is_managed
            and has_selection
            and not is_global
            and not busy
        )

        paste_action.setEnabled(
            is_managed
            and bool(self._copy_paths)
            and not is_global
            and not busy
        )

        delete_action.setEnabled(
            is_managed
            and has_selection
            and not is_global
            and not busy
        )

        rename_action.setEnabled(
            is_managed
            and only_one
            and not is_global
            and not busy
        )

        move_action.setEnabled(
            is_managed
            and has_selection
            and not is_global
            and not busy
        )

        trash_action.setEnabled(
            is_managed
            and has_selection
            and not is_global
            and not busy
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

        if chosen_action == create_folder_action:
            self._create_folder()

        elif chosen_action == create_action:
            self._create_file()

        elif chosen_action == copy_action:
            self._copy_selected()

        elif chosen_action == cut_action:
            self._cut_selected()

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

    def _can_drop_on(self, source_paths, target_entry):
        if (
            self._operation_in_progress
            or self._global_search
            or self._search_query
        ):
            return False

        if not isinstance(
            self.provider,
            (
                LocalFolderProvider,
                CloudProvider,
            ),
        ):
            return False

        if target_entry is None or not target_entry.is_dir:
            return False

        destination = PurePosixPath(target_entry.path)
        can_move = False

        for path in source_paths or []:
            source = PurePosixPath(path)

            if (
                source == destination
                or source in destination.parents
            ):
                return False

            if source.parent != destination:
                can_move = True

        return can_move

    def _drop_items(
        self,
        source_paths,
        target_index,
    ):
        provider = self.provider

        if not isinstance(
            provider,
            (
                LocalFolderProvider,
                CloudProvider,
            ),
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
            or not self._can_drop_on(
                source_paths,
                target_entry,
            )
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
        destination_path = PurePosixPath(destination)
        errors = []
        paths_to_move = []

        for path in source_paths:
            current_path = PurePosixPath(path)

            has_selected_parent = any(
                parent in selected_paths
                for parent in current_path.parents
            )

            if has_selected_parent:
                continue

            if current_path.parent == destination_path:
                continue

            if (
                current_path == destination_path
                or current_path in destination_path.parents
            ):
                errors.append(
                    f"{current_path.name}: нельзя переместить "
                    "папку в саму себя или внутрь неё."
                )
                continue

            paths_to_move.append(path)

        if not paths_to_move:
            if errors:
                InfoDialog.show(
                    self,
                    "Ошибка перемещения",
                    "\n".join(errors),
                )
            return

        entries = [
            FileEntry(
                provider_id=provider.id,
                path=path,
                name=PurePosixPath(path).name,
                is_dir=False,
            )
            for path in paths_to_move
        ]

        def action(path):
            return provider.move(
                path,
                destination,
            )

        def finish(result):
            completed = result.get("completed", [])
            all_errors = list(errors) + list(
                result.get("errors", [])
            )
            cancelled = bool(result.get("cancelled"))
            count = len(completed)

            self.refresh()

            if cancelled:
                self.status_label.setText(
                    "Перемещение отменено. "
                    f"Обработано объектов: {count}"
                )
            elif count or not all_errors:
                self.status_label.setText(
                    f"Перемещено объектов: {count}"
                )

            if all_errors:
                InfoDialog.show(
                    self,
                    "Ошибка перемещения",
                    "\n".join(all_errors),
                )

            self._update_buttons()

        self._start_entry_operation(
            "Перемещение",
            "Перемещение",
            entries,
            action,
            finish,
        )
