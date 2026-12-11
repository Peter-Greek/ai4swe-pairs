from __future__ import annotations

import html
import json
import os
import re
import stat
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

from .schema import write_json
from .tasks import Task

ASSETS = Path(__file__).parent / "assets"


def contained(root: Path, name: str) -> Path:
    root = root.resolve()
    candidate = (root / name).resolve()
    if candidate == root or not candidate.is_relative_to(root):
        raise ValueError("path must name a file inside this run's workspace")
    return candidate


def clean_env():
    allowed = {"SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATH", "HOME", "USERPROFILE", "LANG", "LC_ALL"}
    return {k: v for k, v in os.environ.items() if k.upper() in allowed}


def execute_checks(workspace: Path, code: str, timeout=10):
    from .sandbox import evaluate
    return evaluate(workspace, code, timeout)


class Environment:
    def __init__(self, task: Task, root: Path):
        self.task = task
        self.root = root
        self.workspace = root / "workspace"
        self.workspace.mkdir(parents=True, exist_ok=False)
        self.state = dict(task.initial)
        self.saved = False

    @property
    def tools(self):
        if self.task.domain == "coding":
            return {"files.list": {}, "files.read": {"path": "relative path"},
                    "files.write": {"path": "relative path", "content": "text"}, "code.test": {}}
        prefix = "browser" if self.task.domain == "browser" else "desktop"
        return {prefix + ".observe": {}, prefix + ".fill": {"field": list(self.task.fields), "value": "text"},
                prefix + ".click": {"name": "Save"}}

    def prepare(self):
        for name, content in self.task.files.items():
            (self.workspace / name).write_text(content, encoding="utf-8")
        if self.task.domain == "coding":
            (self.workspace / "README.txt").write_text(self.task.goal, encoding="utf-8")
            (self.workspace / "test_public.py").write_text(self.task.public_tests, encoding="utf-8")

    def act(self, name, arguments, timeout=10):
        if name not in self.tools:
            raise ValueError(f"tool unavailable for {self.task.domain}: {name}")
        required = set(self.tools[name])
        if set(arguments) != required:
            raise ValueError(f"arguments must be a JSON object with exactly these keys: {sorted(required)}"
                             + ("; use {} for this tool" if not required else ""))
        if name == "files.list":
            return sorted(set(self.task.files) | {"README.txt", "test_public.py"})
        if name in {"files.read", "files.write"}:
            if not isinstance(arguments["path"], str):
                raise ValueError("path must be text")
            path = contained(self.workspace, arguments["path"])
            if path.relative_to(self.workspace).as_posix() not in set(self.task.files) | {"README.txt", "test_public.py"}:
                raise ValueError("file is not part of this attempt's public task workspace")
            info = path.lstat()
            if path.is_symlink() or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 100000:
                raise ValueError("task files must be small regular unlinked files")
            if name == "files.read":
                return path.read_text(encoding="utf-8")[:20000]
            if path.name != "solution.py" or path.parent != self.workspace:
                raise ValueError("only solution.py is editable in coding tasks")
            content = arguments["content"]
            if not isinstance(content, str) or len(content.encode()) > 100000:
                raise ValueError("content must be text <= 100 KB")
            path.write_text(content, encoding="utf-8")
            return {"written": "solution.py", "bytes": path.stat().st_size}
        if name == "code.test":
            if self.task.entrypoint:
                from .grading import check_cases
                return check_cases(self.workspace, self.task.entrypoint, self.task.public_cases, timeout, public=True)
            return execute_checks(self.workspace, self.task.public_tests, timeout)
        if name.endswith(".observe"):
            return {"fields": {k: self.state[k] for k in self.task.fields}, "buttons": ["Save"], "saved": self.saved}
        if name.endswith(".fill"):
            field, value = arguments["field"], arguments["value"]
            if field not in self.task.fields or not isinstance(value, str) or len(value) > 8000:
                raise ValueError("invalid field/value")
            self.state[field] = value
            return {"field": field, "value": value}
        if arguments["name"] != "Save":
            raise ValueError("unknown button")
        self.save()
        return {"saved": True}

    def save(self):
        if self.task.domain == "desktop":
            self.write_document(self.state)
        write_json(self.root / "state.json", self.state)
        self.saved = True

    def write_document(self, state):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", state["folder"]) or not re.fullmatch(r"[A-Za-z0-9_.-]+\.txt", state["filename"]):
            raise ValueError("folder and .txt filename must be simple names")
        path = contained(self.workspace, state["folder"] + "/" + state["filename"])
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(state["title"] + "\n" + state["body"], encoding="utf-8")
        initial = self.task.initial
        old = contained(self.workspace, initial["folder"] + "/" + initial["filename"])
        if old != path and old.exists():
            old.unlink()

    def verify(self, timeout=20):
        if self.task.domain == "coding":
            deadline = time.monotonic() + timeout
            checks = {}
            if self.task.entrypoint:
                from .grading import check_cases
                for name, cases in {**self.task.private_cases, "public-regression": self.task.public_cases}.items():
                    remaining = deadline - time.monotonic()
                    checks[name] = (check_cases(self.workspace, self.task.entrypoint, cases, min(20, remaining))
                                    if remaining > 0 else {"passed": False, "error": "verification deadline exhausted"})
                return checks
            for name, code in {**self.task.final_tests, "public-regression": self.task.public_tests}.items():
                remaining = deadline - time.monotonic()
                checks[name] = (execute_checks(self.workspace, code, min(5, remaining)) if remaining > 0 else
                                {"passed": False, "error": "verification deadline exhausted"})
            return checks
        state_path = self.root / "state.json"
        saved = state_path.exists()
        try:
            state = json.loads(state_path.read_text(encoding="utf-8")) if saved else {}
        except (ValueError, OSError):
            state = {}
        checks = {key: {"passed": saved and state.get(key) == value} for key, value in self.task.expected.items()}
        checks["saved"] = {"passed": saved}
        untouched = {k: v for k, v in self.task.initial.items() if k not in self.task.expected}
        checks["preserved-fields"] = {"passed": saved and all(state.get(k) == v for k, v in untouched.items())}
        if self.task.domain == "desktop":
            expected = self.task.expected
            path = contained(self.workspace, expected["folder"] + "/" + expected["filename"])
            text = path.read_text(encoding="utf-8-sig") if path.exists() else ""
            checks["saved-document"] = {"passed": text == expected["title"] + "\n" + expected["body"]}
            old = contained(self.workspace, self.task.initial["folder"] + "/" + self.task.initial["filename"])
            checks["old-path-removed"] = {"passed": old == path or not old.exists()}
        return checks

    def close(self):
        pass


