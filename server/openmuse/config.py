from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key.strip(), value)


def _list(name: str, default: str) -> list[str]:
    return [item.strip() for item in os.environ.get(name, default).split(",") if item.strip()]


def _bool(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Settings:
    model: str
    model_api: str
    dashscope_base_url: str | None
    compatible_base_url: str
    thinking: str

    data_dir: Path

    public_url: str | None

    timezone: str

    workspace_path: str

    node: str

    sandbox_network: list[str]
    sandbox_deny_home: bool

    browser_deny: list[str]
    browser_headless: bool

    computer_deny: list[str]

    browser_private_hosts: list[str] = field(default_factory=list)
    files_only: bool = False
    max_upload_bytes: int = 20 * 1024 * 1024
    api_key: str | None = None
    thinking_format: str | None = None
    app_name: str = "语指事成"
    # MCP subprocesses run on the Mac runner, independently of Lima's workspace/SRT.
    # Deployment description only; pairing and live capabilities remain authoritative.
    device_location: str = "paired"
    mcp_memory: bool = False
    mcp_fetch: bool = False
    mcp_search: bool = False
    mcp_search_provider: str = "ddgs"
    mcp_search_backend: str = "yahoo"
    tavily_api_key: str | None = field(default=None, repr=False)
    mcp_runtime_dir: Path = field(default_factory=lambda: Path.home() / ".local/share/openmuse/mcp")
    mcp_node: str = "node"
    mcp_fetch_allowed_hosts: list[str] = field(default_factory=list)
    mcp_fetch_allow_private_ips: bool = False
    adaptive_thinking: bool = False

    @property
    def flash_effort(self) -> str | None:
        if not self.deepseek_flash:
            return None
        return "auto" if self.adaptive_thinking else self.thinking

    @property
    def deepseek_flash(self) -> bool:
        return (self.model_api in ("compatible", "openai") and self.model == "deepseek-flash"
                and self.compatible_base_url.rstrip("/") in ("https://api.deepseek.com", "https://api.deepseek.com/v1"))

    @property
    def downloads_path(self) -> str:
        return f"{self.workspace_path}/downloads"

    @property
    def local(self) -> bool:
        return self.node == "local"

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def runner_dir(self) -> Path:
        return self.data_dir / "runner"

    @property
    def database(self) -> Path:
        return self.data_dir / "openmuse.db"


def _node(value: str) -> str:
    value = value.strip().lower() or "device"
    if value not in ("device", "local"):
        raise ValueError(f"OPENMUSE_NODE must be device or local, not {value!r}")
    return value


def _resolve_api_key() -> str | None:
    for env_name in ("OPENMUSE_API_KEY", "OPENAI_API_KEY", "DEEPSEEK_API_KEY", "GEMINI_API_KEY", "DASHSCOPE_API_KEY"):
        value = (os.environ.get(env_name) or "").strip()
        if value:
            return value
    return None


def load_settings() -> Settings:
    _load_dotenv(SERVER_DIR / ".env")
    _load_dotenv(Path.home() / ".orca" / "api.env")
    data_dir = Path(os.path.expanduser(os.environ.get("OPENMUSE_DATA_DIR", str(SERVER_DIR / "data")))).resolve()
    compatible_base_url = (
        os.environ.get("OPENMUSE_BASE_URL")
        or os.environ.get("DASHSCOPE_COMPATIBLE_URL")
        or "https://dashscope.aliyuncs.com/compatible-mode/v1"
    ).strip()
    default_thinking_format = ("enable_thinking" if "dashscope.aliyuncs.com" in compatible_base_url else "thinking_type" if "api.deepseek.com" in compatible_base_url else None)
    thinking_format = (os.environ.get("OPENMUSE_THINKING_FORMAT") or "").strip() or default_thinking_format
    settings = Settings(
        model=os.environ.get("OPENMUSE_MODEL", "qwen3.7-plus"),
        model_api=os.environ.get("OPENMUSE_MODEL_API", "dashscope"),
        dashscope_base_url=os.environ.get("DASHSCOPE_BASE_URL") or None,
        compatible_base_url=compatible_base_url,
        thinking=os.environ.get("OPENMUSE_THINKING", "off"),
        data_dir=data_dir,
        public_url=(os.environ.get("OPENMUSE_PUBLIC_URL") or "").rstrip("/") or None,
        timezone=os.environ.get("OPENMUSE_TIMEZONE", "Asia/Shanghai"),
        workspace_path=os.environ.get("OPENMUSE_DEVICE_WORKSPACE", "~/OpenMuse/workspace").rstrip("/"),
        node=_node(os.environ.get("OPENMUSE_NODE", "device")),
        device_location=os.environ.get("OPENMUSE_DEVICE_LOCATION", "paired").strip().lower(),
        sandbox_network=_list("OPENMUSE_SANDBOX_NETWORK", "pypi.org,files.pythonhosted.org"),
        sandbox_deny_home=_bool("OPENMUSE_SANDBOX_DENY_HOME", True),
        browser_deny=_list("OPENMUSE_BROWSER_DENY", ""),
        browser_private_hosts=_list("OPENMUSE_BROWSER_PRIVATE_HOSTS", ""),
        files_only=_bool("OPENMUSE_FILES_ONLY", False),
        browser_headless=_bool("OPENMUSE_BROWSER_HEADLESS", True),
        computer_deny=_list("OPENMUSE_COMPUTER_DENY", ""),
        api_key=_resolve_api_key(),
        thinking_format=thinking_format,
        app_name=(os.environ.get("OPENMUSE_APP_NAME") or "语指事成").strip() or "语指事成",
        mcp_memory=_bool("OPENMUSE_MCP_MEMORY", False),
        mcp_fetch=_bool("OPENMUSE_MCP_FETCH", False),
        mcp_search=_bool("OPENMUSE_MCP_SEARCH", False),
        mcp_search_provider=os.environ.get("OPENMUSE_MCP_SEARCH_PROVIDER", "ddgs").strip().lower(),
        mcp_search_backend=os.environ.get("OPENMUSE_MCP_SEARCH_BACKEND", "yahoo").strip().lower(),
        tavily_api_key=os.environ.get("TAVILY_API_KEY") or None,
        mcp_runtime_dir=Path(os.path.expanduser(os.environ.get("OPENMUSE_MCP_RUNTIME_DIR", "~/.local/share/openmuse/mcp"))).resolve(),
        mcp_node=os.environ.get("OPENMUSE_MCP_NODE", "node"),
        mcp_fetch_allowed_hosts=_list("OPENMUSE_MCP_FETCH_ALLOWED_HOSTS", ""),
        mcp_fetch_allow_private_ips=_bool("OPENMUSE_MCP_FETCH_ALLOW_PRIVATE_IPS", False),
    )
    if settings.deepseek_flash and os.environ.get("ZIVORA_DESKTOP") == "1":
        from dataclasses import replace
        level = os.environ.get("ZIVORA_THINKING") or "auto"
        return replace(settings, thinking="low" if level == "auto" else level, adaptive_thinking=level == "auto")
    return settings
