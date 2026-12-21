"""Копирование, перемещение и передача файлов между локальными и облачными разделами."""
import os
import shutil
from pathlib import Path, PurePosixPath

from .base import OperationCancelled
from .cloud import CloudProvider
from .local_folder import LocalFolderProvider


COPY_LABEL = " — копия"
CHUNK_SIZE = 1024 * 1024


def _check_cancel(cancel_event):
    if cancel_event is not None and cancel_event.is_set():
        raise OperationCancelled("Операция отменена.")


def _display_name(rel_path: str) -> str:
    return PurePosixPath(str(rel_path or "")).name or str(rel_path)


def _free_remote_name(names, name: str, is_dir: bool) -> str:
    existing = {str(item).casefold() for item in names}

    if name.casefold() not in existing:
        return name

    path = PurePosixPath(name)

    if is_dir or not path.suffix:
        stem, suffix = name, ""
    else:
        stem, suffix = path.stem, path.suffix

    number = 1
    while True:
        marker = (
            COPY_LABEL
            if number == 1
            else f"{COPY_LABEL} {number}"
        )
        candidate = f"{stem}{marker}{suffix}"

        if candidate.casefold() not in existing:
            return candidate

        number += 1


class _Progress:
    def __init__(self, callback, total: int):
        self.callback = callback
        self.total = max(0, int(total))
        self.done = 0

    def advance(self, amount: int, text: str):
        if amount <= 0:
            return
        self.done += int(amount)
        if self.callback is not None:
            self.callback(self.done, self.total, text)

    def touch(self, text: str):
        if self.callback is not None:
            self.callback(self.done, self.total, text)


def _finish_item(counter: _Progress, item_start: int, weight: int, text: str):
    expected = item_start + max(0, int(weight))
    if counter.done < expected:
        counter.advance(expected - counter.done, text)


def _same_cloud(first: CloudProvider, second: CloudProvider) -> bool:
    return first is second or (
        first.base == second.base
        and first.token == second.token
    )


def _find_cloud_entry(cloud: CloudProvider, rel_path: str):
    rel_path = cloud._normalize_remote_path(rel_path)
    parent = PurePosixPath(rel_path).parent
    parent_path = "" if str(parent) == "." else str(parent)
    wanted = PurePosixPath(rel_path).name

    for entry in cloud.list_dir(parent_path):
        if entry.name == wanted:
            return entry

    raise FileNotFoundError(f"Объект не найден: {rel_path}")


def _measure_local(path: Path, cancel_event) -> int:
    if path.is_file():
        return max(1, path.stat().st_size)

    total = 0
    for folder, _directories, files in os.walk(path, followlinks=False):
        _check_cancel(cancel_event)
        for name in files:
            try:
                size = (Path(folder) / name).stat().st_size
            except OSError:
                size = 0
            total += max(1, size)
    return total


def _measure_cloud_entry(
    cloud: CloudProvider,
    entry,
    cancel_event,
) -> int:
    if not entry.is_dir:
        return max(1, int(entry.size or 0))

    total = 0
    stack = [entry.path]

    while stack:
        _check_cancel(cancel_event)
        folder = stack.pop()

        for child in cloud.list_dir(folder):
            _check_cancel(cancel_event)
            if child.is_dir:
                stack.append(child.path)
            else:
                total += max(1, int(child.size or 0))

    return total


def _measure_entry(provider, rel_path: str, cancel_event) -> int:
    _check_cancel(cancel_event)

    if isinstance(provider, LocalFolderProvider):
        path = provider._path(rel_path)
        if not path.exists():
            raise FileNotFoundError(f"Объект не найден: {rel_path}")
        if path == provider.root:
            raise ValueError("Корень раздела обрабатывать нельзя.")
        provider._check_copy_source(path)
        return _measure_local(path, cancel_event)

    if isinstance(provider, CloudProvider):
        entry = _find_cloud_entry(provider, rel_path)
        return _measure_cloud_entry(provider, entry, cancel_event)

    raise TypeError("Этот раздел не поддерживает передачу файлов.")


