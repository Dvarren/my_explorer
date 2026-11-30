import re

from PySide6.QtCore import QSize
from PySide6.QtWidgets import (
    QWidget,
    QStyle,
    QStyleOptionViewItem,
    QStyledItemDelegate,
)

from .file_model import FileListModel


FONT_SIZE_PATTERN = re.compile(
    r"(font-size\s*:\s*)(\d+(?:\.\d+)?)(px|pt)",
    re.IGNORECASE,
)


def apply_text_preferences(root: QWidget, config: dict):
    scale = {
        "small": 0.85,
        "normal": 1.0,
        "large": 1.25,
    }.get(config.get("text_size"), 1.0)

    point_size = {
        "small": 10,
        "normal": 12,
        "large": 15,
    }.get(config.get("text_size"), 12)

    widgets = [root, *root.findChildren(QWidget)]

    for widget in widgets:
        # Сохраняем исходный стиль только один раз.
        # Следующее изменение размера снова считается от оригинала.
        if not hasattr(widget, "_preferences_original_style"):
            widget._preferences_original_style = widget.styleSheet()

        original_style = widget._preferences_original_style

        def replace_size(match):
            value = max(
                1,
                round(float(match.group(2)) * scale),
            )
            return (
                f"{match.group(1)}"
                f"{value}{match.group(3)}"
            )

        updated_style = FONT_SIZE_PATTERN.sub(
            replace_size,
            original_style,
        )

        if widget.styleSheet() != updated_style:
            widget.setStyleSheet(updated_style)

        # Используется там, где размер не задан через CSS.
        font = widget.font()
        font.setPointSize(point_size)
        widget.setFont(font)
        widget.updateGeometry()

    root.updateGeometry()
    root.update()


class PreferenceFileDelegate(QStyledItemDelegate):
    """Значки файлов и папок с размером из настроек."""

    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)

        view = self.parent()

        if view is None:
            return

        option.font = view.font()
        option.decorationSize = view.iconSize()

        entry = index.data(FileListModel.EntryRole)

        # Сохраняем значок модели, если он уже есть.
        if option.icon.isNull() and entry is not None:
            standard_icon = (
                QStyle.StandardPixmap.SP_DirIcon
                if entry.is_dir
                else QStyle.StandardPixmap.SP_FileIcon
            )

            option.icon = view.style().standardIcon(
                standard_icon
            )

        if not option.icon.isNull():
            option.features |= (
                QStyleOptionViewItem.ViewItemFeature.HasDecoration
            )

    def sizeHint(self, option, index):
        result = super().sizeHint(option, index)
        view = self.parent()

        if view is None:
            return result

        minimum_height = max(
            view.iconSize().height(),
            view.fontMetrics().height(),
        ) + 12

        return QSize(
            result.width(),
            max(result.height(), minimum_height),
        )