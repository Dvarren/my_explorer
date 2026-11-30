from pathlib import PurePosixPath

from PySide6.QtCore import (
    QAbstractListModel,
    QModelIndex,
    Qt,
)

from ..providers.base import FileEntry


class FileListModel(QAbstractListModel):
    NameRole = Qt.ItemDataRole.UserRole + 1
    IsDirRole = Qt.ItemDataRole.UserRole + 2
    EntryRole = Qt.ItemDataRole.UserRole + 3

    def __init__(
        self,
        entries: list[FileEntry] | None = None,
    ):
        super().__init__()

        self._entries = entries or []
        self._show_paths = False
        self._show_providers = False

    def set_entries(self, entries: list[FileEntry]):
        self.beginResetModel()
        self._entries = entries
        self.endResetModel()

    def set_show_paths(
        self,
        enabled: bool,
        show_providers: bool = False,
    ):
        self.beginResetModel()
        self._show_paths = enabled
        self._show_providers = show_providers
        self.endResetModel()

    def rowCount(
        self,
        parent=QModelIndex(),
    ) -> int:
        if parent.isValid():
            return 0

        return len(self._entries)

    def flags(self, index):
        flags = super().flags(index)

        if index.isValid():
            flags |= (
                Qt.ItemFlag.ItemIsSelectable
                | Qt.ItemFlag.ItemIsEnabled
                | Qt.ItemFlag.ItemIsDragEnabled
            )

        return flags

    def data(
        self,
        index: QModelIndex,
        role=Qt.ItemDataRole.DisplayRole,
    ):
        if not index.isValid():
            return None

        if index.row() < 0 or index.row() >= len(self._entries):
            return None

        entry = self._entries[index.row()]

        if role == Qt.ItemDataRole.DisplayRole:
            text = entry.name

            if self._show_paths:
                parent = PurePosixPath(entry.path).parent

                if str(parent) == ".":
                    location = "/"
                else:
                    location = str(parent)

                if self._show_providers:
                    location = (
                        f"[{entry.provider_id}] {location}"
                    )

                text += f"  —  {location}"

            return text

        if role == self.NameRole:
            return entry.name

        if role == self.IsDirRole:
            return entry.is_dir

        if role == self.EntryRole:
            return entry

        return None