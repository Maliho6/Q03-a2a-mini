"""Planner discovers the service, delegates the calculation and recommends an action."""
import argparse
import json
import time
from http.client import HTTPException
from pathlib import Path
from common import CARD_PATH, ROOT, LOCK, Handler, now, request, serve


def decision(data, result):
    n, cap = data["people"], data["budget"]
    cost, limit = result["cost"], result["max_people"]
    if not result["over_budget"]:
        return f"可执行。{n} 人需 {cost:,} 元，预算结余 {cap-cost:,} 元。"
    alternative = (f"若预算不变，最多安排 {limit} 人，需减少 {n-limit} 人。"
                   if limit else "现有预算不足 1 人的最低成本，建议暂缓。")
    return (f"原方案不可执行，超支 {result['over_by']:,} 元。"
            f"保留 {n} 人需将预算提高至 {cost:,} 元。{alternative}")


class Planner(Handler):
    def delegate(self, data):
        port = self.server.analyst_port
        start = time.perf_counter()
        self.log("send", method="GET", port_to=port, path=CARD_PATH)
        status, card = request(port, CARD_PATH, trace=self.trace)
        self.log("receive", path=CARD_PATH, status=status, body=card)
        if status != 200 or card["name"] != "Analyst":
            raise ValueError
        skill = next(s for s in card["skills"] if s["id"] == "budget.check")
        path = skill["path"]
        if skill["method"] != "POST" or not path.startswith("/") or path.startswith("//"):
            raise ValueError
        self.log("send", method="POST", port_to=port, path=path, body=data)
        status, r = request(port, path, data, self.trace)
        self.log("receive", path=path, status=status, body=r)
        if (status != 200 or r["trace_id"] != self.trace
                or r["analyst"] != card["instance"] or r["analyst"]["port"] != port
                or r["analyst"]["pid"] == self.server.identity["pid"]
                or r["over_budget"] is not (r["cost"] > data["budget"])
                or r["over_by"] != max(0, r["cost"] - data["budget"])):
            raise ValueError
        return dict(trace_id=self.trace, time=now(), planner=self.server.identity,
                    discovery={"path": CARD_PATH, "skill": skill["id"], "status": 200},
                    task={"path": path, "status": status, "input": data}, result=r,
                    duration_ms=round((time.perf_counter()-start)*1000, 2),
                    conclusion=decision(data, r))

    def route(self, method, path, data):
        if (method, path) == ("GET", "/"):
            return self.reply(200, (ROOT / "index.html").read_bytes())
        if (method, path) == ("GET", "/latest"):
            return self.reply(200, self.server.latest)
        if (method, path) != ("POST", "/plan"):
            return self.reply(404, {"error": "未知 Planner 接口"})
        try:
            report = self.delegate(data)
        except (OSError, HTTPException, ValueError, KeyError, TypeError,
                StopIteration, AttributeError) as exc:
            self.log("failed", reason=type(exc).__name__)
            return self.reply(502, {"error": "Analyst 不可达或响应无效，请检查服务后重试。",
                                    "trace_id": self.trace})
        with LOCK:
            target = self.server.out / "result.json"
            tmp = target.with_suffix(".tmp")
            tmp.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8")
            tmp.replace(target)
            self.server.latest = report
        self.reply(200, report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--managed", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--port", type=int, default=8700)
    parser.add_argument("--analyst-port", type=int, default=8701)
    parser.add_argument("--out", type=Path, default=ROOT / "runs" / "manual")
    args = parser.parse_args()
    serve("Planner", Planner, args.port, args.out, args.analyst_port, args.managed)
