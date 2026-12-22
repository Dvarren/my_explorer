
import json
import mimetypes
import os
import secrets
import uuid
from io import BytesIO
from pathlib import PurePosixPath
from urllib.parse import quote

from fastapi import FastAPI, File, Header, HTTPException, Query, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from supabase import create_client
import uvicorn


#настройки
SUPABASE_URL = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
SUPABASE_SECRET_KEY = os.environ.get("SUPABASE_SECRET_KEY", "").strip()
SUPABASE_BUCKET = os.environ.get(
    "SUPABASE_BUCKET", "myexplorer-files"
).strip()
API_TOKEN = os.environ.get("MYEXPLORER_API_TOKEN", "").strip()

if not SUPABASE_URL or not SUPABASE_SECRET_KEY:
    raise RuntimeError("Set SUPABASE_URL and SUPABASE_SECRET_KEY")

if not API_TOKEN:
    raise RuntimeError("Set MYEXPLORER_API_TOKEN")

supabase = create_client(SUPABASE_URL, SUPABASE_SECRET_KEY)
bucket = supabase.storage.from_(SUPABASE_BUCKET)

app = FastAPI(title="MyExplorer Cloud (Supabase)")

TRASH_ROOT = ".myexplorer-trash"
FOLDER_MARKER = ".myexplorer-folder"
TRASH_META = ".trash-meta.json"
LIST_PAGE_SIZE = 1000


#API
class NewFolder(BaseModel):
    path: str


class RenameBody(BaseModel):
    path: str
    name: str


class MoveBody(BaseModel):
    path: str
    destination: str = ""


class TrashBody(BaseModel):
    path: str


class TrashItem(BaseModel):
    id: str


def check(auth: str) -> None:
    if not secrets.compare_digest(auth or "", API_TOKEN):
        raise HTTPException(401, "Unauthorized")


def clean_name(name: str) -> str:
    name = str(name or "").strip()
    invalid = '<>:"/\\|?*'

    if (
        not name
        or name in {".", "..", FOLDER_MARKER, TRASH_ROOT}
        or any(char in name for char in invalid)
        or any(ord(char) < 32 for char in name)
        or name.endswith((".", " "))
        or PurePosixPath(name).name != name
    ):
        raise HTTPException(400, "Bad name")

    return name


def clean_path(path: str) -> str:
    value = str(path or "").replace("\\", "/").strip("/")

    if not value:
        return ""

    parts = value.split("/")

    if any(
        part in {"", ".", "..", FOLDER_MARKER}
        for part in parts
    ):
        raise HTTPException(400, "Bad path")

    if parts[0] == TRASH_ROOT:
        raise HTTPException(400, "Bad path")

    for part in parts:
        clean_name(part)

    return "/".join(parts)


#настройки
def _list_raw(path: str = "") -> list[dict]:
    result = []
    offset = 0

    while True:
        page = bucket.list(
            path,
            {"limit": LIST_PAGE_SIZE, "offset": offset},
        )

        if not page:
            break

        result.extend(page)

        if len(page) < LIST_PAGE_SIZE:
            break

        offset += len(page)

    return result


def _find_entry(path: str):
    path = path.strip("/")

    if not path:
        return {"name": "", "id": None}

    pure = PurePosixPath(path)
    parent = "" if str(pure.parent) == "." else str(pure.parent)

    for item in _list_raw(parent):
        if item.get("name") == pure.name:
            return item

    return None


def _exists(path: str) -> bool:
    return _find_entry(path) is not None


def _is_dir(path: str) -> bool:
    if not path:
        return True

    item = _find_entry(path)
    return item is not None and item.get("id") is None


def _upload_bytes(
    path: str,
    data: bytes,
    content_type: str = "application/octet-stream",
) -> None:
    bucket.upload(
        path,
        data,
        {
            "content-type": content_type,
            "upsert": "true",
        },
    )


def _ensure_dir(path: str) -> None:
    path = path.strip("/")

    if not path:
        return

    current = []

    for part in path.split("/"):
        clean_name(part)
        current.append(part)
        folder_path = "/".join(current)

        entry = _find_entry(folder_path)

        if entry is not None and entry.get("id") is not None:
            raise HTTPException(
                409,
                f"A file already exists: {folder_path}",
            )

        marker_path = f"{folder_path}/{FOLDER_MARKER}"

        if not _exists(marker_path):
            _upload_bytes(marker_path, b"")


def _require_dir(path: str) -> None:
    if path and (not _exists(path) or not _is_dir(path)):
        raise HTTPException(404, "Directory not found")


