from __future__ import annotations

import hashlib
import json
import logging
import os
from pathlib import Path

from work_agent_sdk import NoSandbox, SRT, Browser, BrowserPolicy, Computer, ComputerPolicy, ToolError, Workspace
from work_agent_sdk.core.results import SessionRecord
from work_agent_sdk.host.files.paths import DEFAULT_DENY_READ
from work_agent_sdk.store import LocalStore

from openmuse.config import Settings
from openmuse.db import Database, User
from openmuse.scoped_settings import PERSONAL, scoped
from openmuse.state import app_state


class OpenMuseStore(LocalStore):
    """Align persisted Orca browser paths before the Runner attaches to a device."""

    def __init__(self, settings: Settings, app_db: Database | None = None) -> None:
        super().__init__(settings.runner_dir)
        self.settings = settings
        self.app_db = app_db

    async def last_seq(self, session_id: str) -> int:
        def run() -> int:
            row = self.db.execute("SELECT last_seq FROM sessions WHERE id=?", (session_id,)).fetchone()
            return int(row[0] or 0) if row else 0

        return await self._run(run)

    async def open(self) -> None:
        await super().open()
        try:
            count = await self._run(self._migrate_browser_paths)
        except BaseException:
            await self.close()
            raise
        if count:
            logging.getLogger("openmuse").info("Updated workspace paths for %s saved browser sessions", count)

    def _migrate_browser_paths(self) -> int:
        changed = 0
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            for row in self.db.execute("SELECT id, root_id, config FROM sessions").fetchall():
                config = json.loads(row["config"])
                resources = config.get("resources", {})
                browser = resources.get("browser", {})
                node = browser.get("node") or ""
                if not (browser.get("profile") or "").startswith("openmuse-"):
                    continue
                if not self.settings.local and node.startswith("user-") and node[5:].isdigit():
                    root = self.settings.workspace_path
                elif self.settings.local and node == "local":
                    user_id = config.get("metadata", {}).get("user_id")
                    if not isinstance(user_id, int):
                        continue
                    root = f"{self.settings.workspace_path}/user-{user_id}"
                else:
                    continue

                before = json.dumps(resources, sort_keys=True)
                # Only migrate legacy paths. A new default must not redirect
                # an existing task's files, downloads or login profile.
                if "execution_target" not in config.get("metadata", {}):
                    # Child sessions have no independent chat row.
                    chat = self.app_db.chat(row["root_id"] or row["id"]) if self.app_db else None
                    bot_id = chat.bot_id if chat and not chat.hidden else None
                    if bot_id and (user := self.app_db.user(chat.user_id)):
                        root = _workspace_path(user, self.settings, bot_id)
                        browser["profile"] = _browser_profile(user, self.settings, bot_id)
                    browser["download_dir"] = f"{root}/downloads"
                    workspace = resources.get("workspace", {})
                    if workspace.get("node") == node:
                        workspace["path"] = root
                browser["headless"] = self.settings.browser_headless
                if json.dumps(resources, sort_keys=True) != before:
                    self.db.execute("UPDATE sessions SET config=? WHERE id=?", (json.dumps(config), row["id"]))
                    changed += 1
        return changed


def _node(user: User, settings: Settings) -> str:
    return "local" if settings.local else user.device


def execution_target(user: User, settings: Settings) -> dict:
    # Device names are stable per user, not per device. Re-pairing the same
    # name must not silently grant an earlier task access to the new machine.
    return {"node": _node(user, settings), "paired_at": None if settings.local else user.device_paired_at}


def same_target(metadata: dict, user: User, settings: Settings) -> bool:
    if metadata.get("user_id") != user.id or metadata.get("node") != settings.node:
        return False
    # Old local sessions have an unambiguous node. Never guess the pairing
    # generation of a legacy remote session, or auto-adopt a first pairing.
    if "execution_target" not in metadata:
        return settings.local
    return metadata["execution_target"] == execution_target(user, settings)


