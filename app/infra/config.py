import json
from pathlib import Path
from .paths import user_config_dir

CONFIG_FILE = user_config_dir() / "config.json"

DEFAULTS = {
    "local_folder": str(Path.home() / "Documents"),
    "cloud_url": "",
    "cloud_token": "",
    "text_size": "normal",
    "icon_size": "medium",
    "view_mode": "list",
    "show_logo": True,
    "search_sources": {"bundled": True, "local": True, "cloud": True},
}

def _read_saved_config() -> dict:
    try:
        with CONFIG_FILE.open("r", encoding="utf-8") as file:
            data = json.load(file)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}

def load_config() -> dict:
    saved = _read_saved_config()
    cfg = {**DEFAULTS, **saved}
    sources = {**DEFAULTS["search_sources"], **(saved.get("search_sources") or {})}
    cfg["search_sources"] = {key: bool(sources.get(key, True)) for key in DEFAULTS["search_sources"]}
    if cfg.get("text_size") not in {"small", "normal", "large"}: cfg["text_size"] = "normal"
    if cfg.get("icon_size") not in {"small", "medium", "large"}: cfg["icon_size"] = "medium"
    if cfg.get("view_mode") not in {"list", "table", "tile"}: cfg["view_mode"] = "list"
    cfg["show_logo"] = bool(cfg.get("show_logo", True))
    folder = cfg.get("local_folder")
    if not isinstance(folder, str) or not Path(folder).is_dir():
        default_folder = Path(DEFAULTS["local_folder"])
        cfg["local_folder"] = str(default_folder if default_folder.is_dir() else Path.home())
    return cfg

def save_config(changes: dict):
    cfg = {**DEFAULTS, **_read_saved_config(), **changes}
    cfg["search_sources"] = {**DEFAULTS["search_sources"], **(cfg.get("search_sources") or {})}
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with CONFIG_FILE.open("w", encoding="utf-8") as file:
        json.dump(cfg, file, ensure_ascii=False, indent=2)
