from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QMessageBox,
    QComboBox,
)
from PySide6.QtCore import Qt


class TrashDialog(QDialog):
    def __init__(
        self,
        provider,
        parent=None,
        providers=None,
    ):
        super().__init__(parent)

        self.providers = list(providers or [("Моя папка", provider)])
        self.provider = self.providers[0][1]

        self.setWindowTitle("Корзина")
        self.resize(650, 500)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        title = QLabel("Удалённые файлы и папки")
        title.setStyleSheet("""
            QLabel {
                color: #004394;
                font-size: 22px;
                font-weight: bold;
            }
        """)

        layout.addWidget(title)

        if len(self.providers) > 1:
            self.provider_combo = QComboBox()
            self.provider_combo.setStyleSheet(
                "font-size: 15px; padding: 4px;"
            )
            for label, _provider in self.providers:
                self.provider_combo.addItem(label)
            self.provider_combo.currentIndexChanged.connect(
                self._provider_changed
            )
            layout.addWidget(self.provider_combo)
        else:
            self.provider_combo = None

        self.list_widget = QListWidget()
        self.list_widget.setSelectionMode(
            QListWidget.SelectionMode.ExtendedSelection
        )
        self.list_widget.setStyleSheet("""
            QListWidget {
                color: #004394;
                background-color: white;
                border: 2px solid #004394;
                border-radius: 8px;
                padding: 6px;
                font-size: 16px;
            }
        """)

        layout.addWidget(self.list_widget, 1)

        self.status_label = QLabel()
        self.status_label.setStyleSheet(
            "color: #004394; font-size: 14px;"
        )

        layout.addWidget(self.status_label)

        buttons_layout = QHBoxLayout()
        buttons_layout.setSpacing(8)

        self.btn_restore = QPushButton(
            "Восстановить"
        )
        self.btn_delete = QPushButton(
            "Удалить навсегда"
        )
        self.btn_empty = QPushButton(
            "Очистить корзину"
        )
        self.btn_close = QPushButton(
            "Закрыть"
        )

        for button in (
            self.btn_restore,
            self.btn_delete,
            self.btn_empty,
            self.btn_close,
        ):
            button.setMinimumHeight(38)
            button.setStyleSheet("""
                QPushButton {
                    color: #004394;
                    background-color: white;
                    border: 2px solid #004394;
                    border-radius: 6px;
                    padding: 6px 10px;
                    font-weight: bold;
                }

                QPushButton:hover {
                    background-color: #E0E7FF;
                }

                QPushButton:disabled {
                    color: #888888;
                    border-color: #BBBBBB;
                    background-color: #EEEEEE;
                }
            """)

        buttons_layout.addWidget(self.btn_restore)
        buttons_layout.addWidget(self.btn_delete)
        buttons_layout.addWidget(self.btn_empty)
        buttons_layout.addWidget(self.btn_close)

        layout.addLayout(buttons_layout)

        self.btn_restore.clicked.connect(
            self._restore_selected
        )
        self.btn_delete.clicked.connect(
            self._delete_selected
        )
        self.btn_empty.clicked.connect(
            self._empty_trash
        )
        self.btn_close.clicked.connect(
            self.accept
        )

        self.list_widget.itemSelectionChanged.connect(
            self._update_buttons
        )

        self._refresh()

    def _provider_changed(self, index):
        if 0 <= index < len(self.providers):
            self.provider = self.providers[index][1]
            self._refresh()

    def _refresh(self):
        self.list_widget.clear()

        try:
            items = self.provider.list_trash()
        except Exception as error:
            QMessageBox.critical(
                self,
                "Ошибка",
                f"Не удалось прочитать корзину:\n{error}",
            )
            items = []

        for item in items:
            icon = "📁" if item["is_dir"] else "📄"

            original_path = item.get(
                "path",
                "",
            )

            if not original_path:
                original_path = "/"

            text = (
                f"{icon}  {item['name']}  "
                f"—  исходное расположение: "
                f"{original_path}"
            )

            list_item = QListWidgetItem(text)
            list_item.setData(
                Qt.ItemDataRole.UserRole,
                item["id"],
            )
            list_item.setToolTip(text)

            self.list_widget.addItem(list_item)

        self.status_label.setText(
            f"Элементов в корзине: {len(items)}"
        )

        self._update_buttons()

    def _selected_ids(self):
        result = []

        for item in self.list_widget.selectedItems():
            item_id = item.data(
                Qt.ItemDataRole.UserRole
            )

            if item_id:
                result.append(item_id)

        return result

    def _selected_names(self):
        return [
            item.text()
            for item in self.list_widget.selectedItems()
        ]

    def _update_buttons(self):
        has_selection = bool(
            self.list_widget.selectedItems()
        )

        has_items = self.list_widget.count() > 0

        self.btn_restore.setEnabled(
            has_selection
        )
        self.btn_delete.setEnabled(
            has_selection
        )
        self.btn_empty.setEnabled(
            has_items
        )

    def _restore_selected(self):
        item_ids = self._selected_ids()

        if not item_ids:
            return

        errors = []

        for item_id in item_ids:
            try:
                self.provider.restore(item_id)
            except Exception as error:
                errors.append(str(error))

        self._refresh()

        if errors:
            QMessageBox.warning(
                self,
                "Восстановление",
                "\n".join(errors),
            )

    def _delete_selected(self):
        item_ids = self._selected_ids()

        if not item_ids:
            return

        answer = QMessageBox.warning(
            self,
            "Удалить навсегда",
            "Выбранные объекты будут удалены "
            "без возможности восстановления.",
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        errors = []

        for item_id in item_ids:
            try:
                self.provider.permanent_delete(item_id)
            except Exception as error:
                errors.append(str(error))

        self._refresh()

        if errors:
            QMessageBox.warning(
                self,
                "Удаление",
                "\n".join(errors),
            )

    def _empty_trash(self):
        answer = QMessageBox.warning(
            self,
            "Очистить корзину",
            "Все объекты из корзины будут удалены "
            "без возможности восстановления.",
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        try:
            self.provider.empty_trash()
        except Exception as error:
            QMessageBox.critical(
                self,
                "Ошибка",
                str(error),
            )
            return

        self._refresh()
