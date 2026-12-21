import json
import os
import shutil
import uuid
from pathlib import Path
from fastapi import FastAPI, HTTPException, Header, UploadFile, File, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel
import uvicorn

BASE = Path(__file__).resolve().parent
STORAGE = BASE / "storage"
STORAGE.mkdir(exist_ok=True)
TRASH = STORAGE / ".trash"
TRASH.mkdir(exist_ok=True)
TRASH_INDEX = TRASH / "index.json"
TOKEN_FILE = BASE / "token.txt"


def get_token() -> str:
    if TOKEN_FILE.exists():
        return TOKEN_FILE.read_text().strip()
    token = os.urandom(24).hex()
    TOKEN_FILE.write_text(token)
    return token


TOKEN = get_token()
app = FastAPI(title="MyExplorer Cloud")


def check(auth: str) -> None:
    if auth != TOKEN:
        raise HTTPException(status_code=401, detail="Unauthorized")


def safe(path: str) -> Path:
    value = str(path or "").replace("\\", "/").strip("/")
    p = (STORAGE / value).resolve()
    try:
        p.relative_to(STORAGE.resolve())
    except ValueError:
        raise HTTPException(status_code=400, detail="Bad path")
    return p


def clean_name(name: str) -> str:
    name = str(name or "").strip()
    if not name or name in {".", ".."} or Path(name).name != name or any(c in name for c in '<>:"/\\|?*'):
        raise HTTPException(status_code=400, detail="Bad name")
    return name


def free_name(folder: Path, name: str, is_dir: bool, label: str) -> Path:
    """Подбирает свободное имя, не меняя расширение файла."""
    target = folder / name
    if not os.path.lexists(target):
        return target

    path = Path(name)
    if is_dir or not path.suffix:
        stem, suffix = name, ""
    else:
        stem, suffix = path.stem, path.suffix

    number = 1
    while True:
        marker = label if number == 1 else f"{label} {number}"
        candidate = folder / f"{stem}{marker}{suffix}"
        if not os.path.lexists(candidate):
            return candidate
        number += 1


def rename_entry(source: Path, target: Path) -> None:
    """Переименовывает, разрешая смену только регистра на Windows."""
    if os.path.lexists(target):
        same_file = False
        try:
            same_file = target.exists() and os.path.samefile(source, target)
        except OSError:
            same_file = False
        if not same_file:
            raise HTTPException(409, "Target already exists")
        if source.name == target.name:
            return

        # Windows не даёт переименовать файл в имя, отличающееся регистром,
        # пока старое имя существует. Делаем это через промежуточное имя.
        temporary = source.with_name(f".myexplorer-rename-{uuid.uuid4().hex}")
        source.rename(temporary)
        try:
            temporary.rename(target)
        except OSError:
            if os.path.lexists(temporary) and not os.path.lexists(source):
                temporary.rename(source)
            raise
        return

    source.rename(target)


