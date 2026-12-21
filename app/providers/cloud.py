from pathlib import Path, PurePosixPath
import requests
import os
import tempfile

from PySide6.QtCore import QFileSystemWatcher, QTimer

from .base import StorageProvider, FileEntry


class CloudProvider(StorageProvider):
    id = "cloud"
    display_name = "Облако"

    def __init__(self):
        from ..infra.config import load_config

        cfg = load_config()

        self.base = (cfg.get("cloud_url") or "").rstrip("/")
        self.token = (cfg.get("cloud_token") or "").strip()
        self.root_label = "Облако"

        self.session = requests.Session()
        self.session.trust_env = False
        self.session.headers.update({
            "X-Auth-Token": self.token,
        })

        self._cache = {}

        self.watcher = QFileSystemWatcher()
        self.watcher.fileChanged.connect(
            self._on_file_changed
        )

        self._active_local_path = None
        self._active_remote_path = None

    def invalidate_cache(self):
        """Сбрасывает кэш, чтобы «Обновить» показало актуальные данные."""
        self._cache.clear()

    @staticmethod
    def _normalize_remote_path(path: str) -> str:
        value = str(path or "").replace("\\", "/").strip("/")

        if not value or value == ".":
            return ""

        return str(PurePosixPath(value))

    def ping(self) -> bool:
        if not self.base or not self.token:
            return False

        try:
            # /api/status не проверяет токен, поэтому для ping берём
            # защищённый список корня: так неверный токен не пройдёт проверку.
            response = self.session.get(
                f"{self.base}/api/list",
                params={"path": ""},
                timeout=5,
            )
            return response.ok
        except Exception:
            return False

    def list_dir(self, rel_path: str = "") -> list[FileEntry]:
        if not self.base or not self.token:
            return []

        rel_path = self._normalize_remote_path(rel_path)

        if rel_path in self._cache:
            return self._cache[rel_path]

        response = self.session.get(
            f"{self.base}/api/list",
            params={"path": rel_path},
            timeout=15,
        )
        response.raise_for_status()

        entries = []

        for item in response.json().get("items", []):
            name = str(item["name"])

            if rel_path:
                entry_path = str(
                    PurePosixPath(rel_path) / name
                )
            else:
                entry_path = name

            entries.append(
                FileEntry(
                    provider_id=self.id,
                    path=entry_path,
                    name=name,
                    is_dir=bool(item["is_dir"]),
                )
            )

        self._cache[rel_path] = entries

        return entries

    def download(self, path: str, local: Path) -> Path:
        path = self._normalize_remote_path(path)

        with self.session.get(
            f"{self.base}/api/download",
            params={"path": path},
            stream=True,
            timeout=60,
        ) as response:
            response.raise_for_status()

            with open(local, "wb") as file:
                for chunk in response.iter_content(65536):
                    file.write(chunk)

        return local

    def upload(self, local: Path, remote_dir: str = ""):
        remote_dir = self._normalize_remote_path(remote_dir)
        self._cache.clear()

        with open(local, "rb") as file:
            response = self.session.post(
                f"{self.base}/api/upload",
                params={"path": remote_dir},
                files={"file": (local.name, file)},
                timeout=300,
            )

        response.raise_for_status()

    def mkdir(self, path: str):
        path = self._normalize_remote_path(path)
        self._cache.clear()

        response = self.session.post(
            f"{self.base}/api/mkdir",
            json={"path": path},
            timeout=15,
        )

        response.raise_for_status()

    def delete(self, path: str):
        path = self._normalize_remote_path(path)
        self._cache.clear()

        response = self.session.delete(
            f"{self.base}/api/delete",
            params={"path": path},
            timeout=15,
        )

        response.raise_for_status()

    def rename(self, rel_path: str, new_name: str) -> str:
        path = self._normalize_remote_path(rel_path)
        self._cache.clear()

        response = self.session.post(
            f"{self.base}/api/rename",
            json={"path": path, "name": new_name},
            timeout=15,
        )
        response.raise_for_status()
        return str(response.json().get("name", new_name))

    def move(
        self,
        rel_path: str,
        destination_rel_dir: str = "",
    ) -> str:
        path = self._normalize_remote_path(rel_path)
        destination = self._normalize_remote_path(destination_rel_dir)
        self._cache.clear()

        response = self.session.post(
            f"{self.base}/api/move",
            json={"path": path, "destination": destination},
            timeout=30,
        )
        response.raise_for_status()
        return str(
            response.json().get(
                "name",
                PurePosixPath(path).name,
            )
        )

    def trash(self, rel_path: str) -> str:
        path = self._normalize_remote_path(rel_path)
        self._cache.clear()

        response = self.session.post(
            f"{self.base}/api/trash",
            json={"path": path},
            timeout=15,
        )
        response.raise_for_status()
        return str(response.json().get("id", ""))

    def list_trash(self) -> list[dict]:
        response = self.session.get(
            f"{self.base}/api/trash",
            timeout=15,
        )
        response.raise_for_status()

        items = response.json().get("items", [])
        result = [
            item for item in items if isinstance(item, dict)
        ]
        result.sort(
            key=lambda item: str(item.get("name", "")).casefold()
        )
        return result

    def restore(self, item_id: str) -> str:
        self._cache.clear()

        response = self.session.post(
            f"{self.base}/api/trash/restore",
            json={"id": item_id},
            timeout=30,
        )
        response.raise_for_status()
        return str(response.json().get("name", ""))

    def permanent_delete(self, item_id: str):
        response = self.session.post(
            f"{self.base}/api/trash/permanent-delete",
            json={"id": item_id},
            timeout=30,
        )
        response.raise_for_status()

    def empty_trash(self):
        response = self.session.delete(
            f"{self.base}/api/trash",
            timeout=30,
        )
        response.raise_for_status()

    def open_file(self, rel_path: str):
        rel_path = self._normalize_remote_path(rel_path)

        temp_dir = Path(tempfile.gettempdir())
        temp_dir = temp_dir / "MyExplorerCloud"
        temp_dir.mkdir(exist_ok=True)

        local_path = temp_dir / PurePosixPath(rel_path).name

        try:
            self.download(rel_path, local_path)
        except Exception as error:
            print(f"Не удалось скачать файл: {error}")
            return

        self._active_local_path = str(local_path)

        remote_parent = PurePosixPath(rel_path).parent

        if str(remote_parent) == ".":
            self._active_remote_path = ""
        else:
            self._active_remote_path = str(remote_parent)

        if self._active_local_path in self.watcher.files():
            self.watcher.removePath(self._active_local_path)

        self.watcher.addPath(self._active_local_path)

        os.startfile(str(local_path))

    def _on_file_changed(self, filepath: str):
        if filepath == self._active_local_path:
            QTimer.singleShot(
                1500,
                self._sync_back,
            )

    def _sync_back(self):
        if (
            not self._active_local_path
            or not os.path.exists(self._active_local_path)
        ):
            return

        try:
            local_path = Path(self._active_local_path)

            self.upload(
                local_path,
                self._active_remote_path,
            )

            print(
                f"Файл {local_path.name} "
                "успешно сохранён в облако!"
            )
        except Exception as error:
            print(
                f"Ошибка синхронизации с облаком: {error}"
            )
