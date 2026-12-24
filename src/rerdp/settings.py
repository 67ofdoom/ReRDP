"""Per-user settings (~/.config/rerdp/settings.json). Never touched by updates."""
import json
import os
import tempfile

from .webhook import DEFAULTS as WEBHOOK_DEFAULTS, config as webhook_config

CONFIG_DIR = os.environ.get("RERDP_CONFIG_DIR") or os.path.join(
    os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "rerdp")
PATH = os.path.join(CONFIG_DIR, "settings.json")
DEFAULTS = {"allow_short_passwords": False, "save_logs": True, "auto_restart": False, "clipboard": {}, "autostart": {}, "gpu": {},
             "game_gpu": {}, "theme": "mono", "theme_version": 0, "preview_pause_focus": True, "preview_interval": 3,
             "webhook": WEBHOOK_DEFAULTS,
             "defaults": {"gpu": "auto", "autostart": {
                 "cordial": {"enabled": False, "delay": 3},
                 "revo": {"enabled": False, "delay": 45}}},
             "changelog_seen": "", "eula_seen": False, "diagnostics_asked": False, "install_id": "",
             "log_alias": ""}


def load():
    try:
        with open(PATH) as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    out = dict(DEFAULTS, **{k: v for k, v in data.items() if k in DEFAULTS})
    out["auto_restart"] = out["auto_restart"] is True
    if not isinstance(out["theme"], str):
        out["theme"] = DEFAULTS["theme"]
    if not isinstance(out["changelog_seen"], str):
        out["changelog_seen"] = ""
    for k in ("clipboard", "autostart", "gpu", "game_gpu"):
        if not isinstance(out[k], dict):
            out[k] = {}
    defaults = out.get("defaults") if isinstance(out.get("defaults"), dict) else {}
    apps = {}
    for app_id, fallback in (("cordial", 3), ("revo", 45)):
        saved = (defaults.get("autostart") or {}).get(app_id) or {}
        apps[app_id] = {"enabled": bool(saved.get("enabled", False)),
                        "delay": int(saved.get("delay", fallback))}
    out["defaults"] = {"gpu": defaults.get("gpu", "auto") if isinstance(defaults.get("gpu"), str) else "auto",
                       "autostart": apps}
    out["webhook"] = webhook_config(out["webhook"])
    out["preview_pause_focus"] = out["preview_pause_focus"] is not False
    out["eula_seen"] = out["eula_seen"] is True
    out["diagnostics_asked"] = out["diagnostics_asked"] is True
    out["install_id"] = out["install_id"] if isinstance(out["install_id"], str) else ""
    out["log_alias"] = out["log_alias"] if isinstance(out["log_alias"], str) else ""
    if out["preview_interval"] not in (2, 3, 5, 10):
        out["preview_interval"] = 3
    return out


def save(settings):
    os.makedirs(os.path.dirname(PATH), mode=0o700, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".settings-", dir=os.path.dirname(PATH))
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(settings, f, indent=2)
        os.replace(tmp, PATH)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