def read_index():
    try:
        data = json.loads(TRASH_INDEX.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def write_index(data):
    TRASH_INDEX.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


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


@app.get("/api/status")
def status():
    return {"ok": True, "name": "MyExplorer Cloud"}


@app.get("/api/list")
def list_dir(path: str = Query(""), x_auth_token: str = Header("")):
    check(x_auth_token)
    p = safe(path)
    if not p.is_dir():
        raise HTTPException(404, "Not a directory")
    items = []
    for child in sorted(p.iterdir(), key=lambda c: (not c.is_dir(), c.name.lower())):
        if child.name == ".trash":
            continue
        items.append({"name": child.name, "is_dir": child.is_dir(), "size": 0 if child.is_dir() else child.stat().st_size})
    return {"items": items, "path": path}


@app.get("/api/download")
def download(path: str, x_auth_token: str = Header("")):
    check(x_auth_token)
    p = safe(path)
    if not p.is_file():
        raise HTTPException(404, "Not a file")
    return FileResponse(str(p), filename=p.name)


@app.post("/api/upload")
def upload(path: str = Query(""), file: UploadFile = File(...), x_auth_token: str = Header("")):
    check(x_auth_token)
    target_dir = safe(path)
    target_dir.mkdir(parents=True, exist_ok=True)
    filename = clean_name(Path(file.filename or "").name)
    dest = safe(str(Path(path) / filename))
    temporary = dest.with_name(
        f".{dest.name}.{uuid.uuid4().hex}.part"
    )
    try:
        with open(temporary, "wb") as f:
            shutil.copyfileobj(file.file, f)
        os.replace(temporary, dest)
    finally:
        if temporary.exists():
            try:
                temporary.unlink()
            except OSError:
                pass
    return {"ok": True, "name": filename}


@app.post("/api/mkdir")
def mkdir(body: NewFolder, x_auth_token: str = Header("")):
    check(x_auth_token)
    safe(body.path).mkdir(parents=True, exist_ok=True)
    return {"ok": True}


@app.post("/api/create-file")
def create_file(body: NewFolder, x_auth_token: str = Header("")):
    check(x_auth_token)
    target = safe(body.path)
    if target == STORAGE:
        raise HTTPException(400, "Bad path")
    if target == TRASH or TRASH in target.parents:
        raise HTTPException(400, "Bad path")
    clean_name(target.name)
    if not target.parent.is_dir():
        raise HTTPException(404, "Parent directory not found")
    if os.path.lexists(target):
        raise HTTPException(409, "Already exists")
    try:
        # "xb" создаёт только новый пустой файл и не перезаписывает существующий.
        with open(target, "xb"):
            pass
    except FileExistsError:
        raise HTTPException(409, "Already exists")
    except FileNotFoundError:
        raise HTTPException(404, "Parent directory not found")
    return {"ok": True, "name": target.name}


@app.post("/api/rename")
def rename(body: RenameBody, x_auth_token: str = Header("")):
    check(x_auth_token)
    source = safe(body.path)
    if not source.exists() or source == STORAGE:
        raise HTTPException(404, "Not found")
    target = source.parent / clean_name(body.name)
    rename_entry(source, target)
    return {"ok": True, "name": target.name}


@app.post("/api/move")
def move(body: MoveBody, x_auth_token: str = Header("")):
    check(x_auth_token)
    source = safe(body.path)
    destination = safe(body.destination)
    if not source.exists() or source == STORAGE:
        raise HTTPException(404, "Not found")
    if not destination.is_dir():
        raise HTTPException(404, "Destination is not a directory")
    if source.is_dir():
        try:
            destination.relative_to(source)
            raise HTTPException(400, "Cannot move a folder into itself")
        except ValueError:
            pass
    if destination == source.parent:
        return {"ok": True, "name": source.name}
    target = free_name(destination, source.name, source.is_dir(), " — копия")
    shutil.move(str(source), str(target))
    return {"ok": True, "name": target.name}


@app.post("/api/copy")
def copy_entry(body: MoveBody, x_auth_token: str = Header("")):
    check(x_auth_token)
    source = safe(body.path)
    destination = safe(body.destination)
    if not source.exists() or source == STORAGE:
        raise HTTPException(404, "Not found")
    if not destination.is_dir():
        raise HTTPException(404, "Destination is not a directory")
    if source.is_dir():
        try:
            destination.relative_to(source)
            raise HTTPException(400, "Cannot copy a folder into itself")
        except ValueError:
            pass
    target = free_name(
        destination,
        source.name,
        source.is_dir(),
        " — копия",
    )
    if source.is_dir():
        shutil.copytree(source, target)
    else:
        shutil.copy2(source, target)
    return {"ok": True, "name": target.name}


@app.delete("/api/delete")
def delete(path: str, x_auth_token: str = Header("")):
    check(x_auth_token)
    p = safe(path)
    if p.is_dir() and p != STORAGE:
        shutil.rmtree(p)
    elif p.is_file():
        p.unlink()
    else:
        raise HTTPException(404, "Not found")
    return {"ok": True}


@app.post("/api/trash")
def trash(body: TrashBody, x_auth_token: str = Header("")):
    check(x_auth_token)
    source = safe(body.path)
    if not source.exists() or source == STORAGE:
        raise HTTPException(404, "Not found")
    item_id = uuid.uuid4().hex
    target = TRASH / f"{item_id}_{source.name}"
    shutil.move(str(source), str(target))
    index = read_index()
    index[item_id] = {"name": source.name, "path": source.relative_to(STORAGE).as_posix(), "is_dir": target.is_dir()}
    write_index(index)
    return {"ok": True, "id": item_id}


@app.get("/api/trash")
def trash_list(x_auth_token: str = Header("")):
    check(x_auth_token)
    index = read_index()
    return {"items": [{"id": k, **v} for k, v in index.items()]}


@app.post("/api/trash/restore")
def restore(body: TrashItem, x_auth_token: str = Header("")):
    check(x_auth_token)
    index = read_index()
    info = index.get(body.id)
    if not info:
        raise HTTPException(404, "Trash item not found")
    matches = list(TRASH.glob(f"{body.id}_*"))
    if not matches:
        raise HTTPException(404, "Trash item not found")
    destination = safe(str(Path(info["path"]).parent))
    destination.mkdir(parents=True, exist_ok=True)
    target = free_name(
        destination,
        info["name"],
        matches[0].is_dir(),
        " — восстановлено",
    )
    shutil.move(str(matches[0]), str(target))
    del index[body.id]
    write_index(index)
    return {"ok": True, "name": target.name}


@app.post("/api/trash/permanent-delete")
def permanent_delete(body: TrashItem, x_auth_token: str = Header("")):
    check(x_auth_token)
    index = read_index()
    if body.id not in index:
        raise HTTPException(404, "Trash item not found")
    for item in TRASH.glob(f"{body.id}_*"):
        if item.is_dir():
            shutil.rmtree(item)
        elif item.is_file():
            item.unlink()
    del index[body.id]
    write_index(index)
    return {"ok": True}


@app.delete("/api/trash")
def empty_trash(x_auth_token: str = Header("")):
    check(x_auth_token)
    for item in TRASH.iterdir():
        if item.name == "index.json":
            continue
        if item.is_dir():
            shutil.rmtree(item)
        else:
            item.unlink()
    write_index({})
    return {"ok": True}


if __name__ == "__main__":
    print(f"Токен доступа: {TOKEN}")
    print("Сохраните его — он понадобится в приложении")
    # Сервер работает через локальный SSH-туннель, поэтому наружу его не открываем.
    uvicorn.run(app, host="127.0.0.1", port=8765)
