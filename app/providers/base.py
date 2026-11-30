from dataclasses import dataclass
from pathlib import PurePosixPath


@dataclass
class FileEntry:
    provider_id: str
    path: str
    name: str
    is_dir: bool


class StorageProvider:
    id: str = ""
    display_name: str = ""
    root_label: str = ""

    def search(
        self,
        query: str,
        start_path: str = "",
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
            current_path = stack.pop()

            if current_path in visited:
                continue

            visited.add(current_path)

            entries = self.list_dir(current_path)

            for entry in entries:
                if query in entry.name.casefold():
                    results.append(entry)

                if entry.is_dir:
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