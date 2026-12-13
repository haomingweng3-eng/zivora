# Zivora 桌面版 · 代码审阅

这是私有学习项目的代码副本。关注点是把任务交出去以后，能否在同一段对话里改口、确认、取回文件。它不是演示脚本，也不是已部署的服务。

## 先看哪一段

- `main`：导入时的精简运行树。原工作区标签为 `a125afd`，当时已有未提交改动；这里不冒充原 Git 历史。导入前已去掉 OS 启动器、配置、二进制媒体和本地状态。为避免在新仓库中保存 SDK 的静态分析配置，导入时在共享入口中将该配置置空。
- `review/desktop-01`：本次候选，包含一笔功能提交和一笔仅清除两个测试文件尾部多余空行的提交。可从 `git diff --stat main review/desktop-01` 和 `git diff main review/desktop-01 -- web/grok/zivora-workspace.js` 开始。
- 其他 `review/*` 分支都独立从桌面候选分出。它们没有合并进候选，不能把单项测试数相加当成集成测试结果。当前说明所在分支只添加文档。

| 独立分支 | 重点 | 复查位置 |
| --- | --- | --- |
| `review/first-send-guard` | 新对话首发并发、取消、再发 | `web/grok/orca-adapter.js`、`scripts/test_workspace.cjs` |
| `review/room-mentions` | 引号、代码、邮箱中的名字不应当作群内委派 | `server/openmuse/api/chats.py`、`test_room_mentions.py` |
| `review/execution-target` | 重启、重配设备、权限或工作目录变化时，原工作不得悄悄转移 | `server/openmuse/resources.py`、`test_execution_target.py` |
| `review/skill-intent` | 一次性修改不能触发长期保存；写入需由本轮用户明确授权 | `server/openmuse/skill_intent.py`、`test_skill_intent.py` |

无需切换分支即可看单项修改，例如 `git diff review/desktop-01 review/skill-intent`。

## 真实验证范围

- 桌面候选：Node 21/21。使用真实适配器和工作区控制器，DOM、HTTP、事件由测试替身提供，不是浏览器实测。
- 候选后端：从干净 Git 树导出，断开外部网络，112 项中 110 项通过；导入基线为 83 项中 80 项通过。两个失败项均已存在于基线，没有新增失败或报错。
  - `test_outbound_policy_payload_drops_credentials_without_dropping_destination`：导入树中的网址测试输入已被脱敏，不再等同原测试目标。保留原始导入状态，未把另行调整的本地夹具混入产品差异。
  - `test_higher_priority_then_specificity_wins_within_action`：旧断言期待自动允许，当前策略要求逐次确认。未为通过测试放松策略。
- 分支复验：首发流程 Node 26/26，群组路由 Python 3/3，执行目标 Python 12/12，技能持久化 Python 4/4。每项仅在对应分支复验。
- 没有核验真实模型推理、真实浏览器像素或 Mac 部署。现有动态调用的某些图标字体不在导入集内。没有真实发信或真实设备操作。

## 安全复查

原 README 记录的是完整原工作区的启动方法，精简导入树不含那些启动脚本或环境文件。不要用此仓库覆盖日常服务。请在隔离副本、已备有依赖的环境内复验；不要加载个人密钥、邮箱、真实浏览器配置或已有数据库。

```sh
git diff --check main review/desktop-01
node --test scripts/test_workspace.cjs
PYTHONPATH=.:server python3 -B -m unittest discover -s server/tests
```

完整后端命令会如实保留上述失败。请在需要核验的分支单独运行，确认没有把测试工具与真实服务相连。[桌面交互检查](docs/review/desktop.zh-CN.md)和[委托盲测表](docs/review/delegation.zh-CN.md)仅供人工审阅，不随产品加载。
