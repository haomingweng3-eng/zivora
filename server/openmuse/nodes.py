from __future__ import annotations

from work_agent_sdk.host.files.paths import PathStyle

from openmuse.db import User
from openmuse.scoped_settings import PERSONAL, scoped
from openmuse.state import app_state

LOCAL = "local"


def local_mode() -> bool:
    return app_state().settings.local


def node_of(user: User) -> str:
    return LOCAL if local_mode() else user.device


def online(user: User) -> bool:
    state = app_state()
    if state.runner is None:
        return False
    return state.runner.nodes.is_online(node_of(user))


def _local_status() -> dict:
    import importlib.util
    import os
    import shutil
    import sys

    from work_agent_sdk.host.browser import find_executable

    modules = ["PIL"]
    missing = []
    if sys.platform.startswith("linux"):
        if not os.environ.get("DISPLAY"):
            missing.append("DISPLAY")
        if not shutil.which("xdotool"):
            missing.append("xdotool")
    else:
        modules.append("pyautogui")
        if sys.platform == "darwin":
            modules.extend(("Quartz", "AppKit"))
    missing.extend(name for name in modules if importlib.util.find_spec(name) is None)
    system = {"darwin": "macos", "win32": "windows"}.get(sys.platform, "linux")
    return {"online": True, "os": system, "screen": not missing, "browser": find_executable() is not None,
            "screen_missing": missing}


def _exposes_workspace(status: dict, path: str) -> bool:
    """Match the SDK's device path rules, without probing the filesystem."""
    workspace = status.get("workspace")
    roots = workspace.get("roots") if isinstance(workspace, dict) else None
    if not isinstance(roots, list) or not path:
        return False
    style = PathStyle(status.get("os") or "linux")
    home = status.get("home")
    if not style.is_absolute(path) and not (isinstance(home, str) and style.is_absolute(home)):
        return False
    absolute = style.absolute(path, home or "")
    return any(
        isinstance(root, dict) and isinstance(root.get("path"), str)
        and style.is_absolute(root["path"]) and style.inside(absolute, root["path"])
        for root in roots
    )


async def device_snapshot(user: User) -> dict:
    """Describe only this account's configured target. Never switch nodes implicitly."""
    from openmuse.mac_driver import installed
    state = app_state()
    settings = state.settings
    local = settings.local
    target = "local" if local else getattr(settings, "device_location", "paired")
    if not local and target not in ("cloud", "lima"):
        target = "paired"
    paired = local or user.device_paired_at is not None
    status = {}
    if paired and state.runner is not None:
        if local:
            status = _local_status()
        else:
            status = (await state.runner.nodes.status()).get(node_of(user)) or {}
    connected = bool(status.get("online") and online(user))
    connection = "unpaired" if not paired else "offline" if not connected else "paused" if status.get("paused") else "online"
    ready = connection == "online"
    root = getattr(settings, "workspace_path", "") or ""
    workspace = f"{root}/{user.device}" if local and root else root
    capabilities = {
        "apps": bool(local and ready and installed() and scoped(user.settings, PERSONAL, "computer", True)
                     and not scoped(user.settings, PERSONAL, "computer_suspended", False)),
        "browser": bool(ready and status.get("browser") and scoped(user.settings, PERSONAL, "browser", True)),
        "screen": bool(ready and status.get("screen") and scoped(user.settings, PERSONAL, "computer", True)
                       and not scoped(user.settings, PERSONAL, "computer_suspended", False)),
        "workspace": bool(ready and workspace and scoped(user.settings, PERSONAL, "workspace", True)
                          and (local or _exposes_workspace(status, workspace))),
    }
    info = {key: status.get(key) for key in ("os", "screen", "browser", "paused", "last_seen")}
    info["online"] = connected
    if local and status.get("screen_missing"):
        info["screen_missing"] = status["screen_missing"]
    manifest = status.get("workspace")
    info["workspace_roots"] = manifest.get("roots") if isinstance(manifest, dict) else None
    return {"target": target, "connection": connection, "online": connected, "capabilities": capabilities,
            "workspace": workspace, "info": info}
