"""Authenticated loopback command transport for a running AI4SWE application."""
from __future__ import annotations

import hmac
import json
import logging
import os
import secrets
import threading
import time
import urllib.error
import urllib.request
import uuid
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from logging.handlers import RotatingFileHandler
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from . import __version__
from .application import BUSY, Application, ApplicationError, project_root
from .safety import SafetyError
from .sandbox import SandboxUnavailable
from .schema import digest, write_json

TOKEN_HEADER = "X-AI4SWE-Token"
MAX_BODY = 2_000_000


def state_path(root=None, path=None):
    return Path(path).expanduser().resolve() if path else project_root(root) / ".runtime" / "application.json"


class Client:
    def __init__(self, path=None, root=None, timeout=5):
        self.path = state_path(root, path)
        self.timeout = timeout
        try:
            self.connection = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ApplicationError("No application connection found. Start the console or run 'ai4swe app serve'.") from exc
        url = urlsplit(self.connection.get("url", ""))
        if (url.scheme != "http" or url.hostname != "127.0.0.1" or not url.port or url.username or url.password
                or url.query or url.fragment or url.path):
            raise ApplicationError("Invalid application connection URL; expected a loopback endpoint.")
        if not isinstance(self.connection.get("token"), str) or len(self.connection["token"]) < 32:
            raise ApplicationError("Invalid application connection token.")

    def request(self, action="state", payload=None, request_id=None):
        url = self.connection["url"] + "/v1/" + action
        request = urllib.request.Request(url, data=None if payload is None else json.dumps(payload).encode(),
                                         headers={TOKEN_HEADER: self.connection["token"], "Content-Type": "application/json",
                                                  "X-Request-Id": request_id or uuid.uuid4().hex})

        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *args, **kwargs):
                raise ApplicationError("Application command redirects are disabled.")

        try:
            with urllib.request.build_opener(NoRedirect, urllib.request.ProxyHandler({})).open(request, timeout=self.timeout) as response:
                return json.loads(response.read(16_000_000))
        except urllib.error.HTTPError as exc:
            try:
                message = json.loads(exc.read(4096))["error"]
            except (ValueError, KeyError):
                message = f"Application command failed (HTTP {exc.code})."
            raise ApplicationError(message, exc.code) from None
        except (OSError, ValueError) as exc:
            raise ApplicationError("The application backend is not responding. Restart the console or 'ai4swe app serve'.") from exc

    def wait(self, timeout=300):
        deadline = time.monotonic() + timeout
        while True:
            state = self.request()
            if state["phase"] not in BUSY:
                return state
            if time.monotonic() >= deadline:
                raise ApplicationError("Wait timed out; the operation is still running. Use app status or app stop.")
            time.sleep(0.2)


