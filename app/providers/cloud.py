from pathlib import Path, PurePosixPath
import requests
import os
import tempfile
import uuid

from PySide6.QtCore import QFileSystemWatcher, QTimer

from .base import StorageProvider, FileEntry, OperationCancelled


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
                    size=int(item.get("size") or 0),
                )
            )

        self._cache[rel_path] = entries

        return entries

    def download(
        self,
        path: str,
        local: Path,
        progress=None,
        cancel_event=None,
    ) -> Path:
        path = self._normalize_remote_path(path)
        local = Path(local)
        # Пишем во временный файл рядом и заменяем цель только после успеха:
        # отменённое или оборванное скачивание не оставит битый файл.
        temporary = local.with_name(
            f".{local.name}.{uuid.uuid4().hex}.part"
        )

        try:
            with self.session.get(
                f"{self.base}/api/download",
                params={"path": path},
                stream=True,
                timeout=60,
            ) as response:
                response.raise_for_status()

                try:
                    total = int(
                        response.headers.get("content-length") or 0
                    )
                except (TypeError, ValueError):
                    total = 0

                done = 0

                with open(temporary, "wb") as file:
                    for chunk in response.iter_content(256 * 1024):
                        if (
                            cancel_event is not None
                            and cancel_event.is_set()
                        ):
                            raise OperationCancelled(
                                "Скачивание отменено."
                            )

                        if not chunk:
                            continue

                        file.write(chunk)
                        done += len(chunk)

                        if progress is not None:
                            progress(done, total, local.name)

            os.replace(temporary, local)
        except BaseException:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
            raise

        return local

    def upload(
        self,
        local: Path,
        remote_dir: str = "",
        remote_name=None,
        progress=None,
        cancel_event=None,
    ):
        remote_dir = self._normalize_remote_path(remote_dir)
        remote_name = remote_name or local.name
        self._cache.clear()
        total = local.stat().st_size
        sent = 0

        def chunks():
            nonlocal sent

            with open(local, "rb") as file:
                while True:
                    if (
                        cancel_event is not None
                        and cancel_event.is_set()
                    ):
                        raise OperationCancelled(
                            "Загрузка отменена."
                        )

                    chunk = file.read(256 * 1024)

                    if not chunk:
                        break

                    sent += len(chunk)

                    if progress is not None:
                        progress(sent, total, local.name)

                    yield chunk

        # Собираем multipart-поток вручную: requests.read() для файлов
        # читает всё в память и не даёт показывать прогресс по частям.
        boundary = f"----MyExplorer{uuid.uuid4().hex}"
        safe_name = (
            str(remote_name)
            .replace("\\", "_")
            .replace('"', "_")
            .replace("\r", "")
            .replace("\n", "")
        )
        header = (
            f"--{boundary}\r\n"
            "Content-Disposition: form-data; name=\"file\"; "
            f"filename=\"{safe_name}\"\r\n"
            "Content-Type: application/octet-stream\r\n\r\n"
        ).encode("utf-8")
        trailer = f"\r\n--{boundary}--\r\n".encode("ascii")

        def body():
            yield header
            yield from chunks()
            yield trailer

        try:
            response = self.session.post(
                f"{self.base}/api/upload",
                params={"path": remote_dir},
                data=body(),
                headers={
                    "Content-Type": (
                        "multipart/form-data; "
                        f"boundary={boundary}"
                    ),
                },
                timeout=300,
            )
        except Exception:
            if (
                cancel_event is not None
                and cancel_event.is_set()
            ):
                raise OperationCancelled(
                    "Загрузка отменена."
                )
            raise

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

    @staticmethod
    def _validate_new_name(name: str) -> str:
        name = str(name or "").strip()

        if (
            not name
            or name in {".", ".."}
            or any(char in name for char in '<>:"/\\|?*')
            or any(ord(char) < 32 for char in name)
            or name.endswith((".", " "))
        ):
            raise ValueError("Введите корректное имя.")

        stem = name.split(".", 1)[0].upper()
        reserved = {"CON", "PRN", "AUX", "NUL"}
        reserved.update(f"COM{i}" for i in range(1, 10))
        reserved.update(f"LPT{i}" for i in range(1, 10))

        if stem in reserved:
            raise ValueError(
                "Это имя зарезервировано системой. Выберите другое."
            )

        return name

    def create_folder(self, rel_dir: str, name: str) -> str:
        rel_dir = self._normalize_remote_path(rel_dir)
        name = self._validate_new_name(name)

        self._cache.clear()
        existing = {
            entry.name.casefold()
            for entry in self.list_dir(rel_dir)
        }

        if name.casefold() in existing:
            raise FileExistsError(
                "Объект с таким именем уже существует."
            )

        target = (
            f"{rel_dir}/{name}"
            if rel_dir
            else name
        )
        self.mkdir(target)
        return name

    def create_file(self, rel_dir: str, name: str) -> str:
        rel_dir = self._normalize_remote_path(rel_dir)
        name = self._validate_new_name(name)
        target = (
            f"{rel_dir}/{name}"
            if rel_dir
            else name
        )
        self._cache.clear()

        response = self.session.post(
            f"{self.base}/api/create-file",
            json={"path": target},
            timeout=15,
        )
        self._cache.clear()

        if response.status_code == 409:
            raise FileExistsError(
                "Объект с таким именем уже существует."
            )
        if response.status_code == 404:
            raise FileNotFoundError(
                "Папка назначения не существует."
            )

        response.raise_for_status()
        return str(response.json().get("name", name))

    def delete(self, path: str):
        path = self._normalize_remote_path(path)
        self._cache.clear()

        response = self.session.delete(
            f"{self.base}/api/delete",
            params={"path": path},
            timeout=15,
        )

        response.raise_for_status()

    def copy(self, rel_path: str, destination_rel_dir: str = "") -> str:
        path = self._normalize_remote_path(rel_path)
        destination = self._normalize_remote_path(destination_rel_dir)
        self._cache.clear()

        response = self.session.post(
            f"{self.base}/api/copy",
            json={"path": path, "destination": destination},
            timeout=300,
        )
        response.raise_for_status()
        return str(
            response.json().get(
                "name",
                PurePosixPath(path).name,
            )
        )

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