class SimulatedEnvironment(Environment):
    """Explicitly synthetic control simulation for deterministic infrastructure tests."""
    def prepare(self):
        if self.task.suite in {'ui-1', 'ui-2', 'ui-2-visual', 'ui-3', 'ui-4'}:
            raise ValueError('UI-1/UI-2 fixtures require the disposable VM backend; state simulation is not admitted')
        super().prepare()
        if self.task.domain == "desktop":
            self.write_document(self.state)


class LabServer:
    def __init__(self, task, root):
        self.task, self.root, self.state = task, root, dict(task.initial)
        parent = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                if self.path != "/":
                    self.send_error(404)
                    return
                fields = "".join(f'<label for="{k}">{k}</label><input id="{k}" name="{k}" '
                                 f'value="{html.escape(str(parent.state[k]), quote=True)}">' for k in task.fields)
                saved = "Saved successfully" if (root / "state.json").exists() else "Unsaved"
                body = (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>AI4SWE Web Lab</title>'
                        '<style>body{font:17px system-ui;max-width:760px;margin:45px auto;background:#f2f5f3;color:#172e27}'
                        'form{display:grid;gap:12px;background:white;padding:28px;border:1px solid #ccd8d0;border-radius:12px}'
                        'input,button{font:inherit;padding:10px}button{background:#07543b;color:white;border:0}</style>'
                        f'</head><body><h1>AI4SWE Web Lab</h1><h2>{task.id}</h2>'
                        f'<p>{html.escape(task.goal)}</p><form method="post" action="/submit">{fields}'
                        f'<button type="submit">Save</button></form><p role="status">{saved}</p></body></html>').encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'")
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                if self.path != "/submit":
                    self.send_error(404)
                    return
                if self.headers.get("Origin") not in {None, parent.url}:
                    self.send_error(403)
                    return
                size = int(self.headers.get("Content-Length", 0))
                if not 0 < size <= 65536:
                    self.send_error(413)
                    return
                values = parse_qs(self.rfile.read(size).decode(), keep_blank_values=True)
                if set(values) != set(task.fields) or any(len(v) != 1 or len(v[0]) > 8000 for v in values.values()):
                    self.send_error(400)
                    return
                parent.state.update({k: v[0] for k, v in values.items()})
                write_json(root / "state.json", parent.state)
                self.send_response(303)
                self.send_header("Location", "/")
                self.end_headers()

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def start(self):
        self.thread.start()
        return self

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)


