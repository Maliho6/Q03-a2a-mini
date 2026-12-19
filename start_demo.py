"""One command starts two separate HTTP services, then runs a real budget check."""
import argparse
import json
import subprocess
import sys
import time
import uuid
import webbrowser
from contextlib import contextmanager

from common import HOST, ROOT, request


@contextmanager
def services(folder):
    children = []

    def launch(script, *extra):
        proc = subprocess.Popen(
            [sys.executable, "-B", "-u", str(ROOT / script), "--port", "0",
             "--managed", "--out", str(folder), *extra], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, text=True)
        children.append(proc)
        ready = proc.stdout.readline()
        if not ready:
            raise RuntimeError(f"{script} 启动失败，请查看上方错误")
        identity = json.loads(ready)
        # On Windows a venv redirector can have a different PID from its interpreter.
        if request(identity["port"], "/health") != (200, identity):
            raise RuntimeError("HTTP 健康检查与服务身份不匹配")
        return identity

    try:
        analyst = launch("analyst.py")
        planner = launch("planner.py", "--analyst-port", str(analyst["port"]))
        yield analyst, planner, children
    finally:
        for proc in reversed(children):
            proc.stdin.close()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
            proc.stdout.close()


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
        while all(p.poll() is None for p in children):
            time.sleep(0.5)
        raise SystemExit("服务意外停止，请重新运行。")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n服务已停止。")
