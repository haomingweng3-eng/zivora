from __future__ import annotations

import hashlib
import json
import logging
import os
from pathlib import Path

from work_agent_sdk import NoSandbox, SRT, Browser, BrowserPolicy, Computer, ComputerPolicy, Workspace
from work_agent_sdk.host.files.paths import DEFAULT_DENY_READ
from work_agent_sdk.store import LocalStore

from openmuse.config import Settings
from openmuse.db import Database, User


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
            for row in self.db.execute("SELECT id, config FROM sessions").fetchall():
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

                chat = self.app_db.chat(row["id"]) if self.app_db else None
                bot_id = chat.bot_id if chat and not chat.hidden else None
                before = json.dumps(resources, sort_keys=True)
                if bot_id and (user := self.app_db.user(chat.user_id)):
                    root = _workspace_path(user, self.settings, bot_id)
                    browser["profile"] = _browser_profile(user, self.settings, bot_id)
                browser["download_dir"] = f"{root}/downloads"
                browser["headless"] = self.settings.browser_headless
                workspace = resources.get("workspace", {})
                if workspace.get("node") == node:
                    workspace["path"] = root
                if json.dumps(resources, sort_keys=True) != before:
                    self.db.execute("UPDATE sessions SET config=? WHERE id=?", (json.dumps(config), row["id"]))
                    changed += 1
        return changed


def _node(user: User, settings: Settings) -> str:
    return "local" if settings.local else user.device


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
