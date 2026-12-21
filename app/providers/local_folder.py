import os
import stat
import shutil
import json
import uuid
import subprocess
from pathlib import Path

from .base import StorageProvider, FileEntry


class LocalFolderProvider(StorageProvider):
    id = "local"
    display_name = "Моя папка"

    TRASH_DIR_NAME = ".myexplorer-trash"

    def __init__(self, root_path: str):
        self.root = Path(root_path).expanduser().resolve()

        if not self.root.is_dir():
            raise NotADirectoryError(
                f"Локальная папка не существует: {self.root}"
            )

        self.root_label = self.root.name or str(self.root)

    @staticmethod
    def _is_link(path: Path) -> bool:
        # Path.is_junction() появился только в Python 3.12. На Windows 10
        # часто стоит более старый Python, поэтому определяем junction
        # самостоятельно по атрибутам reparse-точки.
        try:
            if path.is_symlink():
                return True

            is_junction = getattr(path, "is_junction", None)

            if callable(is_junction) and is_junction():
                return True

            info = path.lstat()
        except OSError:
            return False

        attributes = getattr(info, "st_file_attributes", 0)
        reparse_tag = getattr(info, "st_reparse_tag", 0)

        return bool(
            attributes
            & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
            and reparse_tag
            == getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003)
        )

    def _path(self, rel_path: str = "") -> Path:
        relative = Path(rel_path)

        if relative.is_absolute() or relative.drive:
            raise ValueError(
                "Ожидается относительный путь."
            )

        if ".." in relative.parts:
            raise ValueError(
                "Переход за пределы выбранной папки запрещён."
            )

        candidate = self.root / relative
        current = self.root

        for part in relative.parts:
            current = current / part

            if self._is_link(current):
                raise ValueError(
                    "Операции с символическими ссылками "
                    "и junction-папками не поддерживаются."
                )

        resolved = candidate.resolve()

        if not resolved.is_relative_to(self.root):
            raise ValueError(
                "Путь находится за пределами выбранной папки."
            )

        return resolved

    def _trash_directory(self) -> Path:
        return self.root / self.TRASH_DIR_NAME

    @staticmethod
    def _validate_name(name: str) -> str:
        name = name.strip()

        if not name or name in {".", ".."}:
            raise ValueError(
                "Введите корректное имя файла."
            )

        if any(
            char in name
            for char in '<>:"/\\|?*'
        ):
            raise ValueError(
                'Имя не должно содержать символы: '
                '< > : " / \\ | ? *'
            )

        if any(ord(char) < 32 for char in name):
            raise ValueError(
                "Имя не должно содержать управляющие символы."
            )

        if name.endswith((".", " ")):
            raise ValueError(
                "Имя не должно заканчиваться точкой или пробелом."
            )

        stem = name.split(".", 1)[0].upper()

        reserved = {
            "CON",
            "PRN",
            "AUX",
            "NUL",
        }

        reserved.update(
            f"COM{i}"
            for i in range(1, 10)
        )

        reserved.update(
            f"LPT{i}"
            for i in range(1, 10)
        )

        if stem in reserved:
            raise ValueError(
                "Это имя зарезервировано системой. "
                "Выберите другое."
            )

        return name

    def list_dir(
        self,
        rel_path: str = "",
    ) -> list[FileEntry]:
        base = self._path(rel_path)

        if not base.is_dir():
            raise NotADirectoryError(
                "Выбранная папка не существует."
            )

        children = []

        for child in base.iterdir():
            if (
                base == self.root
                and child.name == self.TRASH_DIR_NAME
            ):
                continue

            try:
                is_dir = child.is_dir()
            except OSError:
                is_dir = False

            children.append(
                (
                    child,
                    is_dir,
                    is_dir and self._is_link(child),
                )
            )

        children.sort(
            key=lambda item: (
                not item[1],
                item[0].name.casefold(),
            )
        )

        return [
            FileEntry(
                provider_id=self.id,
                path=child.relative_to(
                    self.root
                ).as_posix(),
                name=child.name,
                is_dir=is_dir,
                is_link=is_link,
            )
            for child, is_dir, is_link in children
        ]

    @staticmethod
    def _find_python_launcher() -> list[str] | None:
        candidates = [
            ["py", "-3"],
            ["py"],
            ["python"],
            ["python3"],
        ]
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

        for cmd in candidates:
            try:
                result = subprocess.run(
                    cmd + ["--version"],
                    capture_output=True,
                    timeout=5,
                    creationflags=creationflags,
                )
                if result.returncode == 0:
                    return cmd
            except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
                continue

        return None

    def _run_python_script(self, path: Path) -> None:
        launcher = self._find_python_launcher()

        if launcher is None:
            raise RuntimeError(
                "Python не найден в системе. "
                "Установите Python 3 или добавьте его в PATH."
            )

        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

        subprocess.Popen(
            launcher + [str(path)],
            cwd=str(path.parent),          
            creationflags=creationflags,
        )

    def open_file(self, rel_path: str):
        full_path = self._path(rel_path)

        if not full_path.is_file():
            raise FileNotFoundError("Файл не найден.")

        suffix = full_path.suffix.lower()

        if suffix == ".py":
            self._run_python_script(full_path)
            return

        if suffix == ".exe":
            subprocess.Popen(
                [str(full_path)],
                cwd=str(full_path.parent),
            )
            return

        os.startfile(str(full_path))

    def create_file(
        self,
        rel_dir: str,
        name: str,
    ):
        name = self._validate_name(name)
        folder = self._path(rel_dir)

        if not folder.is_dir():
            raise NotADirectoryError(
                "Папка для создания файла не существует."
            )

        target = folder / name

        with target.open("xb"):
            pass

    def create_folder(
        self,
        rel_dir: str,
        name: str,
    ):
        name = self._validate_name(name)
        folder = self._path(rel_dir)

        if not folder.is_dir():
            raise NotADirectoryError(
                "Папка для создания не существует."
            )

        target = folder / name

        if os.path.lexists(target):
            raise FileExistsError(
                "Объект с таким именем уже существует."
            )

        target.mkdir()
        return name

    def delete(self, rel_path: str):
        target = self._path(rel_path)

        if target == self.root:
            raise ValueError(
                "Удаление корня локального раздела запрещено."
            )

        if target == self._trash_directory():
            raise ValueError(
                "Удаление служебной папки запрещено."
            )

        if target.is_dir():
            shutil.rmtree(target)
        elif target.is_file():
            target.unlink()
        else:
            raise FileNotFoundError(
                "Выбранный объект не найден."
            )

    @classmethod
    def _check_copy_source(cls, source: Path):
        if cls._is_link(source):
            raise ValueError(
                "Копирование ссылок не поддерживается."
            )

        if not source.is_dir():
            if not source.is_file():
                raise ValueError(
                    "Можно копировать только обычные "
                    "файлы и папки."
                )

            return

        def raise_walk_error(error):
            raise error

        for folder, directories, files in os.walk(
            source,
            followlinks=False,
            onerror=raise_walk_error,
        ):
            for name in directories + files:
                child = Path(folder) / name

                if cls._is_link(child):
                    raise ValueError(
                        "Внутри копируемой папки обнаружена "
                        "ссылка или junction:\n"
                        f"{child}\n\n"
                        "Копирование такой папки "
                        "не поддерживается."
                    )

                if (
                    not child.is_dir()
                    and not child.is_file()
                ):
                    raise ValueError(
                        f"Неподдерживаемый объект:\n{child}"
                    )

    @staticmethod
    def _free_target(
        folder: Path,
        source: Path,
    ) -> Path:
        target = folder / source.name

        if not os.path.lexists(target):
            return target

        if source.is_dir():
            stem = source.name
            suffix = ""
        else:
            stem = source.stem
            suffix = source.suffix

        number = 1

        while True:
            label = (
                " — копия"
                if number == 1
                else f" — копия {number}"
            )

            target = folder / (
                f"{stem}{label}{suffix}"
            )

            if not os.path.lexists(target):
                return target

            number += 1

    @staticmethod
    def _free_name(
        folder: Path,
        name: str,
        is_dir: bool = False,
        label: str = " — копия",
    ) -> Path:
        target = folder / name

        if not os.path.lexists(target):
            return target

        source_path = Path(name)

        if is_dir or not source_path.suffix:
            stem = name
            suffix = ""
        else:
            stem = source_path.stem
            suffix = source_path.suffix

        number = 1

        while True:
            marker = (
                label
                if number == 1
                else f"{label} {number}"
            )

            target = folder / (
                f"{stem}{marker}{suffix}"
            )

            if not os.path.lexists(target):
                return target

            number += 1

    def copy_to(
        self,
        rel_path: str,
        destination_provider: "LocalFolderProvider",
        rel_dir: str = "",
    ) -> str:
        source = self._path(rel_path)
        destination = destination_provider._path(rel_dir)

        if source == self.root:
            raise ValueError(
                "Копирование корня локального раздела "
                "запрещено."
            )

        if not source.exists():
            raise FileNotFoundError(
                "Исходный файл или папка больше "
                "не существует."
            )

        if not destination.is_dir():
            raise NotADirectoryError(
                "Папка назначения не существует."
            )

        if (
            source.is_dir()
            and destination.is_relative_to(source)
        ):
            raise ValueError(
                "Нельзя вставить папку внутрь неё самой "
                "или в одну из её вложенных папок."
            )

        self._check_copy_source(source)
        target = self._free_target(
            destination,
            source,
        )

        if source.is_dir():
            shutil.copytree(source, target)
        else:
            with source.open("rb") as src:
                with target.open("xb") as dst:
                    shutil.copyfileobj(src, dst)

            shutil.copystat(source, target)

        return target.name

    def rename(
        self,
        rel_path: str,
        new_name: str,
    ) -> str:
        source = self._path(rel_path)

        if source == self.root:
            raise ValueError(
                "Переименование корня локального "
                "раздела запрещено."
            )

        if not source.exists():
            raise FileNotFoundError(
                "Объект не найден."
            )

        new_name = self._validate_name(new_name)
        target = source.parent / new_name

        if target.exists() or os.path.lexists(target):
            same_file = False

            try:
                same_file = (
                    target.exists()
                    and os.path.samefile(source, target)
                )
            except OSError:
                same_file = False

            if not same_file:
                raise FileExistsError(
                    "Объект с таким именем уже существует."
                )

            if source.name == new_name:
                return new_name

            # Windows не даёт сменить только регистр имени, пока существует
            # старое имя. Переименовываем в два шага через временное имя.
            temporary = source.with_name(
                f".myexplorer-rename-{uuid.uuid4().hex}"
            )

            while os.path.lexists(temporary):
                temporary = source.with_name(
                    f".myexplorer-rename-{uuid.uuid4().hex}"
                )

            source.rename(temporary)

            try:
                temporary.rename(target)
            except OSError:
                if (
                    os.path.lexists(temporary)
                    and not os.path.lexists(source)
                ):
                    temporary.rename(source)
                raise

            return new_name

        source.rename(target)

        return new_name

    def move(
        self,
        rel_path: str,
        destination_rel_dir: str = "",
    ) -> str:
        source = self._path(rel_path)
        destination = self._path(
            destination_rel_dir
        )

        if source == self.root:
            raise ValueError(
                "Перемещение корня локального "
                "раздела запрещено."
            )

        if source == self._trash_directory():
            raise ValueError(
                "Перемещение служебной папки запрещено."
            )

        if not source.exists():
            raise FileNotFoundError(
                "Исходный объект не найден."
            )

        if not destination.is_dir():
            raise NotADirectoryError(
                "Папка назначения не существует."
            )

        if (
            source.is_dir()
            and destination.is_relative_to(source)
        ):
            raise ValueError(
                "Нельзя переместить папку внутрь неё самой."
            )

        if destination == source.parent:
            return source.name

        target = self._free_target(
            destination,
            source,
        )

        shutil.move(
            str(source),
            str(target),
        )

        return target.name

    def _trash_paths(self):
        trash = self._trash_directory()
        trash.mkdir(exist_ok=True)

        return (
            trash,
            trash / "index.json",
        )

    @staticmethod
    def _read_index(index_path: Path) -> dict:
        if not index_path.exists():
            return {}

        try:
            data = json.loads(
                index_path.read_text(
                    encoding="utf-8"
                )
            )

            return data if isinstance(
                data,
                dict,
            ) else {}

        except (
            OSError,
            ValueError,
            TypeError,
        ):
            return {}

    @staticmethod
    def _write_index(
        index_path: Path,
        index: dict,
    ):
        index_path.write_text(
            json.dumps(
                index,
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

    def trash(self, rel_path: str) -> str:
        source = self._path(rel_path)
        trash = self._trash_directory()

        if source == self.root:
            raise ValueError(
                "Удаление корня локального "
                "раздела запрещено."
            )

        if source == trash or trash in source.parents:
            raise ValueError(
                "Нельзя переместить служебные данные "
                "в корзину."
            )

        if not source.exists():
            raise FileNotFoundError(
                "Объект не найден."
            )

        trash, index_path = self._trash_paths()

        item_id = uuid.uuid4().hex
        target = trash / (
            f"{item_id}_{source.name}"
        )

        shutil.move(
            str(source),
            str(target),
        )

        index = self._read_index(index_path)

        index[item_id] = {
            "name": source.name,
            "path": source.relative_to(
                self.root
            ).as_posix(),
            "is_dir": target.is_dir(),
        }

        self._write_index(
            index_path,
            index,
        )

        return item_id

    def list_trash(self) -> list[dict]:
        trash, index_path = self._trash_paths()
        index = self._read_index(index_path)

        result = []

        for item_id, info in index.items():
            if not isinstance(info, dict):
                continue

            matches = list(
                trash.glob(f"{item_id}_*")
            )

            if not matches:
                continue

            name = info.get(
                "name",
                matches[0].name,
            )

            result.append({
                "id": item_id,
                "name": str(name),
                "path": str(
                    info.get("path", "")
                ),
                "is_dir": bool(
                    info.get(
                        "is_dir",
                        matches[0].is_dir(),
                    )
                ),
            })

        result.sort(
            key=lambda item: item["name"].casefold()
        )

        return result

    def restore(self, item_id: str) -> str:
        trash, index_path = self._trash_paths()
        index = self._read_index(index_path)

        info = index.get(item_id)

        if not isinstance(info, dict):
            raise FileNotFoundError(
                "Элемент корзины не найден."
            )

        matches = list(
            trash.glob(f"{item_id}_*")
        )

        if not matches:
            raise FileNotFoundError(
                "Файл в корзине не найден."
            )

        original_path = str(
            info.get("path", "")
        )

        original_target = self._path(
            original_path
        )

        destination = original_target.parent
        destination.mkdir(
            parents=True,
            exist_ok=True,
        )

        name = self._validate_name(
            str(
                info.get(
                    "name",
                    matches[0].name,
                )
            )
        )

        target = self._free_name(
            destination,
            name,
            matches[0].is_dir(),
            " — восстановлено",
        )

        shutil.move(
            str(matches[0]),
            str(target),
        )

        del index[item_id]

        self._write_index(
            index_path,
            index,
        )

        return target.name

    def permanent_delete(self, item_id: str):
        trash, index_path = self._trash_paths()
        index = self._read_index(index_path)

        if item_id not in index:
            raise FileNotFoundError(
                "Элемент корзины не найден."
            )

        matches = list(
            trash.glob(f"{item_id}_*")
        )

        for target in matches:
            if target.is_dir():
                shutil.rmtree(target)
            else:
                target.unlink()

        del index[item_id]

        self._write_index(
            index_path,
            index,
        )

    def empty_trash(self):
        trash, index_path = self._trash_paths()

        for item in trash.iterdir():
            if item.name == "index.json":
                continue

            if item.is_dir():
                shutil.rmtree(item)
            else:
                item.unlink()

        self._write_index(
            index_path,
            {},
        )