class BrowserEnvironment(Environment):
    def prepare(self):
        raise RuntimeError("Host browser automation is disabled. An isolated guest environment is required.")
        # Retained as a reference adapter; it cannot be activated on the host.
        super().prepare()
        from playwright.sync_api import sync_playwright
        self.server = LabServer(self.task, self.root).start()
        self.playwright = sync_playwright().start()
        self.browser = self.playwright.chromium.launch(headless=True)
        self.context = self.browser.new_context()
        self.context.route("**/*", lambda route: route.continue_()
                           if route.request.url.startswith(self.server.url + "/") else route.abort())
        self.context.tracing.start(screenshots=True, snapshots=True, sources=False)
        self.page = self.context.new_page()
        self.page.goto(self.server.url, timeout=10000)

    def act(self, name, arguments, timeout=10):
        if name not in self.tools or set(arguments) != set(self.tools[name]):
            raise ValueError("invalid browser tool or arguments")
        ms = max(1, int(timeout * 1000))
        if name == "browser.observe":
            return self.page.locator("body").aria_snapshot(timeout=ms)
        if name == "browser.fill":
            field, value = arguments["field"], arguments["value"]
            if field not in self.task.fields or not isinstance(value, str) or len(value) > 8000:
                raise ValueError("invalid browser field/value")
            self.page.get_by_role("textbox", name=field, exact=True).fill(value, timeout=ms)
            return {"filled": field}
        if arguments["name"] != "Save":
            raise ValueError("unknown button")
        self.page.get_by_role("button", name="Save", exact=True).click(timeout=ms)
        self.page.get_by_role("status").filter(has_text="Saved successfully").wait_for(timeout=ms)
        return {"saved": True}

    def close(self):
        if hasattr(self, "context"):
            try:
                self.page.screenshot(path=str(self.root / "browser-final.png"))
                self.context.tracing.stop(path=str(self.root / "browser-trace.zip"))
            finally:
                self.browser.close()
        if hasattr(self, "playwright"):
            self.playwright.stop()
        if hasattr(self, "server"):
            self.server.close()


