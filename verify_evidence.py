"""Check captured HTTP events on both sides, without starting a server."""
import json
from pathlib import Path

EVIDENCE = Path(__file__).resolve().parent / "evidence"


def rows(name):
    return [json.loads(line) for line in
            (EVIDENCE / name).read_text(encoding="utf-8").splitlines()]


def verify():
    planner, analyst = rows("planner.jsonl"), rows("analyst.jsonl")
    plans = [r for r in planner if r["event"] == "request" and r["path"] == "/plan"]
    if len({r["trace_id"] for r in plans}) != 3 or len(plans) != 3:
        raise ValueError("应有三个不同的核算请求")
    for req, people in zip(plans, [18, 15, 18]):
        trace = req["trace_id"]
        p = [r for r in planner if r["trace_id"] == trace]
        a = [r for r in analyst if r["trace_id"] == trace]
        if [r["event"] for r in p] != ["request", "send", "receive", "send", "receive", "response"]:
            raise ValueError(f"{trace} Planner 事件不完整")
        if [r["event"] for r in a] != ["request", "response"] * 2:
            raise ValueError(f"{trace} Analyst 事件不完整")
        report = p[-1]["body"]
        result = report["result"]
        for log, identity in [(p, report["planner"]), (a, result["analyst"])]:
            if not all(all(r[k] == identity[k] for k in ("pid", "port", "agent")) for r in log):
                raise ValueError(f"{trace} 进程信息不一致")
        cost = 800 + people * 20
        checks = [
            req["pid"] != a[0]["pid"], req["port"] != a[0]["port"],
            p[1]["path"] == a[0]["path"] == "/.well-known/agent-card.json",
            p[2]["body"] == a[1]["body"],
            p[3]["path"] == a[2]["path"] == "/tasks",
            p[3]["method"] == a[2]["method"] == "POST",
            p[3]["port_to"] == a[2]["port"],
            req["body"] == p[3]["body"] == a[2]["body"] == {"people": people, "budget": 1100},
            result == p[4]["body"] == a[3]["body"],
            result["trace_id"] == report["trace_id"] == trace,
            all(r["status"] == 200 for r in [p[2], p[4], p[5], a[1], a[3]]),
            result["cost"] == cost, result["over_budget"] is (cost > 1100),
            result["over_by"] == max(0, cost - 1100)
        ]
        if not all(checks):
            raise ValueError(f"{trace} 请求、响应或金额不匹配")
        print("OK", trace, report["conclusion"])
    if json.loads((EVIDENCE/"result.json").read_text(encoding="utf-8")) != report:
        raise ValueError("result.json 与最后一次响应不符")


if __name__ == "__main__":
    verify()
