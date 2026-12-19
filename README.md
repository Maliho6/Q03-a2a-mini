# Q03 · 两个 Agent 如何交接一笔预算

**18 人需 1,160 元，超过 1,100 元上限 60 元。** Planner 给出两种选择。保留预算就减至 15 人，保留 18 人就把预算提高到 1,160 元。点击任一方案都会重新通过 HTTP 委派给 Analyst 核算。

**[观看或下载 45 秒实测录屏](evidence/demo.mp4)**　　[查看断线实验截图](evidence/05-recovery.png)　　[查看原始实验记录](evidence/recovery.json)

## 一条命令复现

解压后进入有 `start_demo.py` 的项目根目录。使用 Python 3.10+，仅依赖标准库，无需联网、密钥或外部模型。

```bash
python start_demo.py
```

启动器创建两个独立的本地服务，自动选择端口并通过 HTTP 核对身份。首次核算后终端打印 JSON，浏览器打开 Planner 页面。如果浏览器未自动打开，复制终端中的 Planner 地址即可。按 Ctrl+C 关闭本次演示。

| 在网页上操作 | 应观察到的结果 |
| --- | --- |
| 打开演示 | 800 + 20 × 18 = 1,160 元。原方案不可执行，超支 60 元。 |
| 点击「改为 15 人 重算」 | 费用 1,100 元，结余 0 元，可执行。 |
| 点击「恢复题设」 | 再次超支 60 元，Trace ID 与第一次不同。 |
| 点击「增至 ¥1,160 重算」 | 保留 18 人，预算正好覆盖费用。 |
| 点击「运行断线实验」 | 以原题参数连续请求三次。Planner 始终在线，Analyst 停机期间返回 502，重启后核算成功。 |

![同一轮演示的预算结果、进程信息、断线恢复和七次请求](evidence/05-recovery.png)

## 怎样确认确实有两个进程

本项目采用 **A2A-mini / A2A-inspired** 简化 HTTP 协作，未使用 A2A SDK，不声明完整协议兼容。Planner 与 Analyst 是两个规则型 Agent，均可单独启动。

1. 浏览器或启动器向 Planner 发起 `POST /plan`，请求体为 `{"people":18,"budget":1100}`。Planner 分配 Trace ID。
2. [Planner](planner.py) 通过 `GET /.well-known/agent-card.json` 读取 [Analyst 的 Agent Card](agent_card.json) 和进程身份，查找 `budget.check` 技能，取出接口路径。
3. Planner 通过 `POST /tasks` 发送核算参数，沿用同一个 `X-Trace-Id`。[Analyst](analyst.py) 计算费用并返回 `cost=1160`、`over_budget=true`、`over_by=60` 和 `max_people=15`。
4. Planner 校验身份、请求编号和费用明细，给出建议。网页展示两端 PID、端口、各阶段耗时及原始 JSON。改变人数或预算并重新提交，每次都有独立请求记录。

断线实验由[启动器](start_demo.py)负责。它向同一个 Planner 真实发送三次 `POST /plan`，其间只关闭自己创建的 Analyst 子进程，并在原端口重新启动它。父子进程管道只用于启动、停止和实验控制，预算请求与响应均走 HTTP。实验按钮仅在启动器管理的本机页面中启用。**502 是第二次请求的预期结果**，此时 Planner 不会用上一次成功的数字代替新结果。

### 一次实测的完整记录

本轮 Planner 使用 PID 36284、端口 64725，Analyst 使用端口 64721。两端均只监听 127.0.0.1。表中为本轮实测值，重新运行时进程号、端口、请求编号与耗时可能变化。

| 操作与截图 | 请求编号前八位 | Analyst PID | Planner 响应 |
| --- | --- | ---: | --- |
| [原题 18 人](evidence/01-budget.png) | `025d1bd4` | 8640 | 200，超支 60 元 |
| [预算不变，15 人](evidence/02-limit.png) | `aa11b34f` | 8640 | 200，可执行 |
| [恢复题设](evidence/03-repeat.png) | `bde443fa` | 8640 | 200，超支 60 元 |
| [人数不变，追加 60 元](evidence/04-raise.png) | `8780db8b` | 8640 | 200，可执行 |
| [实验第一步，正常](evidence/05-recovery.png) | `c16e4f2c` | 8640 | 200，超支 60 元 |
| 实验第二步，停机 | `299a3609` | 无 | 502，无核算结果 |
| 实验第三步，恢复 | `05e9c0d4` | 37196 | 200，超支 60 元 |

在 [Planner 日志](evidence/planner.jsonl) 和 [Analyst 日志](evidence/analyst.jsonl) 中搜索同一编号，核对 `send/receive` 与 `request/response`。停机时的编号只能在 Planner 端查到。对照 [三次实验响应](evidence/recovery.json) 与 [最后一次成功结果](evidence/result.json) 即可复核。

每次一键启动都会写入新的 `runs/日期时间-编号/`，保留两端 JSONL 日志、最近一次成功的 `result.json` 和实验完成时的 `recovery.json`。页面只显示最近 12 次请求。随附的 `evidence/` 是录屏当次的证据，重新运行不会覆盖它。

## 命令行与自动验证

```bash
python start_demo.py --once
python start_demo.py --once --people 15 --budget 1100
python test_demo.py
python verify_evidence.py
```

- 前两条分别实跑一个请求后退出。加 `--no-browser` 并去掉 `--once` 可保持服务运行而不自动打开浏览器。
- [九组测试](test_demo.py)覆盖进程分离、能力发现、核算与日志、重复请求、预算边界、输入校验、替代方案、真实停机与恢复、错误文字结论检测。测试把临时输出与演示证据分开。
- [离线证据校验](verify_evidence.py)独立复算提交的七次请求，核对进程身份、双端日志、数值、文字建议、替代方案和停机期间的错误响应。成功时输出七行 OK。

### 手动分开启动

在终端一执行 `python analyst.py --port 8701`，在终端二执行 `python planner.py --port 8700 --analyst-port 8701`。然后访问 <http://127.0.0.1:8700/> 并点击「发起核算」，或在第三个终端执行以下请求。

```bash
python -c "from common import request; print(request(8700, '/plan', dict(people=18, budget=1100)))"
```

两端均提供 `GET /health`。手动模式写入 `runs/manual/`，可在终端一按 Ctrl+C 停止 Analyst，重发请求，再单独重启 Analyst 验证恢复。输入范围为 1 至 1,000,000 人、0 至 1,000,000,000 整数元。非法参数返回 400，Analyst 无法联络或交接校验失败返回 502。

## 遇到的问题与处理

Windows 虚拟环境的启动器 PID 有时属于 Python 转发进程，最初直接比较进程号会误报身份不匹配。改为让服务绑定端口后报告自身 PID，再用 HTTP 健康检查核对。修复后，实测中 Planner 的 PID 全程不变，Analyst 在同一端口重新启动后获得新 PID。

## 工具与依赖

开发由 OpenAI Codex 辅助编写与排错。运行与测试使用 Python 标准库，包括 `subprocess`、`http.server`、`http.client`、`json`、`threading` 与 `unittest`。本地页面使用原生 HTML、CSS 和 JavaScript。Playwright 驱动 Chrome 进行真实操作、截图和录屏，FFmpeg 用于转码并在画面下方添加字幕。评阅人无需安装录制工具。演示不访问真实报名、支付或业务网站。
