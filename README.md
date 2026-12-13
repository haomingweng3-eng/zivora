# Zivora (知意而行)

## 桌面 02 · 私有审阅版

这是实际桌面前端和后端的精简代码，不是安装包。入口是 `web/grok/index.html` 和 `server/main.py`；本分支不含原机启动器、设备配置和部分字体。

- **同一段对话**：工作面板能定位待确认的请求，也能按文件版本查看交付物。只有原卡片能预览时才显示“打开”。
- **邮件**：测试邮箱连接失败后不自动重发。重启后原卡片仍保留最新的两万字编辑稿，未标为已发送。
- **天气与餐厅**：缺失的温度不当作 0°C，实测零度正常显示。按给定地标筛选 3 公里内的餐厅并去重，列出地图来源，不推断评分、排名或营业状态；数据不可核实时不出结果卡。

**离线验证**：Node 26/26，后端 140/142（上版 133/135）。两项已知失败来自导入时被脱敏的网址测试输入，以及旧断言要求命令自动放行、现策略仍需确认。未放宽权限。

已用同一会话核对应用入口、事件更新和重启后的卡片数据。模型、天气、地图及邮箱均用测试替身，未外发邮件。真实模型、浏览器显示和云端与本机协同尚未验收。

<details>
<summary>原工作区说明（以下启动命令不适用于本精简副本）</summary>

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

</details>