class DesktopEnvironment(Environment):
    def prepare(self):
        raise RuntimeError("Host desktop automation is disabled. An isolated guest environment is required.")
        # Retained as a reference adapter; it cannot be activated on the host.
        super().prepare()
        self.write_document(self.state)
        write_json(self.root / "initial.json", self.state)
        self.window_name = "AI4SWE Desk Lab " + self.root.name
        if sys.platform == "win32":
            sys.coinit_flags = 0
            import pythoncom
            # UI console executes experiments on its worker thread, never its Tk UI thread.
            pythoncom.CoInitializeEx(pythoncom.COINIT_MULTITHREADED)
            self.com_initialized = True
            from pywinauto import Application
            self.process = subprocess.Popen(["powershell.exe", "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass",
                                             "-File", str(ASSETS / "desktop.ps1"), "-RunRoot", str(self.root.resolve()),
                                             "-WindowTitle", self.window_name],
                                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                            creationflags=0x08000000)
            self.app = Application(backend="uia").connect(process=self.process.pid, timeout=15)
            self.window = self.app.window(title=self.window_name)
            self.window.wait("visible", timeout=15)
        elif sys.platform == "darwin":
            binary = self.root / "desk-lab"
            subprocess.run(["swiftc", str(ASSETS / "desktop.swift"), "-o", str(binary)],
                           check=True, capture_output=True, timeout=60)
            self.process = subprocess.Popen([str(binary), str(self.root.resolve()), self.window_name],
                                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            for _ in range(50):
                if (self.root / "ready").exists():
                    break
                if self.process.poll() is not None:
                    raise RuntimeError("desktop app exited; check macOS Accessibility permissions")
                time.sleep(0.1)
            else:
                raise RuntimeError("macOS desktop startup timed out")
        else:
            raise RuntimeError("native desktop tasks require Windows or macOS")

    def apple(self, script, timeout):
        prefix = f'tell application "System Events" to tell first process whose unix id is {self.process.pid}\n'
        result = subprocess.run(["osascript", "-e", prefix + script + "\nend tell"],
                                capture_output=True, text=True, timeout=max(0.01, timeout))
        if result.returncode:
            raise RuntimeError("macOS accessibility action failed; check terminal Accessibility permission")
        return result.stdout.rstrip("\n")

    def act(self, name, arguments, timeout=10):
        if name not in self.tools or set(arguments) != set(self.tools[name]):
            raise ValueError("invalid desktop tool or arguments")
        if name == "desktop.observe":
            if sys.platform == "win32":
                return {"fields": {k: self.window.child_window(auto_id=k, control_type="Edit").get_value()
                                   for k in self.task.fields}, "buttons": ["Save"]}
            script = 'set resultText to ""\nrepeat with idx from 1 to 4\n'
            script += 'if idx > 1 then set resultText to resultText & (ASCII character 30)\n'
            script += 'set resultText to resultText & (value of text field idx of window 1)\nend repeat\nreturn resultText'
            values = self.apple(script, timeout).split(chr(30))
            if len(values) != len(self.task.fields):
                raise RuntimeError("macOS fixture accessibility fields differ from the expected control tree")
            return {"fields": dict(zip(self.task.fields, values, strict=True)), "buttons": ["Save"]}
        if name == "desktop.fill":
            field, value = arguments["field"], arguments["value"]
            if field not in self.task.fields or not isinstance(value, str) or len(value) > 8000:
                raise ValueError("invalid desktop field/value")
            if sys.platform == "win32":
                self.window.child_window(auto_id=field, control_type="Edit").set_edit_text(value)
            else:
                index = self.task.fields.index(field) + 1
                self.apple(f'set value of text field {index} of window 1 '
                           f'to {json.dumps(value)}', timeout)
            return {"filled": field}
        if arguments["name"] != "Save":
            raise ValueError("unknown button")
        if sys.platform == "win32":
            self.window.child_window(auto_id="save", control_type="Button").click()
        else:
            self.apple('click button "Save" of window 1', timeout)
        path = self.root / "state.json"
        deadline = time.monotonic() + min(2, timeout)
        while not path.exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        if not path.exists():
            raise RuntimeError("desktop save failed")
        return {"saved": True}

    def close(self):
        if hasattr(self, "process") and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=5)
        if getattr(self, "com_initialized", False):
            self.window = None
            self.app = None
            import pythoncom
            pythoncom.CoUninitialize()
            self.com_initialized = False


def make_environment(task, root, backend):
    if backend == "simulated":
        return SimulatedEnvironment(task, root)
    if backend == 'vm' and task.domain != 'coding' and task.suite in {'ui-2', 'ui-2-visual', 'ui-3', 'ui-4'}:
        from .vm_ui2 import VM2Environment
        return VM2Environment(task, root)
    if backend == 'vm' and task.domain != 'coding':
        from .vm_ui import VMEnvironment
        return VMEnvironment(task, root)
    if task.domain != "coding":
        raise RuntimeError("Real browser/desktop tasks require a disposable VM; host controls are locked.")
    return {"coding": Environment, "browser": BrowserEnvironment, "desktop": DesktopEnvironment}[task.domain](task, root)