class Server:
    def __init__(self, application, path=None):
        self.app = application
        self.path = state_path(application.root, path)
        self.instance = uuid.uuid4().hex
        self.token = secrets.token_urlsafe(32)
        self.thread = None
        self.commands = threading.Lock()
        self.cache = OrderedDict()
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def respond(self, status, data):
                raw = json.dumps(data, ensure_ascii=False).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(raw)

            def authorized(self):
                if self.headers.get("Origin") or self.headers.get("Sec-Fetch-Site"):
                    self.respond(403, {"error": "Browser-origin commands are not accepted."})
                    return False
                if not hmac.compare_digest(self.headers.get(TOKEN_HEADER, ""), owner.token):
                    self.respond(401, {"error": "Application token is missing or invalid."})
                    return False
                return True

            def dispatch(self, method):
                self.connection.settimeout(5)
                if not self.authorized():
                    return
                try:
                    parts = urlsplit(self.path)
                    endpoint = parts.path.removeprefix("/v1/")
                    if not parts.path.startswith("/v1/"):
                        raise ApplicationError("Unknown command endpoint.", 404)
                    query = parse_qs(parts.query)
                    if method == "GET":
                        if endpoint == "health":
                            state = owner.app.state()
                            data = {"ok": True, "version": __version__, "pid": os.getpid(), "project": str(owner.app.root),
                                    "phase": state["phase"], "revision": state["revision"], "ui": state["ui"]}
                        elif endpoint == "state":
                            data = owner.app.state()
                        elif endpoint == "history":
                            data = owner.app.history()
                        elif endpoint == "models":
                            data = owner.app.state()["models"]
                        elif endpoint == "results":
                            state = owner.app.state()
                            data = owner.app.detail(query["run_id"][0]) if "run_id" in query else {
                                k: state[k] for k in ("output", "results", "summary")}
                        elif endpoint == "events":
                            after = int(query.get("after", ["0"])[0])
                            with owner.app.lock:
                                data = [e for e in owner.app.events if e["sequence"] > after]
                        else:
                            raise ApplicationError("Unknown command endpoint.", 404)
                    else:
                        if self.headers.get_content_type() != "application/json":
                            raise ApplicationError("Commands require application/json.", 415)
                        size = int(self.headers.get("Content-Length", "0"))
                        if not 0 < size <= MAX_BODY:
                            raise ApplicationError("Command body must be between 1 byte and 2 MB.", 413)
                        payload = json.loads(self.rfile.read(size))
                        if not isinstance(payload, dict):
                            raise ApplicationError("Command payload must be a JSON object.")
                        request_id = self.headers.get("X-Request-Id", "")[:128]
                        fingerprint = digest({"action": endpoint, "payload": payload})
                        with owner.commands:
                            cached = owner.cache.get(request_id) if request_id and endpoint != "heartbeat" else None
                            if cached:
                                if cached[0] != fingerprint:
                                    raise ApplicationError("Request ID was already used for a different command.", 409)
                                data = cached[1]
                            else:
                                actions = {"configure": owner.app.configure, "check": owner.app.check,
                                           "start": owner.app.start, "stop": owner.app.stop,
                                           "inspect": owner.app.inspect, "heartbeat": owner.app.heartbeat,
                                           "shutdown": owner.app.shutdown}
                                if endpoint not in actions:
                                    raise ApplicationError("Unknown command endpoint.", 404)
                                data = actions[endpoint](**payload)
                                if request_id and endpoint != "heartbeat":
                                    owner.cache[request_id] = (fingerprint, data)
                                    while len(owner.cache) > 32:
                                        owner.cache.popitem(last=False)
                    self.respond(200, data)
                except ApplicationError as exc:
                    self.respond(exc.status, {"error": str(exc)})
                except (SafetyError, SandboxUnavailable) as exc:
                    self.respond(409, {"error": str(exc)})
                except (BrokenPipeError, ConnectionResetError):
                    pass  # A disconnected observer cannot invalidate the experiment.
                except (ValueError, TypeError, KeyError, OSError) as exc:
                    self.respond(400, {"error": f"{type(exc).__name__}: {exc}"})
                except Exception:
                    logging.getLogger("ai4swe.application").exception("Unhandled command error")
                    self.respond(500, {"error": "Backend error. See .runtime/application.log for details."})

            def do_GET(self):
                self.dispatch("GET")

            def do_POST(self):
                self.dispatch("POST")

            def do_OPTIONS(self):
                self.respond(405, {"error": "Browser commands and CORS are disabled."})

            def do_PUT(self):
                self.respond(405, {"error": "Use documented GET/POST commands."})

            do_DELETE = do_PUT

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.http.server_port}"

    def start(self):
        if self.path.exists():
            try:
                existing = Client(self.path, timeout=0.5)
                existing.request("health")
            except ApplicationError:
                try:
                    import psutil
                    previous = json.loads(self.path.read_text(encoding="utf-8"))
                    if psutil.pid_exists(previous.get("pid", -1)):
                        raise ApplicationError("A recorded application process is still running but not responding.", 409)
                except ApplicationError:
                    self.http.server_close()
                    raise
                except (ImportError, ValueError, OSError):
                    pass
            else:
                self.http.server_close()
                raise ApplicationError("An application backend is already running. Connect with 'ai4swe app status'.", 409)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        write_json(self.path, {"url": self.url, "token": self.token, "pid": os.getpid(), "instance": self.instance,
                               "project": str(self.app.root)})
        if os.name != "nt":
            self.path.chmod(0o600)
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()
        return self

    def close(self):
        if self.thread:
            self.http.shutdown()
            self.thread.join(timeout=3)
        self.http.server_close()
        try:
            connection = json.loads(self.path.read_text(encoding="utf-8"))
            if connection.get("instance") == self.instance:
                self.path.unlink()
        except (OSError, ValueError):
            pass