def _copy_local_file(
    source: Path,
    target: Path,
    counter: _Progress,
    cancel_event,
):
    size = source.stat().st_size

    with source.open("rb") as src:
        with target.open("xb") as dst:
            while True:
                _check_cancel(cancel_event)
                chunk = src.read(CHUNK_SIZE)
                if not chunk:
                    break
                dst.write(chunk)
                counter.advance(len(chunk), f"Копирование: {source.name}")

    if size == 0:
        counter.advance(1, f"Копирование: {source.name}")

    shutil.copystat(source, target)


def _copy_local_tree(
    source: Path,
    target: Path,
    counter: _Progress,
    cancel_event,
):
    _check_cancel(cancel_event)

    if source.is_dir():
        target.mkdir()
        for child in sorted(
            source.iterdir(),
            key=lambda item: item.name.casefold(),
        ):
            _copy_local_tree(
                child,
                target / child.name,
                counter,
                cancel_event,
            )
        shutil.copystat(source, target)
        return

    _copy_local_file(source, target, counter, cancel_event)


def _copy_local_item(
    source_provider: LocalFolderProvider,
    rel_path: str,
    destination_provider: LocalFolderProvider,
    destination_rel_dir: str,
    counter: _Progress,
    cancel_event,
) -> str:
    source = source_provider._path(rel_path)

    if source == source_provider.root:
        raise ValueError("Корень раздела копировать нельзя.")
    if not source.exists():
        raise FileNotFoundError("Исходный объект не найден.")

    source_provider._check_copy_source(source)
    destination_dir = destination_provider._path(destination_rel_dir)

    if not destination_dir.is_dir():
        raise NotADirectoryError("Папка назначения не существует.")

    if source.is_dir() and destination_dir.is_relative_to(source):
        raise ValueError(
            "Нельзя вставить папку внутрь неё самой или её подпапки."
        )

    target = destination_provider._free_target(
        destination_dir,
        source,
    )

    try:
        _copy_local_tree(source, target, counter, cancel_event)
    except BaseException:
        try:
            if target.is_dir():
                shutil.rmtree(target, ignore_errors=True)
            elif os.path.lexists(target):
                target.unlink()
        except OSError:
            pass
        raise

    return target.name


def _safe_remote_delete(cloud: CloudProvider, rel_path: str):
    try:
        cloud.delete(rel_path)
    except Exception:
        pass


def _upload_local_tree(
    source_dir: Path,
    cloud: CloudProvider,
    remote_dir: str,
    counter: _Progress,
    cancel_event,
):
    for child in sorted(
        source_dir.iterdir(),
        key=lambda item: item.name.casefold(),
    ):
        _check_cancel(cancel_event)
        child_remote = (
            f"{remote_dir}/{child.name}"
            if remote_dir
            else child.name
        )

        if child.is_dir():
            cloud.mkdir(child_remote)
            _upload_local_tree(
                child,
                cloud,
                child_remote,
                counter,
                cancel_event,
            )
            continue

        size = child.stat().st_size
        sent_before = [0]

        def on_progress(sent, _total, _name, _child=child):
            delta = sent - sent_before[0]
            sent_before[0] = sent
            if delta > 0:
                counter.advance(
                    delta,
                    f"Загрузка: {_child.name}",
                )

        cloud.upload(
            child,
            remote_dir,
            remote_name=child.name,
            progress=on_progress,
            cancel_event=cancel_event,
        )

        if size == 0:
            counter.advance(1, f"Загрузка: {child.name}")


