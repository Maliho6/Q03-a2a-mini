"""Local HTTP transport and structured access logs shared by the two processes."""
import json
import os
import queue
import signal
import re
import sys
import threading
import uuid
from datetime import datetime
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
HOST = "127.0.0.1"
CARD_PATH = "/.well-known/agent-card.json"
LOCK = threading.Lock()


def now():
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def encode(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")


def validate(data):
    if not isinstance(data, dict) or set(data) != {"people", "budget"}:
        raise ValueError("需要且仅需要 people 和 budget 两个字段")
    for key, low, high in (("people", 1, 10**6), ("budget", 0, 10**9)):
        if type(data[key]) is not int or not low <= data[key] <= high:
            raise ValueError(f"{key} 必须是 {low} 到 {high} 之间的整数")
    return data


def request(port, path, data=None, trace=None, *, timeout=4, headers=None):
    """Use a direct loopback socket, even when the system has an HTTP proxy."""
    conn = HTTPConnection(HOST, port, timeout=timeout)
    headers = {"Content-Type": "application/json", **(headers or {})}
    if trace:
        headers["X-Trace-Id"] = trace
    try:
        conn.request("GET" if data is None else "POST", path,
                     None if data is None else encode(data), headers)
        resp = conn.getresponse()
        content = json.loads(resp.read())
        if trace and resp.getheader("X-Trace-Id") != trace:
            raise ValueError("请求与响应标识不一致")
        return resp.status, content
    finally:
        conn.close()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # structured JSONL replaces the default HTTP access log

    def log(self, event, **fields):
        record = dict(time=now(), agent=self.server.role, pid=os.getpid(),
                      port=self.server.server_port, trace_id=self.trace,
                      event=event, **fields)
        with LOCK:
            with (self.server.out / f"{self.server.role.lower()}.jsonl").open(
                    "ab") as log:
                log.write(encode(record) + b"\n")

    def reply(self, status, data, mime="application/json"):
        asset = isinstance(data, bytes)
        body = data if asset else encode(data)
        if not asset:
            self.log("response", path=self.path, status=status, body=data)
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Trace-Id", self.trace)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def dispatch(self):
        trace = self.headers.get("X-Trace-Id", "")
        self.trace = trace if re.fullmatch("[a-f0-9]{32}", trace) else uuid.uuid4().hex
        body = None
        if self.command == "POST":
            if self.headers.get_content_type() != "application/json":
                return self.reply(415, {"error": "请发送 application/json"})
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 4096:
                    raise ValueError
                body = json.loads(self.rfile.read(size).decode("utf-8"))
            except (ValueError, RecursionError):
                return self.reply(400, {"error": "需要 1–4096 字节的 UTF-8 JSON"})
            try:
                validate(body)
            except ValueError as exc:
                return self.reply(400, {"error": str(exc)})
        self.log("request", method=self.command, path=self.path,
                 peer=list(self.client_address), body=body)
        if self.command == "GET" and self.path == "/health":
            return self.reply(200, self.server.identity)
        self.route(self.command, self.path, body)

    do_GET = do_POST = dispatch


def serve(role, handler, port, out, analyst_port=None, managed=False):
    out.mkdir(parents=True, exist_ok=True)
    with ThreadingHTTPServer((HOST, port), handler) as server:
        server.out, server.role, server.analyst_port = out, role, analyst_port
        server.identity = dict(agent=role, pid=os.getpid(), port=server.server_port)
        server.latest = None
        server.managed = managed
        if managed:
            # Ctrl+C is handled by the parent. Children then see EOF on their pipes.
            signal.signal(signal.SIGINT, signal.SIG_IGN)
            server.probe_lock = threading.Lock()
            server.control = queue.Queue()
            def watch_parent():
                # The launcher's private pipe carries lifecycle events only.
                for line in sys.stdin.buffer:
                    server.control.put(json.loads(line))
                server.shutdown()
            threading.Thread(target=watch_parent, daemon=True).start()
        print(json.dumps(server.identity), flush=True)
        try:
            server.serve_forever(poll_interval=0.1)
        except KeyboardInterrupt:
            pass
