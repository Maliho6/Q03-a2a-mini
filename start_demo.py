"""Run the two agents as separate HTTP servers. No dependencies outside Python."""
import argparse
import json
import subprocess
import sys
import threading
import time
import uuid
import webbrowser
from contextlib import contextmanager

from common import HOST, ROOT, now, request

SCENARIO = {"people": 18, "budget": 1100}


def stop(proc):
    """Closing our own child handle cannot target an unrelated process by PID."""
    if proc is None:
        return
    proc.stdin.close()
    try:
        proc.wait(timeout=4)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
    proc.stdout.close()


def launch(script, folder, port=0, *extra):
    proc = subprocess.Popen(
        [sys.executable, "-B", "-u", str(ROOT / script), "--port", str(port),
         "--managed", "--out", str(folder), *extra],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8")
    try:
        ready = proc.stdout.readline()
        if not ready:
            raise RuntimeError(f"{script} 启动失败")
        identity = json.loads(ready)
        # A Windows venv redirector can have a different PID from its interpreter.
        if request(identity["port"], "/health") != (200, identity):
            raise RuntimeError("服务身份与健康检查不匹配")
        return proc, identity
    except BaseException:
        stop(proc)
        raise


def experiment(folder, planner, children, probe_id):
    """Three real POSTs through the SAME Planner. Always try to restart Analyst."""
    steps = []

    def check():
        status, body = request(planner["port"], "/plan", SCENARIO, timeout=9)
        steps.append({"time": now(), "status": status, "body": body})
        print(f"[POST /plan] {status}  {body['trace_id']}", flush=True)
        return body

    before = check()
    if steps[0]["status"] != 200:
        raise RuntimeError("实验前服务未就绪")
    port = before["result"]["analyst"]["port"]
    stop(children[0])
    try:
        failed = check()
    finally:
        children[0], analyst = launch("analyst.py", folder, port)
    after = check()
    passed = (
        [s["status"] for s in steps] == [200, 502, 200]
        and "result" not in failed and "conclusion" not in failed
        and before["planner"] == after["planner"] == planner
        and before["result"]["analyst"]["pid"] != analyst["pid"]
        and after["result"]["analyst"] == analyst
        and before["result"]["cost"] == after["result"]["cost"] == 1160
        and before["conclusion"] == after["conclusion"]
        and len({s["body"]["trace_id"] for s in steps}) == 3)
    evidence = {"probe_id": probe_id, "passed": passed, "steps": steps}
    path = folder / "recovery.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(evidence, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    tmp.replace(path)


@contextmanager
def services(folder):
    children = []
    done = threading.Event()
    gate = threading.Lock()

    def supervise():
        # Only a fixed action is accepted. No user-supplied command, PID or URL.
        channel = children[1]
        for line in channel.stdout:
            with gate:
                if done.is_set():
                    return
                command = json.loads(line)
                if command.get("action") != "recovery":
                    continue
                key = command["id"]
                try:
                    experiment(folder, planner, children, key)
                    ack = {"id": key, "ok": True}
                except Exception as exc:
                    print("实验中止", str(exc), file=sys.stderr)
                    ack = {"id": key, "ok": False}
                channel.stdin.write(json.dumps(ack) + "\n")
                channel.stdin.flush()

    try:
        agent, analyst = launch("analyst.py", folder)
        children.append(agent)
        agent, planner = launch("planner.py", folder, 0, "--analyst-port", str(analyst["port"]))
        children.append(agent)
        threading.Thread(target=supervise, daemon=True).start()
        yield analyst, planner, children
    finally:
        done.set()
        with gate:
            for child in reversed(children):
                stop(child)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="核算一次后关闭服务")
    parser.add_argument("--no-browser", action="store_true", help="不自动打开浏览器")
    parser.add_argument("--people", type=int, default=18)
    parser.add_argument("--budget", type=int, default=1100)
    args = parser.parse_args()
    folder = ROOT / "runs" / (time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6])
    with services(folder) as (analyst, planner, children):
        print("A2A-mini / A2A-inspired")
        for info in (planner, analyst):
            print(f"{info['agent']}  PID {info['pid']}  http://{HOST}:{info['port']}")
        status, report = request(planner["port"], "/plan",
                                 {"people": args.people, "budget": args.budget})
        if status != 200:
            raise SystemExit(report["error"])
        print(json.dumps(report, ensure_ascii=False, indent=2))
        print("日志和结果保存在", folder.relative_to(ROOT), flush=True)
        if args.once:
            return
        url = f"http://{HOST}:{planner['port']}/"
        print("可重复核算，请在浏览器打开", url, "。按 Ctrl+C 结束。", flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        while children[1].poll() is None:
            time.sleep(0.5)
        raise SystemExit("Planner 意外停止，请重新运行。")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n服务已停止。")