def _upload_local_item(
    source_provider: LocalFolderProvider,
    rel_path: str,
    cloud: CloudProvider,
    remote_dir: str,
    counter: _Progress,
    cancel_event,
) -> str:
    source = source_provider._path(rel_path)

    if source == source_provider.root:
        raise ValueError("Корень раздела загружать нельзя.")
    if not source.exists():
        raise FileNotFoundError("Исходный объект не найден.")

    source_provider._check_copy_source(source)
    remote_dir = cloud._normalize_remote_path(remote_dir)
    cloud.invalidate_cache()
    existing_names = [entry.name for entry in cloud.list_dir(remote_dir)]
    target_name = _free_remote_name(
        existing_names,
        source.name,
        source.is_dir(),
    )
    target_remote = (
        f"{remote_dir}/{target_name}"
        if remote_dir
        else target_name
    )

    if source.is_dir():
        cloud.mkdir(target_remote)
        try:
            _upload_local_tree(
                source,
                cloud,
                target_remote,
                counter,
                cancel_event,
            )
        except BaseException:
            # Не оставляем в облаке недогруженную папку.
            _safe_remote_delete(cloud, target_remote)
            raise
        return target_name

    size = source.stat().st_size
    sent_before = [0]

    def on_progress(sent, _total, _name):
        delta = sent - sent_before[0]
        sent_before[0] = sent
        if delta > 0:
            counter.advance(delta, f"Загрузка: {source.name}")

    cloud.upload(
        source,
        remote_dir,
        remote_name=target_name,
        progress=on_progress,
        cancel_event=cancel_event,
    )

    if size == 0:
        counter.advance(1, f"Загрузка: {source.name}")

    return target_name


def _download_cloud_file(
    cloud: CloudProvider,
    rel_path: str,
    target: Path,
    size: int,
    counter: _Progress,
    cancel_event,
):
    before = [0]

    def on_progress(done, _total, _name):
        delta = done - before[0]
        before[0] = done
        if delta > 0:
            counter.advance(delta, f"Скачивание: {target.name}")

    cloud.download(
        rel_path,
        target,
        progress=on_progress,
        cancel_event=cancel_event,
    )

    if size == 0:
        counter.advance(1, f"Скачивание: {target.name}")


def _download_cloud_tree(
    cloud: CloudProvider,
    remote_dir: str,
    local_dir: Path,
    counter: _Progress,
    cancel_event,
):
    for child in cloud.list_dir(remote_dir):
        _check_cancel(cancel_event)
        target = local_dir / child.name

        if child.is_dir:
            target.mkdir()
            _download_cloud_tree(
                cloud,
                child.path,
                target,
                counter,
                cancel_event,
            )
            continue

        _download_cloud_file(
            cloud,
            child.path,
            target,
            int(child.size or 0),
            counter,
            cancel_event,
        )


def _download_cloud_item(
    cloud: CloudProvider,
    rel_path: str,
    destination_provider: LocalFolderProvider,
    destination_rel_dir: str,
    counter: _Progress,
    cancel_event,
) -> str:
    entry = _find_cloud_entry(cloud, rel_path)
    destination_dir = destination_provider._path(
        destination_rel_dir
    )

    if not destination_dir.is_dir():
        raise NotADirectoryError("Папка назначения не существует.")

    target = destination_provider._free_name(
        destination_dir,
        entry.name,
        entry.is_dir,
        COPY_LABEL,
    )

    if entry.is_dir:
        target.mkdir()
        try:
            _download_cloud_tree(
                cloud,
                entry.path,
                target,
                counter,
                cancel_event,
            )
        except BaseException:
            shutil.rmtree(target, ignore_errors=True)
            raise
        return target.name

    _download_cloud_file(
        cloud,
        entry.path,
        target,
        int(entry.size or 0),
        counter,
        cancel_event,
    )
    return target.name