def guard_resource(record: SessionRecord, name: str) -> None:
    """Check the persisted session/child target, not just today's default."""
    if name not in {"browser", "workspace", "computer"}:
        return
    state = app_state()
    config = record.config
    resource = config.resources[name]
    metadata = config.metadata
    chat = state.db.chat(record.root_id)
    user = state.db.user(chat.user_id) if chat else None
    mismatch = ToolError("这条任务原来绑定的工作电脑已变更。请新建对话，不要自动改用其他电脑。", code="target_changed")
    if user is None or metadata.get("user_id") != user.id:
        raise mismatch
    if job := metadata.get("delegation_job"):
        # Delegations already use a dedicated, local-only workspace even
        # when normal chats run on a paired device. Do not remap it.
        path = state.settings.data_dir / "delegation-workspaces" / str(user.id) / job
        if not (chat.hidden and name == "workspace" and resource.get("node") == "local"
                and resource.get("path") == str(path.resolve())):
            raise mismatch
        return

    settings = state.settings
    if not same_target(metadata, user, settings) or resource.get("node") != _node(user, settings):
        raise mismatch
    if not settings.local and user.device_paired_at is None:
        raise ToolError("尚未配对工作电脑。配对后请新建对话。", code="target_unpaired")
    if not state.runner or not state.runner.nodes.is_online(resource["node"]):
        raise ToolError("原工作电脑离线，请等待它重新上线。", code="node_offline")
    if not scoped(user.settings, PERSONAL, name, True) or not user.settings.get(name, True) or (
        name == "computer" and scoped(user.settings, PERSONAL, "computer_suspended", False)
    ):
        raise ToolError("这台工作电脑当前未授权使用此功能。", code="resource_disabled")
    bot_id = None if chat.hidden else chat.bot_id
    root = _workspace_path(user, settings, bot_id)
    if ((name == "workspace" and resource.get("path") != root)
            or (name == "browser" and resource.get("download_dir") != f"{root}/downloads")):
        raise ToolError("原工作区已变更，请新建对话。", code="workspace_changed")
    if name == "browser" and resource.get("profile") != _browser_profile(user, settings, bot_id):
        raise ToolError("原浏览器配置已变更，请新建对话。", code="browser_changed")


def _workspace_path(user: User, settings: Settings, bot_id: str | None = None) -> str:
    root = f"{settings.workspace_path}/{user.device}" if settings.local else settings.workspace_path
    return f"{root}/bots/{bot_id}" if bot_id else root


def local_srt_binary() -> str:
    # A Python subtitle CLI is also named srt on macOS.
    managed = Path.home() / ".local/share/openmuse/sandbox/node_modules/.bin/srt"
    return os.environ.get("OPENMUSE_LOCAL_SRT") or (str(managed) if managed.is_file() else "srt")


def workspace_for(user: User, settings: Settings, bot_id: str | None = None) -> Workspace:
    deny_read = [*DEFAULT_DENY_READ, settings.workspace_path.rsplit("/", 1)[0] + "/audit.jsonl", "~/.openmuse",
                 str(settings.data_dir / "delegation-workspaces")]
    if settings.sandbox_deny_home:
        deny_read.append("~")

    sandbox_settings: dict = {}
    if settings.local:
        sandbox_settings = {
            "network": {
                "deniedDomains": [
                    "169.254.169.254",
                    "metadata.google.internal",
                    "metadata.azure.com",
                    "100.100.100.200",
                ],
                "allowLocalBinding": False,
                "allowAllUnixSockets": False,
            },
            "filesystem": {"allowGitConfig": False},
        }

    return Workspace(
        _workspace_path(user, settings, bot_id),
        node=_node(user, settings),
        sandbox=NoSandbox() if settings.files_only else SRT(
            binary=local_srt_binary() if settings.local else "srt",
            network=list(settings.sandbox_network),
            deny_read=deny_read,
            protect=[".agents/", ".claude/", ".openmuse/"],
            settings=sandbox_settings,
        ),
    )


def _browser_profile(user: User, settings: Settings, bot_id: str | None) -> str:
    generation = int(user.settings.get("browser_profile") or 1)
    base = f"openmuse-{user.id}-{generation}" if settings.local else f"openmuse-{generation}"
    if settings.local and settings.files_only:
        # Independent demo databases reuse user and bot IDs. Keep their Chrome
        # processes, login state and network policies separate across restarts.
        scope = f"{settings.data_dir.resolve()}:{user.id}:{generation}:{bot_id or ''}"
        return "openmuse-demo-" + hashlib.sha256(scope.encode()).hexdigest()[:32]
    return f"{base}-{bot_id}" if bot_id else base


def browser_for(user: User, settings: Settings, bot_id: str | None = None) -> Browser:
    return Browser(
        node=_node(user, settings),
        profile=_browser_profile(user, settings, bot_id),
        policy=BrowserPolicy.standard(
            deny=list(settings.browser_deny),
            private=list(settings.browser_private_hosts) or False,
            enable=["file_upload"],
        ),
        headless=settings.browser_headless,
        download_dir=f"{_workspace_path(user, settings, bot_id)}/downloads",
    )


def computer_for(user: User, settings: Settings) -> Computer:
    return Computer(
        node=_node(user, settings),
        policy=ComputerPolicy.standard(
            deny=list(settings.computer_deny) or None,
            system_keys="ask",
            hold="turn",
        ),
    )


def session_resources(user: User, settings: Settings, bot_id: str | None = None) -> dict:
    return {
        "workspace": workspace_for(user, settings, bot_id),
        "browser": browser_for(user, settings, bot_id),
        "computer": computer_for(user, settings),
    }
