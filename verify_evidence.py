"""Independently audit both HTTP logs and the saved results, without a running server."""
import json
from pathlib import Path

EVIDENCE = Path(__file__).resolve().parent / "evidence"
# The submitted capture: 2 alternatives, a repeat, then the three-stage recovery test.
CASES = [(18, 1100), (15, 1100), (18, 1100), (18, 1160)] + [(18, 1100)] * 3


def require(condition, why):
    if not condition:
        raise ValueError(why)


def verify_result(report, people, cap):
    """Independent oracle for the numerical AND textual conclusions in the capture."""
    cost = 800 + people * 20
    limit = max(0, (cap - 800) // 20)
    r = report["result"]
    expected = dict(cost=cost, over_by=max(0, cost-cap), max_people=limit,
                    unit=20, fixed=800)
    require(all(type(r[k]) is int and r[k] == v for k,v in expected.items())
            and r["over_budget"] is (cost > cap), "核算数值或超支标志错误")
    if cost > cap:
        text = (f"原方案不可执行，超支 {cost-cap:,} 元。保留 {people} 人需将预算提高至 {cost:,} 元。")
        options = [{"people": people, "budget": cost}]
        if limit:
            text += f"若预算不变，最多安排 {limit} 人，需减少 {people-limit} 人。"
            options.insert(0, {"people": limit, "budget": cap})
        else:
            text += "现有预算不足 1 人的最低成本，建议暂缓。"
    else:
        text = f"可执行。{people} 人需 {cost:,} 元，预算结余 {cap-cost:,} 元。"
        options = []
    require(report["conclusion"] == text, "Planner 文字结论与题设不符")
    require(report["alternatives"] == options, "调整方案错误")


def verify(directory=EVIDENCE):
    def lines(name):
        return [json.loads(s) for s in (directory/name).read_text(encoding="utf-8").splitlines()]

    planner, analyst = lines("planner.jsonl"), lines("analyst.jsonl")
    plans = [r for r in planner if r["event"] == "request" and r["path"] == "/plan"]
    require(len(plans) == len({r["trace_id"] for r in plans}) == len(CASES), "请求数或编号异常")
    require(len({(r["pid"],r["port"]) for r in planner}) == 1, "Planner 发生变化")
    results = []
    for i, (req, (people, cap)) in enumerate(zip(plans, CASES)):
        trace = req["trace_id"]
        p = [r for r in planner if r["trace_id"] == trace]
        a = [r for r in analyst if r["trace_id"] == trace]
        events = [r["event"] for r in p]
        body = p[-1]["body"]
        results.append((p[-1]["status"], body))
        require(req["body"] == {"people": people, "budget": cap} and req["method"] == "POST"
                and p[-1]["path"] == "/plan" and body["trace_id"] == trace, "请求与响应未对应")
        if i == len(CASES)-2:
            require(events == ["request","send","failed","response"] and not a and
                    p[-1]["status"] == 502 and "error" in body and
                    "result" not in body and "conclusion" not in body, "断线时不应给出核算结果")
            print("OK", trace, "HTTP 502 / Analyst 离线，未返回旧结果")
            continue
        require(events == ["request","send","receive","send","receive","response"]
                and [r["event"] for r in a] == ["request","response"] * 2, "交接事件不完整")
        r = body["result"]
        for log, instance in [(p,body["planner"]), (a,r["analyst"])]:
            require(all(all(e[k] == instance[k] for k in ("pid","port","agent")) for e in log),
                    "进程信息不一致")
        require(req["pid"] != a[0]["pid"] and req["port"] != a[0]["port"], "服务未分离")
        for j, (method, path) in enumerate([("GET","/.well-known/agent-card.json"),("POST","/tasks")]):
            send, recv = p[1+j*2:3+j*2]
            incoming, outgoing = a[j*2:j*2+2]
            require(send["path"] == incoming["path"] == outgoing["path"] == recv["path"] == path
                    and send["method"] == incoming["method"] == method
                    and send["port_to"] == incoming["port"]
                    and outgoing["status"] == recv["status"] == 200
                    and outgoing["body"] == recv["body"], "HTTP 两端日志不匹配")
        require(p[2]["body"]["instance"] == r["analyst"]
                and p[2]["body"]["skills"][0]["id"] == "budget.check"
                and req["body"] == p[3]["body"] == a[2]["body"] == body["task"]["input"]
                and r == p[4]["body"] and r["trace_id"] == trace and p[-1]["status"] == 200,
                "能力或核算交接不匹配")
        verify_result(body, people, cap)
        print("OK", trace, body["conclusion"])

    proof = json.loads((directory/"recovery.json").read_text(encoding="utf-8"))
    require(proof["passed"] is True and [(s["status"],s["body"]) for s in proof["steps"]]
            == results[-3:], "断线报告与 HTTP 记录不符")
    before, after = [results[i][1]["result"]["analyst"] for i in (-3,-1)]
    require(before["port"] == after["port"] and before["pid"] != after["pid"],
            "未观察到同端口上的 Analyst 进程更替")
    require(json.loads((directory/"result.json").read_text(encoding="utf-8")) == results[-1][1],
            "result.json 与最后一次响应不符")


if __name__ == "__main__":
    verify()