def _transfer_one(
    source_provider,
    rel_path: str,
    destination_provider,
    destination_rel_dir: str,
    move: bool,
    counter: _Progress,
    cancel_event,
) -> str:
    _check_cancel(cancel_event)

    source_is_local = isinstance(
        source_provider,
        LocalFolderProvider,
    )
    destination_is_local = isinstance(
        destination_provider,
        LocalFolderProvider,
    )
    source_is_cloud = isinstance(source_provider, CloudProvider)
    destination_is_cloud = isinstance(
        destination_provider,
        CloudProvider,
    )

    if source_is_local and destination_is_local:
        if move and source_provider is destination_provider:
            return source_provider.move(
                rel_path,
                destination_rel_dir,
            )

        name = _copy_local_item(
            source_provider,
            rel_path,
            destination_provider,
            destination_rel_dir,
            counter,
            cancel_event,
        )

        if move:
            try:
                source_provider.delete(rel_path)
            except Exception as error:
                raise RuntimeError(
                    f"скопировано как «{name}», но исходник удалить "
                    f"не удалось: {error}"
                ) from error

        return name

    if source_is_local and destination_is_cloud:
        name = _upload_local_item(
            source_provider,
            rel_path,
            destination_provider,
            destination_rel_dir,
            counter,
            cancel_event,
        )

        if move:
            try:
                source_provider.delete(rel_path)
            except Exception as error:
                raise RuntimeError(
                    f"загружено как «{name}», но исходник удалить "
                    f"не удалось: {error}"
                ) from error

        return name

    if source_is_cloud and destination_is_local:
        name = _download_cloud_item(
            source_provider,
            rel_path,
            destination_provider,
            destination_rel_dir,
            counter,
            cancel_event,
        )

        if move:
            try:
                source_provider.delete(rel_path)
            except Exception as error:
                raise RuntimeError(
                    f"скачано как «{name}», но исходник удалить "
                    f"не удалось: {error}"
                ) from error

        return name

    if source_is_cloud and destination_is_cloud:
        if not _same_cloud(source_provider, destination_provider):
            raise ValueError(
                "Передача между разными облачными серверами "
                "не поддерживается."
            )

        if move:
            return source_provider.move(
                rel_path,
                destination_rel_dir,
            )

        return source_provider.copy(
            rel_path,
            destination_rel_dir,
        )

    raise TypeError("Этот раздел не поддерживает передачу файлов.")


def transfer_entries(
    source_provider,
    rel_paths,
    destination_provider,
    destination_rel_dir: str = "",
    move: bool = False,
    progress=None,
    cancel_event=None,
) -> dict:
    """Переносит/копирует список объектов и возвращает отчёт для интерфейса."""
    report = {
        "completed": [],
        "errors": [],
        "cancelled": False,
    }
    paths = list(dict.fromkeys(rel_paths or []))

    if not paths:
        return report

    if isinstance(source_provider, CloudProvider):
        source_provider.invalidate_cache()

    if (
        isinstance(destination_provider, CloudProvider)
        and destination_provider is not source_provider
    ):
        destination_provider.invalidate_cache()

    if progress is not None:
        progress(0, 0, "Подсчёт размера…")

    weights = [None] * len(paths)

    try:
        for index, rel_path in enumerate(paths):
            _check_cancel(cancel_event)
            try:
                weights[index] = _measure_entry(
                    source_provider,
                    rel_path,
                    cancel_event,
                )
            except OperationCancelled:
                raise
            except Exception as error:
                report["errors"].append(
                    f"{_display_name(rel_path)}: {error}"
                )
    except OperationCancelled:
        report["cancelled"] = True
        return report

    total = sum(
        weight for weight in weights if weight is not None
    )
    counter = _Progress(progress, total)
    counter.touch("Подготовка к операции…")

    for index, rel_path in enumerate(paths):
        weight = weights[index]
        if weight is None:
            continue
        if cancel_event is not None and cancel_event.is_set():
            report["cancelled"] = True
            break

        item_start = counter.done
        display = _display_name(rel_path)

        try:
            name = _transfer_one(
                source_provider,
                rel_path,
                destination_provider,
                destination_rel_dir,
                move,
                counter,
                cancel_event,
            )
        except OperationCancelled:
            report["cancelled"] = True
            break
        except Exception as error:
            report["errors"].append(f"{display}: {error}")
            _finish_item(counter, item_start, weight, f"Пропущено: {display}")
            continue

        _finish_item(
            counter,
            item_start,
            weight,
            f"Готово: {name}",
        )
        report["completed"].append(
            {
                "path": rel_path,
                "name": name,
            }
        )

    return report