def _collect_objects(folder_or_file: str) -> list[str]:
    entry = _find_entry(folder_or_file)

    if entry is None:
        raise HTTPException(404, "Not found")

    if entry.get("id") is not None:
        return [folder_or_file]

    found = []

    def walk(folder: str):
        for item in _list_raw(folder):
            name = str(item.get("name", ""))

            if not name:
                continue

            child_path = f"{folder}/{name}" if folder else name

            if item.get("id") is None:
                walk(child_path)
            else:
                found.append(child_path)

    walk(folder_or_file)
    return found


def _remove_objects(paths: list[str]) -> None:
    for start in range(0, len(paths), 100):
        chunk = paths[start:start + 100]

        if chunk:
            bucket.remove(chunk)


def _free_name(
    destination: str,
    name: str,
    is_dir: bool,
    label: str,
) -> str:
    candidate = f"{destination}/{name}" if destination else name

    if not _exists(candidate):
        return candidate

    pure = PurePosixPath(name)

    if is_dir or not pure.suffix:
        stem, suffix = name, ""
    else:
        stem, suffix = pure.stem, pure.suffix

    number = 1

    while True:
        marker = label if number == 1 else f"{label} {number}"
        new_name = f"{stem}{marker}{suffix}"
        candidate = (
            f"{destination}/{new_name}"
            if destination
            else new_name
        )

        if not _exists(candidate):
            return candidate

        number += 1


def _move_objects(
    source: str,
    target: str,
    objects: list[str],
    is_dir: bool,
) -> None:
    moved = []

    try:
        for old_key in objects:
            if is_dir:
                relative = old_key[len(source):].lstrip("/")
                new_key = f"{target}/{relative}"
            else:
                new_key = target

            bucket.move(old_key, new_key)
            moved.append((old_key, new_key))

    except Exception:
        for old_key, new_key in reversed(moved):
            try:
                bucket.move(new_key, old_key)
            except Exception:
                pass

        raise


def _copy_objects(
    source: str,
    target: str,
    objects: list[str],
    is_dir: bool,
) -> None:
    copied = []

    try:
        for old_key in objects:
            relative = (
                old_key[len(source):].lstrip("/")
                if is_dir else ""
            )

            new_key = f"{target}/{relative}" if is_dir else target
            content = bucket.download(old_key)

            bucket.upload(
                new_key,
                content,
                {
                    "content-type": "application/octet-stream",
                    "upsert": "false",
                },
            )

            copied.append(new_key)

    except Exception:
        if copied:
            try:
                _remove_objects(copied)
            except Exception:
                pass

        raise


def _upload_json(path: str, value: dict) -> None:
    _upload_bytes(
        path,
        json.dumps(value, ensure_ascii=False).encode("utf-8"),
        "application/json",
    )


def _download_json(path: str) -> dict:
    try:
        raw = bucket.download(path)
        value = json.loads(raw.decode("utf-8"))

        if not isinstance(value, dict):
            raise ValueError("Invalid metadata")

        return value

    except Exception as exc:
        raise HTTPException(
            500,
            "Could not read cloud metadata",
        ) from exc


#снова API
@app.get("/api/status")
def status():
    return {
        "ok": True,
        "name": "MyExplorer Cloud",
        "storage": "supabase",
    }


@app.get("/api/list")
def list_dir(
    path: str = Query(""),
    x_auth_token: str = Header(""),
):
    check(x_auth_token)
    path = clean_path(path)
    _require_dir(path)

    items = []

    for child in _list_raw(path):
        name = str(child.get("name", ""))

        if not name or name == FOLDER_MARKER:
            continue

        if not path and name == TRASH_ROOT:
            continue

        is_dir = child.get("id") is None
        metadata = child.get("metadata") or {}

        size = (
            0 if is_dir
            else int(
                metadata.get("size")
                or metadata.get("contentLength")
                or 0
            )
        )

        items.append({
            "name": name,
            "is_dir": is_dir,
            "size": size,
        })

    items.sort(
        key=lambda item: (
            not item["is_dir"],
            item["name"].casefold(),
        )
    )

    return {"items": items, "path": path}


@app.get("/api/download")
def download(
    path: str,
    x_auth_token: str = Header(""),
):
    check(x_auth_token)
    path = clean_path(path)

    if not _exists(path) or _is_dir(path):
        raise HTTPException(404, "Not a file")

    data = bucket.download(path)
    filename = PurePosixPath(path).name

    return StreamingResponse(
        BytesIO(data),
        media_type=(
            mimetypes.guess_type(filename)[0]
            or "application/octet-stream"
        ),
        headers={
            "Content-Disposition": (
                f"attachment; filename*=UTF-8''{quote(filename)}"
            ),
            "Content-Length": str(len(data)),
        },
    )


