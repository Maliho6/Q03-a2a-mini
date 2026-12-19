"""Planner discovers the service, delegates the calculation and recommends an action."""
import argparse
import json
import queue
import time
import uuid
from http.client import HTTPException
from pathlib import Path
from common import CARD_PATH, ROOT, HOST, LOCK, Handler, now, request, serve


def decision(data, result):
    n, cap = data["people"], data["budget"]
    cost, limit = result["cost"], result["max_people"]
    if not result["over_budget"]:
        return f"可执行。{n} 人需 {cost:,} 元，预算结余 {cap-cost:,} 元。"
    alternative = (f"若预算不变，最多安排 {limit} 人，需减少 {n-limit} 人。"
                   if limit else "现有预算不足 1 人的最低成本，建议暂缓。")
    return (f"原方案不可执行，超支 {result['over_by']:,} 元。"
            f"保留 {n} 人需将预算提高至 {cost:,} 元。{alternative}")


def alternatives(data, result):
    if not result["over_budget"]:
        return []
    options = []
    if result["max_people"]:
        options.append(dict(people=result["max_people"], budget=data["budget"]))
    options.append(dict(people=data["people"], budget=result["cost"]))
    return options


class Planner(Handler):
    def delegate(self, data):
        port = self.server.analyst_port
        start = time.perf_counter()
        self.log("send", method="GET", port_to=port, path=CARD_PATH)
        status, card = request(port, CARD_PATH, trace=self.trace)
        discovered = time.perf_counter()
        self.log("receive", path=CARD_PATH, status=status, body=card)
        if status != 200 or card["name"] != "Analyst":
            raise ValueError
        skill = next(s for s in card["skills"] if s["id"] == "budget.check")
        path = skill["path"]
        if skill["method"] != "POST" or not path.startswith("/") or path.startswith("//"):
            raise ValueError
        self.log("send", method="POST", port_to=port, path=path, body=data)
        sent = time.perf_counter()
        status, r = request(port, path, data, self.trace)
        returned = time.perf_counter()
        self.log("receive", path=path, status=status, body=r)
        if (status != 200 or r["trace_id"] != self.trace
                or any(type(r[k]) is not int or r[k] < 0
                       for k in ("fixed", "unit", "cost", "over_by", "max_people"))
                or r["unit"] == 0
                or r["cost"] != r["fixed"] + r["unit"] * data["people"]
                or r["max_people"] != max(0, (data["budget"] - r["fixed"]) // r["unit"])
                or r["analyst"] != card["instance"] or r["analyst"]["port"] != port
                or r["analyst"]["pid"] == self.server.identity["pid"]
                or r["over_budget"] is not (r["cost"] > data["budget"])
                or r["over_by"] != max(0, r["cost"] - data["budget"])):
            raise ValueError
        return dict(trace_id=self.trace, time=now(), planner=self.server.identity,
                    discovery={"path": CARD_PATH, "skill": skill["id"], "status": 200,
                               "ms": round((discovered-start)*1000, 2)},
                    task={"path": path, "status": status, "input": data,
                          "ms": round((returned-sent)*1000, 2)}, result=r,
                    alternatives=alternatives(data, r),
                    duration_ms=round((time.perf_counter()-start)*1000, 2),
                    conclusion=decision(data, r))

    def recover(self, data):
        """Ask this instance's launcher for one fixed, local lifecycle test."""
        host = f"{HOST}:{self.server.server_port}"
        origin = "http://" + host
        if (not self.server.managed or self.headers.get("Origin") != origin
                or self.headers.get("Host") != host
                or self.headers.get("X-Demo-Action") != "recovery"
                or data != {"people": 18, "budget": 1100}):
            return self.reply(403, {"error": "请从启动器提供的本机页面执行标准实验"})
        if not self.server.probe_lock.acquire(blocking=False):
            return self.reply(409, {"error": "上一次实验仍在进行"})
        try:
            key = uuid.uuid4().hex
            print(json.dumps({"action": "recovery", "id": key}), flush=True)
            ack = self.server.control.get(timeout=30)
            if ack != {"id": key, "ok": True}:
                raise ValueError
            report = json.loads((self.server.out / "recovery.json").read_text(encoding="utf-8"))
            if report["probe_id"] != key:
                raise ValueError
            return self.reply(200, report)
        except (queue.Empty, OSError, ValueError, KeyError):
            return self.reply(503, {"error": "实验未能完成，请检查启动终端并重新启动演示。"})
        finally:
            self.server.probe_lock.release()

    def route(self, method, path, data):
        assets = {"/": ("index.html", "text/html"), "/style.css": ("style.css", "text/css"),
                  "/demo.js": ("demo.js", "text/javascript")}
        if method == "GET" and path in assets:
            name, mime = assets[path]
            return self.reply(200, (ROOT / name).read_bytes(), mime)
        if (method, path) == ("GET", "/latest"):
            return self.reply(200, self.server.latest)
        if (method, path) == ("GET", "/mode"):
            return self.reply(200, {"managed": self.server.managed})
        if (method, path) == ("POST", "/recovery"):
            return self.recover(data)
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
