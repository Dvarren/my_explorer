from dataclasses import dataclass, field
from pathlib import PurePosixPath


@dataclass
class FileEntry:
    provider_id: str
    path: str
    name: str
    is_dir: bool
    # Ссылки, junction'ы и прочие reparse-точки не обходим при поиске:
    # иначе можно уйти в бесконечный цикл или попасть в чужую папку.
    is_link: bool = field(default=False, compare=False, repr=False)
    # Размер файла в байтах (для облака приходит с сервера).
    size: int = field(default=0, compare=False, repr=False)


class OperationCancelled(Exception):
    """Пользователь отменил длительную файловую операцию."""


class StorageProvider:
    id: str = ""
    display_name: str = ""
    root_label: str = ""

    def search(
        self,
        query: str,
        start_path: str = "",
        cancel_event=None,
    ) -> list[FileEntry]:

        query = query.strip().casefold()

        if not query:
            return []

        def normalize(path: str) -> str:
            value = str(path or "").replace("\\", "/").strip("/")

            if not value or value == ".":
                return ""

            return str(PurePosixPath(value))

        root = normalize(start_path)
        stack = [root]
        visited = set()
        results = []

        while stack:
            if (
                cancel_event is not None
                and cancel_event.is_set()
            ):
                return []

            current_path = stack.pop()

            if current_path in visited:
                continue

            visited.add(current_path)

            try:
                entries = self.list_dir(current_path)
            except OSError:
                # На Windows 10/11 в профиле и в «Документах» есть папки,
                # которые недоступны для чтения (например, системные или
                # занятые другим процессом). Из-за одной такой папки поиск
                # не должен падать целиком — пропускаем её и идём дальше.
                # Ошибку стартовой папки всё же показываем пользователю.
                if current_path == root:
                    raise
                continue

            for entry in entries:
                if query in entry.name.casefold():
                    results.append(entry)

                # Не заходим в символические ссылки и junction'ы:
                # список папок может содержать «Мои рисунки», «Application Data»
                # и другие ссылки, ведущие обратно в уже пройденные папки.
                if entry.is_dir and not entry.is_link:
                    child_path = normalize(entry.path)

                    if child_path not in visited:
                        stack.append(child_path)

        results.sort(
            key=lambda entry: (
                not entry.is_dir,
                entry.path.casefold(),
            )
        )

        return results