@app.post("/api/upload")
def upload(
    path: str = Query(""),
    file: UploadFile = File(...),
    x_auth_token: str = Header(""),
):
    check(x_auth_token)
    path = clean_path(path)
    _ensure_dir(path)

    filename = clean_name(
        PurePosixPath(file.filename or "upload.bin").name
    )

    target = f"{path}/{filename}" if path else filename

    if _exists(target) and _is_dir(target):
        raise HTTPException(
            409,
            "A directory already exists with this name",
        )

    content_type = (
        file.content_type
        or mimetypes.guess_type(filename)[0]
        or "application/octet-stream"
    )

    file.file.seek(0)
    content = file.file.read()

    bucket.upload(
        target,
        content,
        {
            "content-type": content_type,
            "upsert": "true",
        },
    )

    return {"ok": True, "name": filename}


@app.post("/api/mkdir")
def mkdir(
    body: NewFolder,
    x_auth_token: str = Header(""),
):
    check(x_auth_token)
    path = clean_path(body.path)

    if path:
        _ensure_dir(path)

    return {"ok": True}


@app.post("/api/create-file")
def create_file(
    body: NewFolder,
    x_auth_token: str = Header(""),
):
    check(x_auth_token)
    target = clean_path(body.path)

    if not target:
        raise HTTPException(400, "Bad path")

    parent = str(PurePosixPath(target).parent)
    parent = "" if parent == "." else parent

    _require_dir(parent)

    if _exists(target):
        raise HTTPException(409, "Already exists")

    _upload_bytes(target, b"")

    return {
        "ok": True,
        "name": PurePosixPath(target).name,
    }


@app.post("/api/rename")
def rename(
    body: RenameBody,
    x_auth_token: str = Header(""),
):
    check(x_auth_token)
    source = clean_path(body.path)

    if not source or not _exists(source):
        raise HTTPException(404, "Not found")

    new_name = clean_name(body.name)

    parent = str(PurePosixPath(source).parent)
    parent = "" if parent == "." else parent

    target = f"{parent}/{new_name}" if parent else new_name

    if target == source:
        return {"ok": True, "name": new_name}

    if _exists(target):
        raise HTTPException(409, "Target already exists")

    is_dir = _is_dir(source)

    if is_dir and target.startswith(source + "/"):
        raise HTTPException(400, "Cannot rename a folder into itself")

    objects = _collect_objects(source)
    _move_objects(source, target, objects, is_dir)

    return {"ok": True, "name": new_name}


@app.post("/api/move")
def move(
    body: MoveBody,
    x_auth_token: str = Header(""),
):
    check(x_auth_token)
    source = clean_path(body.path)
    destination = clean_path(body.destination)

    if not source or not _exists(source):
        raise HTTPException(404, "Not found")

    _require_dir(destination)

    is_dir = _is_dir(source)

    if is_dir and (
        destination == source
        or destination.startswith(source + "/")
    ):
        raise HTTPException(400, "Cannot move a folder into itself")

    source_parent = str(PurePosixPath(source).parent)
    source_parent = "" if source_parent == "." else source_parent

    if destination == source_parent:
        return {
            "ok": True,
            "name": PurePosixPath(source).name,
        }

    target = _free_name(
        destination,
        PurePosixPath(source).name,
        is_dir,
        "_copy",
    )

    objects = _collect_objects(source)
    _move_objects(source, target, objects, is_dir)

    return {
        "ok": True,
        "name": PurePosixPath(target).name,
    }


@app.post("/api/copy")
def copy_entry(
    body: MoveBody,
    x_auth_token: str = Header(""),
):
    check(x_auth_token)
    source = clean_path(body.path)
    destination = clean_path(body.destination)

    if not source or not _exists(source):
        raise HTTPException(404, "Not found")

    _require_dir(destination)

    is_dir = _is_dir(source)

    if is_dir and (
        destination == source
        or destination.startswith(source + "/")
    ):
        raise HTTPException(400, "Cannot copy a folder into itself")

    target = _free_name(
        destination,
        PurePosixPath(source).name,
        is_dir,
        "_copy",
    )

    objects = _collect_objects(source)
    _copy_objects(source, target, objects, is_dir)

    return {
        "ok": True,
        "name": PurePosixPath(target).name,
    }


@app.delete("/api/delete")
def delete(
    path: str,
    x_auth_token: str = Header(""),
):
    check(x_auth_token)
    path = clean_path(path)

    if not path or not _exists(path):
        raise HTTPException(404, "Not found")

    objects = _collect_objects(path)
    _remove_objects(objects)

    return {"ok": True}


