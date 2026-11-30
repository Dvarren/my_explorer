from pathlib import Path
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QVBoxLayout, QComboBox, QCheckBox, QFormLayout, QGroupBox)

class SettingsDialog(QDialog):
    def __init__(self, local_folder: str, config=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Настройки")
        self.resize(560, 430)
        config = config or {}
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Папка для раздела «Моя папка»:"))
        row = QHBoxLayout()
        self.folder_edit = QLineEdit(local_folder)
        browse = QPushButton("Обзор…"); browse.clicked.connect(self._browse)
        row.addWidget(self.folder_edit, 1); row.addWidget(browse); layout.addLayout(row)
        form = QFormLayout()
        self.text_combo = QComboBox(); self.text_combo.addItem("Маленький", "small"); self.text_combo.addItem("Обычный", "normal"); self.text_combo.addItem("Крупный", "large")
        self.icon_combo = QComboBox(); self.icon_combo.addItem("Мелкие", "small"); self.icon_combo.addItem("Средние", "medium"); self.icon_combo.addItem("Крупные", "large")
        self.view_combo = QComboBox(); self.view_combo.addItem("Список", "list"); self.view_combo.addItem("Таблица", "table"); self.view_combo.addItem("Плитка", "tile")
        self._select(self.text_combo, config.get("text_size", "normal")); self._select(self.icon_combo, config.get("icon_size", "medium")); self._select(self.view_combo, config.get("view_mode", "list"))
        form.addRow("Размер текста:", self.text_combo); form.addRow("Размер значков:", self.icon_combo); form.addRow("Вид файлов:", self.view_combo)
        layout.addLayout(form)
        self.logo_check = QCheckBox("Показывать логотип на главном экране")
        self.logo_check.setChecked(bool(config.get("show_logo", True))); layout.addWidget(self.logo_check)
        group = QGroupBox("Искать с главного экрана в:"); source_layout = QVBoxLayout(group)
        sources = config.get("search_sources", {})
        self.source_checks = {}
        for key, label in (("bundled", "Приложение"), ("local", "Моя папка"), ("cloud", "Облако")):
            check = QCheckBox(label); check.setChecked(bool(sources.get(key, True))); self.source_checks[key] = check; source_layout.addWidget(check)
        layout.addWidget(group)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Сохранить"); buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Отмена")
        buttons.accepted.connect(self.accept); buttons.rejected.connect(self.reject); layout.addWidget(buttons)
    @staticmethod
    def _select(combo, value):
        index = combo.findData(value)
        combo.setCurrentIndex(index if index >= 0 else 0)
    def _browse(self):
        folder = QFileDialog.getExistingDirectory(self, "Выберите локальную папку", self.folder_edit.text().strip() or str(Path.home()))
        if folder: self.folder_edit.setText(folder)
    def accept(self):
        value = self.folder_edit.text().strip(); folder = Path(value).expanduser()
        if not value or not folder.is_dir():
            QMessageBox.warning(self, "Настройки", "Указанная локальная папка не существует."); return
        self.result_folder = str(folder.resolve())
        self.result_config = {
            "local_folder": self.result_folder, "text_size": self.text_combo.currentData(),
            "icon_size": self.icon_combo.currentData(), "view_mode": self.view_combo.currentData(),
            "show_logo": self.logo_check.isChecked(),
            "search_sources": {key: check.isChecked() for key, check in self.source_checks.items()},
        }
        super().accept()
