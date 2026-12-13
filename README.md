# Zivora (知意而行)

自包含的可运行仓库，汇总了前端界面、OpenMuse 后端服务、WorkAgentSDK 运行时与桌面启动脚本。

## 目录结构

- `web/` — 前端静态资源（`grok/`、原生卡片资源、`airlines/`、`connectors/`、`memory.html`、`skills.html`）
- `server/` — OpenMuse FastAPI / Hypercorn 后端与单元测试（`server/tests/`）
- `work_agent_sdk/` — WorkAgentSDK 运行时与设备/浏览器工具链
- `device/` — 工作电脑设备端示例配置
- `scripts/` — 启动脚本（`start_demo_18875.sh`、`Zivora.command`、`start_screen.sh`）

## 快速运行

需要 Python 3.11+ 环境（默认复用 `~/.orca/api.env` 配置和工作区 `.venv` 或当前环境 `python3`）：

```bash
bash scripts/start_demo_18875.sh
```

或直接运行桌面启动脚本：

```bash
bash scripts/Zivora.command
```

运行单元测试：

```bash
PYTHONPATH="$PWD:$PWD/server" python3 -m pytest server/tests
```
