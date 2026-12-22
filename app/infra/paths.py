import sys
import os
from pathlib import Path

def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent.parent

def resource_path(relative_path: str) -> Path:
    external_path = app_dir() / relative_path

    if external_path.exists():
        return external_path

    bundle_dir = getattr(sys, "_MEIPASS", None)

    if bundle_dir:
        bundled_path = Path(bundle_dir) / relative_path

        if bundled_path.exists():
            return bundled_path

    return external_path

def data_dir() -> Path:
    d = app_dir() / "data"
    d.mkdir(exist_ok=True)
    return d

def user_config_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    else:
        base = Path.home() / ".config"
    d = base / "MyExplorer"
    d.mkdir(parents=True, exist_ok=True)
    return d