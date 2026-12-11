from __future__ import annotations

import json
import logging
import os
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk
from urllib.parse import urlencode

from .application import BUSY, PRESETS, Application, ApplicationError, project_root
from .control import Client, Server, configure_logging, state_path
from .schema import digest, write_json
from .tasks import TASKS


def live_text(state):
    live = state.get("live", {})
    parts = [state["message"]]
    if live:
        parts.append(f"Current task: {live['task_id']} / {live['condition']}")
        if live.get("event"):
            parts.append("Action: " + " / ".join(str(live[k]) for k in ("event", "role", "model_id", "name") if live.get(k)))
    if state.get("elapsed_seconds") is not None:
        parts.append(f"Elapsed: {state['elapsed_seconds']:.0f} seconds")
    if state.get("output"):
        parts.append("Saved in: " + state["output"])
    return "\n".join(parts)


def detail_text(detail):
    result = detail["result"]
    lines = [f"{result['task_id']} / {result['condition']}",
             f"Evidence: {result['evidence_kind']} | Status: {result['status']} | Success: {result['success']}",
             f"Tokens: {result.get('tokens')} | Seconds: {result['elapsed_seconds']:.2f}", "", "Final checks:"]
    for name, check in result.get("checks", {}).items():
        lines.append(f"  {'PASS' if check.get('passed') else 'FAIL'}  {name}")
        if check.get("output") or check.get("error"):
            lines.append("    " + str(check.get("error") or check.get("output"))[-1500:])
    if result.get("error"):
        lines.extend(["", "Error: " + result["error"]])
    lines.extend(["", "Recent actions:"])
    for event in detail.get("events", [])[-25:]:
        fields = [str(event[k]) for k in ("event", "role", "model_id", "name", "error") if event.get(k)]
        lines.append("  " + " / ".join(fields))
        if event.get("action"):
            lines.append("    " + json.dumps(event["action"], ensure_ascii=False)[:1500])
        if event.get("event") == "model_response":
            lines.append("    " + event.get("content", "")[:1500])
    lines.extend(["", "Artifacts: " + detail["folder"], *["  " + p for p in detail.get("artifacts", [])]])
    return "\n".join(lines)