@app.post("/api/trash")
def trash(
    body: TrashBody,
    x_auth_token: str = Header(""),
):
    check(x_auth_token)
    source = clean_path(body.path)

    if not source or not _exists(source):
        raise HTTPException(404, "Not found")

    is_dir = _is_dir(source)
    objects = _collect_objects(source)
    item_id = uuid.uuid4().hex

    payload_root = f"{TRASH_ROOT}/{item_id}/payload"
    moved = []

    try:
        for old_key in objects:
            if is_dir:
                relative = old_key[len(source):].lstrip("/")
            else:
                relative = PurePosixPath(source).name

            new_key = f"{payload_root}/{relative}"

            bucket.move(old_key, new_key)
            moved.append((old_key, new_key))

        metadata = {
            "id": item_id,
            "name": PurePosixPath(source).name,
            "path": source,
            "is_dir": is_dir,
        }

        _upload_json(
            f"{TRASH_ROOT}/{item_id}/{TRASH_META}",
            metadata,
        )

    except Exception:
        for old_key, new_key in reversed(moved):
            try:
                bucket.move(new_key, old_key)
            except Exception:
                pass

        raise

    return {"ok": True, "id": item_id}


@app.get("/api/trash")
def trash_list(x_auth_token: str = Header("")):
    check(x_auth_token)

    try:
        folders = _list_raw(TRASH_ROOT)
    except Exception:
        folders = []

    items = []

    for folder in folders:
        if folder.get("id") is not None:
            continue

        item_id = str(folder.get("name", ""))

        if not item_id:
            continue

        try:
            metadata = _download_json(
                f"{TRASH_ROOT}/{item_id}/{TRASH_META}"
            )

            items.append({
                "id": item_id,
                "name": metadata.get("name", item_id),
                "path": metadata.get("path", ""),
                "is_dir": bool(metadata.get("is_dir", False)),
            })

        except HTTPException:
            continue

    items.sort(
        key=lambda item: str(item.get("name", "")).casefold()
    )

    return {"items": items}


@app.post("/api/trash/restore")
def restore(
    body: TrashItem,
    x_auth_token: str = Header(""),
):
    check(x_auth_token)
    item_id = str(body.id or "").strip()

    if (
        not item_id
        or any(char not in "0123456789abcdef" for char in item_id.lower())
    ):
        raise HTTPException(400, "Bad trash item id")

    item_root = f"{TRASH_ROOT}/{item_id}"
    meta_path = f"{item_root}/{TRASH_META}"

    metadata = _download_json(meta_path)

    original_path = clean_path(str(metadata.get("path", "")))
    original_name = clean_name(str(metadata.get("name", "")))
    is_dir = bool(metadata.get("is_dir", False))

    parent = str(PurePosixPath(original_path).parent)
    parent = "" if parent == "." else parent

    _ensure_dir(parent)

    target = f"{parent}/{original_name}" if parent else original_name

    if _exists(target):
        target = _free_name(
            parent,
            original_name,
            is_dir,
            "_restored",
        )

    payload_root = f"{item_root}/payload"
    payload_objects = _collect_objects(payload_root)
    moved = []

    try:
        for old_key in payload_objects:
            relative = old_key[len(payload_root):].lstrip("/")

            new_key = (
                f"{target}/{relative}"
                if is_dir
                else target
            )

            bucket.move(old_key, new_key)
            moved.append((old_key, new_key))

        bucket.remove([meta_path])

    except Exception:
        for old_key, new_key in reversed(moved):
            try:
                bucket.move(new_key, old_key)
            except Exception:
                pass

        raise

    return {
        "ok": True,
        "name": PurePosixPath(target).name,
    }


@app.post("/api/trash/permanent-delete")
def permanent_delete(
    body: TrashItem,
    x_auth_token: str = Header(""),
):
    check(x_auth_token)
    item_id = str(body.id or "").strip()

    if (
        not item_id
        or any(char not in "0123456789abcdef" for char in item_id.lower())
    ):
        raise HTTPException(400, "Bad trash item id")

    item_root = f"{TRASH_ROOT}/{item_id}"

    if not _exists(item_root):
        raise HTTPException(404, "Trash item not found")

    _remove_objects(_collect_objects(item_root))

    return {"ok": True}


@app.delete("/api/trash")
def empty_trash(x_auth_token: str = Header("")):
    check(x_auth_token)

    if _exists(TRASH_ROOT):
        _remove_objects(_collect_objects(TRASH_ROOT))

    return {"ok": True}


if __name__ == "__main__":
    uvicorn.run(
        app,
        host="127.0.0.1",
        port=8766,
    )
