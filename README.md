# Q03 · A2A-mini 双 Agent 活动预算核算

**18 人原方案不可执行。** 固定费用 800 元，加上 18 人 × 20 元，合计 **1,160 元**，超过 1,100 元上限 **60 元**。保留全部人员需追加 60 元；预算不变时最多安排 15 人，减少 3 人后正好用完预算。

项目采用 **A2A-mini / A2A-inspired** 简化 HTTP 协作。两个规则型 Agent 独立运行，使用 JSON 能力描述与真实的本机 HTTP 请求。未使用 A2A SDK，不声明完整协议兼容。

## 一键演示

下载并解压仓库，在包含 `start_demo.py` 的目录打开终端。使用 Python 3.10+，无需安装依赖、配置密钥或连接外网。

```bash
python start_demo.py
```

1. 启动器让操作系统分配两个空闲端口，核对服务身份，自动提交 18 人、1,100 元的任务。终端打印两端 PID、地址和完整结论，浏览器打开 Planner 页面。若浏览器未自动打开，访问终端打印的 Planner 地址即可。
2. 在网页把人数改为 **15**，点「发起核算」。成本应为 1,100 元，结余为 0，判定可执行。点「恢复题设」再次发起 18 人核算，确认结论相同且 Trace ID 更新。
3. 可查看 Agent Card、展开 JSON 或下载本次结果。按 Ctrl+C 关闭启动器和两个服务。每次启动单独写入 `runs/日期时间-编号/`，两端日志分别追加，`result.json` 保存最近一次成功结果。

![标准场景真实浏览器截图，可点击放大](evidence/01-budget.png)

### 无界面运行与回归测试

```bash
python start_demo.py --once
python start_demo.py --once --people 15 --budget 1100
python test_demo.py
python verify_evidence.py
```

前两条分别实跑一次并退出。第三条启动真实进程，执行六组集成测试，覆盖能力发现、标准核算、重复请求与临界值、预算结余与不足、非法输入、Analyst 离线。第四条离线核对随附的两份日志和结果文件。若要保持 HTTP 服务运行且不自动打开浏览器，使用 `python start_demo.py --no-browser`。

## 两个 Agent 怎样交接

| 步骤 | 发起方与接口 | 实际动作 |
| --- | --- | --- |
| 1 | 浏览器或启动器 → Planner · `POST /plan` | 提交人数与预算，Planner 为本次请求分配 Trace ID。 |
| 2 | Planner → Analyst · `GET /.well-known/agent-card.json` | 读取 [能力描述](agent_card.json) 与运行时身份，查找 `budget.check` 技能和任务路径。 |
| 3 | Planner → Analyst · `POST /tasks` | 传递同一组参数和 `X-Trace-Id`。Analyst 计算成本、是否超支、差额和最大人数。 |
| 4 | Analyst → Planner → 调用方 | Planner 校验返回的标识、服务身份与金额关系，再给出执行建议。 |

[Planner](planner.py) 不导入 [Analyst](analyst.py) 的核算代码。[公共模块](common.py) 只提供 HTTP、参数校验与日志等基础设施。[网页](index.html) 从 Planner 获取结果。人数为 1 至 1,000,000 的整数，预算为 0 至 1,000,000,000 的整数元。参数错误返回 400，Analyst 无法联络或交接校验失败返回 502，不把历史结果当作新答复。

### 分开启动与手动触发

在两个终端分别启动以下服务，先启动 Analyst，再启动 Planner。

```bash
python analyst.py --port 8701
```

```bash
python planner.py --port 8700 --analyst-port 8701
```

访问 <http://127.0.0.1:8700/>，点「发起核算」。也可在同目录第三个终端执行以下命令，实际向 Planner 发送 HTTP 请求。

```bash
python -c "from common import request; print(request(8700, '/plan', dict(people=18, budget=1100)))"
```

两端均支持 `GET /health`。独立启动时，日志和结果写入 `runs/manual/`。可在 Analyst 终端按 Ctrl+C 后重发请求，观察 Planner 的 502 响应，再重启 Analyst 恢复服务。演示只绑定 127.0.0.1，不调用报名、支付或业务网站。

## 真实执行证据

下表记录同一对服务的三次网页交互。Planner 的 PID 为 19504，端口为 54152；Analyst 的 PID 为 34776，端口为 54150。重新启动时这组数值会变化。

| 实际操作 | 成本 | 判定 | Trace ID 前八位 |
| --- | ---: | --- | --- |
| [核算 18 人](evidence/01-budget.png) | 1,160 元 | 超支 60 元 | `04af4e5a` |
| [改为 15 人](evidence/02-limit.png) | 1,100 元 | 可执行，结余 0 元 | `8512a763` |
| [恢复 18 人](evidence/03-repeat.png) | 1,160 元 | 再次超支 60 元 | `a42b5379` |

在 [Planner 日志](evidence/planner.jsonl) 和 [Analyst 日志](evidence/analyst.jsonl) 中搜索同一个编号，可对照 Planner 的 `send/receive` 与 Analyst 的 `request/response`。两次 HTTP 交互均返回 200。[最终结果](evidence/result.json) 对应第三张截图。原始日志均采用 UTF-8 JSON Lines 格式，每行一个事件。

## 实际遇到的问题与处理

在 Windows 虚拟环境中，启动器拿到的 PID 可能属于 Python 转发进程，导致第一次按父进程记录校验时误报身份不匹配。改为让服务绑定端口后自行报告 PID，再用 HTTP 健康检查核对身份，并通过关闭管道通知服务退出。修复后在虚拟环境复跑了三次网页核算，日志中的服务身份保持一致。

## 使用的工具

开发使用 OpenAI Codex 辅助编写与排错，使用 Playwright 驱动 Chrome 完成网页验证和截图。运行时使用 Python 标准库中的 `subprocess`、`http.server`、`http.client`、`json` 和 `unittest` 等模块，以及浏览器原生 HTML、CSS 和 JavaScript。运行和测试无需外部模型、Playwright 或其他第三方包。