class Console:
    """A view/client of the same command API used by external callers."""
    def __init__(self, root, client, project):
        self.root, self.client, self.project = root, client, Path(project)
        self.config = None
        self.config_hash = None
        self.rows_key = None
        self.history_paths = {}
        self.model_entries = []
        self.closed = False
        self.last_phase = None
        self.last_revision = None
        self.local_error = None
        root.title("AI4SWE Experiment Console")
        root.geometry("1160x880")
        root.minsize(900, 700)
        root.configure(background="#f1f4f1")
        root.report_callback_exception = self.callback_error
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TFrame", background="#f1f4f1")
        style.configure("TLabel", background="#f1f4f1", foreground="#18392d", font=("Segoe UI", 10))
        style.configure("Title.TLabel", font=("Segoe UI", 21, "bold"))
        style.configure("TButton", padding=6)
        frame = ttk.Frame(root, padding=18)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="AI4SWE / Experiment Console", style="Title.TLabel").pack(anchor="w")
        ttk.Label(frame, text="Configure a run, watch its actions, and inspect the saved results.").pack(anchor="w", pady=(4, 10))
        self.status = tk.StringVar(value="Connecting to the application backend...")
        ttk.Label(frame, textvariable=self.status, wraplength=1080).pack(anchor="w", pady=(0, 8))
        controls = ttk.Frame(frame)
        controls.pack(fill="x")
        self.start = ttk.Button(controls, text="Start run", command=self.start_batch)
        self.start.pack(side="left", padx=(0, 8))
        self.stop = ttk.Button(controls, text="Stop run", command=lambda: self.action("stop", {}), state="disabled")
        self.stop.pack(side="left", padx=(0, 8))
        self.check_button = ttk.Button(controls, text="Check connections", command=lambda: self.action("check", {}))
        self.check_button.pack(side="left")
        self.counts = tk.StringVar()
        ttk.Label(controls, textvariable=self.counts).pack(side="right")
        self.progress = ttk.Progressbar(frame, mode="determinate")
        self.progress.pack(fill="x", pady=10)
        self.tabs = ttk.Notebook(frame)
        self.tabs.pack(fill="both", expand=True)
        setup = ttk.Frame(self.tabs, padding=12)
        self.results_tab = ttk.Frame(self.tabs, padding=12)
        self.tabs.add(setup, text="Setup")
        self.tabs.add(self.results_tab, text="Live run and results")
        self.setup_widgets = []
        presets = ttk.Frame(setup)
        presets.pack(fill="x")
        ttk.Label(presets, text="Setup").pack(side="left", padx=(0, 8))
        self.preset = tk.StringVar(value=PRESETS["quick-demo"])
        self.preset_box = ttk.Combobox(presets, textvariable=self.preset, values=list(PRESETS.values()), state="readonly", width=25)
        self.preset_box.pack(side="left", padx=(0, 8))
        self.setup_widgets.append(self.preset_box)
        for label, callback in (("Load setup", self.load_preset), ("Import JSON", self.choose_config), ("Save JSON", self.save_config)):
            button = ttk.Button(presets, text=label, command=callback)
            button.pack(side="left", padx=(0, 8))
            self.setup_widgets.append(button)
        self.description = tk.StringVar()
        ttk.Label(setup, textvariable=self.description, wraplength=1020).pack(anchor="w", pady=10)
        self.models_frame = ttk.LabelFrame(setup, text="Models", padding=8)
        self.models_frame.pack(fill="x")
        self.refresh_models = ttk.Button(setup, text="Refresh installed Ollama models", command=lambda: self.action("check", {"inventory_only": True}))
        self.refresh_models.pack(anchor="w", pady=(5, 8))
        self.setup_widgets.append(self.refresh_models)
        tasks = ttk.LabelFrame(setup, text="Tasks to run", padding=8)
        tasks.pack(fill="x")
        self.task_vars = {}
        for column, domain in enumerate(("coding", "browser", "desktop")):
            group = ttk.Frame(tasks)
            group.grid(row=0, column=column, sticky="nw", padx=(0, 24))
            ttk.Label(group, text=domain.title()).pack(anchor="w")
            for task in TASKS.values():
                if task.domain == domain:
                    variable = tk.BooleanVar(value=False)
                    self.task_vars[task.id] = variable
                    box = ttk.Checkbutton(group, text=task.id, variable=variable)
                    box.pack(anchor="w", pady=1)
                    self.setup_widgets.append(box)
        limits = ttk.LabelFrame(setup, text="Run limits", padding=8)
        limits.pack(fill="x", pady=8)
        self.limit_vars = {}
        for index, (key, label) in enumerate((("repeats", "Repeats"), ("seconds", "Seconds"), ("tokens", "Tokens"),
                                               ("turns", "Turns"), ("tool_calls", "Tool calls"), ("output_tokens", "Output / call"))):
            ttk.Label(limits, text=label).grid(row=0, column=index, sticky="w", padx=(0, 8))
            variable = tk.StringVar()
            entry = ttk.Entry(limits, textvariable=variable, width=12)
            entry.grid(row=1, column=index, sticky="w", padx=(0, 8))
            self.limit_vars[key] = variable
            self.setup_widgets.append(entry)
        output = ttk.Frame(setup)
        output.pack(fill="x", pady=5)
        ttk.Label(output, text="Save runs in").pack(side="left", padx=(0, 8))
        self.output_parent = tk.StringVar(value=str(self.project / "runs"))
        self.output_entry = ttk.Entry(output, textvariable=self.output_parent)
        self.output_entry.pack(side="left", fill="x", expand=True)
        browse = ttk.Button(output, text="Browse", command=self.choose_output)
        browse.pack(side="left", padx=(8, 0))
        self.setup_widgets.extend([self.output_entry, browse])
        self.apply_button = ttk.Button(setup, text="Apply setup", command=self.apply_setup)
        self.apply_button.pack(anchor="w", pady=(7, 0))
        self.setup_widgets.append(self.apply_button)
        history = ttk.Frame(self.results_tab)
        history.pack(fill="x", pady=(0, 8))
        self.history = ttk.Combobox(history, state="readonly")
        self.history.pack(side="left", fill="x", expand=True)
        ttk.Button(history, text="Refresh saved runs", command=self.refresh_history).pack(side="left", padx=6)
        ttk.Button(history, text="Open saved run", command=self.open_history).pack(side="left")
        self.live = tk.StringVar(value="Start a run or open saved results.")
        ttk.Label(self.results_tab, textvariable=self.live, wraplength=1000).pack(anchor="w", pady=(0, 8))
        pane = ttk.Panedwindow(self.results_tab, orient="vertical")
        pane.pack(fill="both", expand=True)
        table = ttk.Frame(pane)
        self.tree = ttk.Treeview(table, columns=("task", "condition", "status", "success", "tokens", "seconds"), show="headings", height=8)
        for name, width in (("task", 140), ("condition", 190), ("status", 160), ("success", 70), ("tokens", 90), ("seconds", 80)):
            self.tree.heading(name, text=name.title())
            self.tree.column(name, width=width)
        scroll = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.select_result)
        pane.add(table, weight=1)
        self.details = tk.Text(pane, height=12, wrap="word", background="white", font=("Consolas", 10))
        pane.add(self.details, weight=1)
        self.set_text(self.details, "Select a completed row to see its final checks, actions and artifacts.")
        self.backend = tk.StringVar(value="Command backend connecting...")
        ttk.Label(frame, textvariable=self.backend, wraplength=1080).pack(anchor="w", pady=(8, 0))
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.refresh_history()
        self.poll()

    @staticmethod
    def set_text(widget, value):
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("end", value)
        widget.configure(state="disabled")

    def callback_error(self, kind, error, tb):
        logging.getLogger("ai4swe.application").error("GUI callback failed", exc_info=(kind, error, tb))
        self.show_error(f"Action failed: {error}. Details are in .runtime/application.log.")

    def show_error(self, message):
        self.local_error = message
        self.status.set(message)

    def action(self, name, payload):
        try:
            state = self.client.request(name, payload)
            self.local_error = None
            if "phase" in state:
                self.render(state)
            return state
        except (ApplicationError, ValueError, TypeError) as exc:
            self.show_error(str(exc))
            logging.getLogger("ai4swe.application").warning("GUI action %s: %s", name, exc)
            return None

    def load_preset(self):
        key = next((k for k, v in PRESETS.items() if v == self.preset.get()), None)
        if key is None:
            self.show_error("Choose Quick demo, Local coding pilot, or Study draft.")
            return
        self.action("configure", {"preset": key})

    def choose_config(self):
        path = filedialog.askopenfilename(parent=self.root, initialdir=self.project / "configs", title="Choose configuration", filetypes=[("JSON", "*.json")])
        if path:
            self.action("configure", {"config_path": path})

    def choose_output(self):
        path = filedialog.askdirectory(parent=self.root, initialdir=self.project, title="Save runs in")
        if path:
            self.output_parent.set(path)

    def apply_setup(self):
        try:
            limits = {k: float(v.get()) if k == "seconds" else int(v.get()) for k, v in self.limit_vars.items() if k != "repeats"}
            return self.action("configure", {"task_ids": [k for k, v in self.task_vars.items() if v.get()],
                                              "model_names": [v.get().strip() for v, _ in self.model_entries],
                                              "repeats": int(self.limit_vars["repeats"].get()), "limits": limits})
        except ValueError:
            self.show_error("Enter numbers for the limits and a whole number for repeats.")
            return None

    def save_config(self):
        state = self.apply_setup()
        if state is None:
            return
        path = filedialog.asksaveasfilename(parent=self.root, initialdir=self.project / "configs", defaultextension=".json", title="Save configuration")
        if path:
            write_json(Path(path), state["config"])
            self.status.set("Configuration saved: " + path)

    def start_batch(self):
        if self.apply_setup() is not None:
            self.action("start", {"output_parent": self.output_parent.get().strip() or str(self.project / "runs")})

    def refresh_history(self):
        try:
            entries = self.client.request("history")
            self.history_paths = {f"{e['name']}  |  {e['mode']}  |  {e['completed']}/{e['planned']}": e["path"] for e in entries}
            self.history["values"] = list(self.history_paths)
            if self.history_paths and self.history.get() not in self.history_paths:
                self.history.current(0)
        except ApplicationError as exc:
            self.status.set(str(exc))

    def open_history(self):
        path = self.history_paths.get(self.history.get())
        if path:
            self.action("inspect", {"path": path})
        else:
            self.status.set("Choose a saved batch first.")

    def select_result(self, event=None):
        selection = self.tree.selection()
        if not selection:
            return
        try:
            detail = self.client.request("results?" + urlencode({"run_id": selection[0]}))
            self.set_text(self.details, detail_text(detail))
        except ApplicationError as exc:
            self.status.set(str(exc))

    def render(self, state):
        if self.last_revision != state["revision"]:
            self.local_error = None
            self.last_revision = state["revision"]
        self.status.set(self.local_error or state["message"])
        self.live.set(live_text(state))
        planned = state["summary"]["planned"] if state.get("summary") else state["planned"]
        self.counts.set(f"{state['completed']} / {planned} completed  |  {state['successes']} successful")
        self.progress["value"] = state["completed"] / max(1, planned) * 100
        busy = state["phase"] in BUSY
        for widget in self.setup_widgets + [self.start, self.check_button]:
            widget.configure(state="disabled" if busy else "normal")
        self.preset_box.configure(state="disabled" if busy else "readonly")
        self.stop.configure(state="normal" if state["phase"] in {"running", "stopping"} else "disabled")
        fingerprint = digest(state["config"])
        if self.config_hash != fingerprint:
            self.config_hash, self.config = fingerprint, state["config"]
            cfg = self.config
            self.preset.set(PRESETS.get(state["preset"], "Custom configuration"))
            self.description.set(f"{cfg['mode'].upper()}  |  {len(cfg['models'])} models  |  {len(cfg['task_ids'])} tasks  |  "
                                 f"{state['planned']} runs. " + ("Quick demo uses scripted agents; no model calls." if cfg["mode"] == "synthetic"
                                                                else "Real models selected. Begin with a short coding pilot."))
            for key, variable in self.task_vars.items():
                variable.set(key in cfg["task_ids"])
            for key, variable in self.limit_vars.items():
                variable.set(str(cfg["repeats"] if key == "repeats" else cfg["limits"][key]))
            for child in self.models_frame.winfo_children():
                child.destroy()
            self.model_entries = []
            for index, model in enumerate(cfg["models"]):
                ttk.Label(self.models_frame, text=f"{model['id']} ({model['provider']})").grid(row=index, column=0, sticky="w", padx=(0, 10))
                variable = tk.StringVar(value=model["model"])
                entry = ttk.Combobox(self.models_frame, textvariable=variable, width=78)
                entry.grid(row=index, column=1, sticky="ew", pady=2)
                self.model_entries.append((variable, entry))
            self.models_frame.columnconfigure(1, weight=1)
        for model, (_, entry) in zip(self.config["models"], self.model_entries, strict=True):
            entry["values"] = [m["name"] for m in state["models"] if m["base_url"] == model["base_url"]]
            entry.configure(state="disabled" if busy or model["provider"] == "scripted" else "normal")
        key = (state.get("output"), len(state["results"]))
        if key != self.rows_key:
            self.rows_key = key
            existing = set(self.tree.get_children())
            wanted = {r["run_id"] for r in state["results"]}
            for row_id in existing - wanted:
                self.tree.delete(row_id)
            for row in state["results"]:
                values = (row["task_id"], row["condition"], row["status"], row["success"], row.get("tokens"), f"{row['elapsed_seconds']:.2f}")
                if row["run_id"] in existing:
                    self.tree.item(row["run_id"], values=values)
                else:
                    self.tree.insert("", "end", iid=row["run_id"], values=values)
            if state["results"] and not self.tree.selection():
                self.set_text(self.details, "Run results are ready. Select a row to inspect final checks and actions.")
        if state["phase"] == "running" and self.last_phase not in {"running", "stopping"}:
            self.tabs.select(self.results_tab)
        if state["phase"] in {"completed", "cancelled"} and self.last_phase in BUSY:
            self.refresh_history()
        self.last_phase = state["phase"]
        self.backend.set("Command backend connected. In the project folder: .venv\\Scripts\\python.exe -m ai4swe app status")

    def poll(self):
        if self.closed:
            return
        try:
            state = self.client.request()
            if state["shutdown_requested"]:
                self.closed = True
                self.root.destroy()
                return
            self.render(state)
            self.client.request("heartbeat", {"pid": os.getpid(), "revision": state["revision"]})
        except ApplicationError as exc:
            self.status.set(str(exc))
            self.backend.set("Command backend disconnected. Close and reopen the console.")
        except Exception as exc:
            logging.getLogger("ai4swe.application").exception("GUI refresh failed")
            self.status.set(f"Display error: {exc}. See .runtime/application.log.")
        finally:
            if not self.closed:
                self.root.after(400, self.poll)

    def close(self):
        try:
            state = self.client.request()
            if state["phase"] in {"running", "stopping"}:
                self.action("stop", {})
                self.status.set("Stopping the current run. Close again after it finishes.")
                return
        except ApplicationError:
            pass
        self.closed = True
        self.root.destroy()


def launch(project=None, connection=None):
    project = project_root(project)
    handler = configure_logging(project)
    server = None
    try:
        try:
            client = Client(connection, project, timeout=2)
            client.request("health")
        except ApplicationError:
            server = Server(Application(project), state_path(project, connection)).start()
            client = Client(server.path, timeout=2)
        root = tk.Tk()
        Console(root, client, project)
        root.mainloop()
    finally:
        if server:
            server.close()
        log = logging.getLogger("ai4swe.application")
        log.removeHandler(handler)
        handler.close()