def configure_logging(root):
    folder = project_root(root) / ".runtime"
    folder.mkdir(parents=True, exist_ok=True)
    log = logging.getLogger("ai4swe.application")
    log.setLevel(logging.INFO)
    handler = RotatingFileHandler(folder / "application.log", maxBytes=2_000_000, backupCount=2, encoding="utf-8")
    log.addHandler(handler)
    return handler


def serve(root=None, path=None):
    application = Application(root)
    handler = configure_logging(application.root)
    server = Server(application, path).start()
    try:
        print(json.dumps({"ready": True, "project": str(application.root), "connection_file": str(server.path)}), flush=True)
        while not application.shutdown_requested.wait(0.2):
            pass
    except KeyboardInterrupt:
        application.cancel.set()
        if application.thread:
            application.thread.join(timeout=application.batch.limits.seconds + 12)
    finally:
        server.close()
        logging.getLogger("ai4swe.application").removeHandler(handler)
        handler.close()


def add_commands(subparsers):
    application = subparsers.add_parser("app", help="operate a running console through its command backend")
    commands = application.add_subparsers(dest="app_command", required=True)
    for name in ("serve", "health", "status", "configure", "models", "check", "start", "wait", "stop",
                 "results", "history", "inspect", "events", "shutdown"):
        command = commands.add_parser(name)
        command.add_argument("--project", help="project root; defaults to the installed source project")
        command.add_argument("--state", help="application connection file; contains a private local token")
        if name in {"start", "wait", "check"}:
            command.add_argument("--timeout", type=float, default=300)
        if name in {"start", "check"}:
            command.add_argument("--wait", action="store_true")
        if name == "configure":
            command.add_argument("--preset", choices=("quick-demo", "local-pilot", "study-draft"))
            command.add_argument("--config", help="JSON configuration file")
            command.add_argument("--tasks", nargs="+")
            command.add_argument("--models", nargs="+", help="model IDs to keep from the preset/config")
            command.add_argument("--model-names", nargs="+", help="replacement names for selected model slots")
            command.add_argument("--repeats", type=int)
            for label in ("seconds", "tokens", "turns", "tool-calls", "output-tokens"):
                command.add_argument("--" + label, type=float if label == "seconds" else int)
        if name == "models":
            command.add_argument("--refresh", action="store_true")
        if name == "start":
            command.add_argument("--output")
            command.add_argument("--resume", action="store_true")
        if name == "results":
            command.add_argument("--run", help="show a completed run's checks, events and artifacts")
        if name == "inspect":
            command.add_argument("batch")
        if name == "events":
            command.add_argument("--after", type=int, default=0)


def command(args):
    if args.app_command == "serve":
        serve(args.project, args.state)
        return None
    client = Client(args.state, args.project)
    action = args.app_command
    if action == "configure":
        mapping = {"preset": "preset", "config": "config_path", "tasks": "task_ids", "models": "model_ids",
                   "model_names": "model_names", "repeats": "repeats"}
        payload = {target: getattr(args, source) for source, target in mapping.items() if getattr(args, source) is not None}
        limits = {key: getattr(args, key) for key in ("seconds", "tokens", "turns", "tool_calls", "output_tokens")
                  if getattr(args, key) is not None}
        if limits:
            payload["limits"] = limits
        return client.request("configure", payload)
    if action == "models":
        if args.refresh:
            client.request("check", {"inventory_only": True})
            state = client.wait(timeout=60)
            if state["phase"] == "error":
                raise ApplicationError(state["message"])
        return client.request("models")
    if action == "start":
        state = client.request("start", {"output": args.output, "resume": args.resume})
        return client.wait(args.timeout) if args.wait else state
    if action == "check":
        state = client.request("check", {})
        return client.wait(args.timeout) if args.wait else state
    if action == "wait":
        return client.wait(args.timeout)
    if action == "inspect":
        return client.request("inspect", {"path": args.batch})
    if action == "results":
        return client.request("results?" + urlencode({"run_id": args.run}) if args.run else "results")
    if action == "events":
        return client.request("events?" + urlencode({"after": args.after}))
    if action in {"stop", "shutdown"}:
        return client.request(action, {})
    return client.request("state" if action == "status" else action)
