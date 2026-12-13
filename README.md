# Zivora (知意而行)

## 桌面 02 · 私有审阅版

这是实际桌面前端和后端的精简代码，不是安装包。入口是 `web/grok/index.html` 和 `server/main.py`；本分支不含原机启动器、设备配置和部分字体。

- **同一段对话**：工作面板能定位待确认的请求，也能按文件版本查看交付物。只有原卡片能预览时才显示“打开”。
- **邮件**：测试邮箱连接失败后不自动重发。重启后原卡片仍保留最新的两万字编辑稿，未标为已发送。
- **天气与餐厅**：缺失的温度不当作 0°C，实测零度正常显示。按给定地标筛选 3 公里内的餐厅并去重，列出地图来源，不推断评分、排名或营业状态；数据不可核实时不出结果卡。

**离线验证**：Node 26/26，后端 140/142（上版 133/135）。两项已知失败来自导入时被脱敏的网址测试输入，以及旧断言要求命令自动放行、现策略仍需确认。未放宽权限。

已用同一会话核对应用入口、事件更新和重启后的卡片数据。模型、天气、地图及邮箱均用测试替身，未外发邮件。真实模型、浏览器显示和云端与本机协同尚未验收。

### 指定工作电脑的请求约束

可选 JSON 字段 `execution_target` 只用于确认当前工作电脑，**不切换设备，也不增加权限**。例如 `GET /api/device` 返回 `{"name":"user-1","target":"cloud"}` 时，可向 `POST /api/chats` 发送 `{"title":"整理资料","execution_target":"user-1"}`。请原样使用 `name`，不要使用展示位置 `cloud`，也不要传入内部配对信息。未指定时保持原有行为。

适用于新建对话、发消息、答复待处理请求、创建日程或例行任务、唤醒浏览器和打开网页邮箱的 POST 请求。字段应放在 JSON 请求体顶层。无效类型、空值、查询参数或混用 `target` 等别名返回 422；目标不符、授权变化、离线、暂停或群聊多工作区返回 409，不会退回默认设备。单项操作仍由原有工具权限检查。这里验证的是对话绑定，不是双机选路，也不保证把服务端处理或独立委派迁移到指定设备。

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
