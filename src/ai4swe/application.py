"""Application actions shared by the GUI, command API and CLI clients."""
from __future__ import annotations

import copy
import json
import logging
import threading
import time
import uuid
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from .analysis import summarize
from .demo import ScriptedProvider, demo_batch
from .engine import now, run_batch
from .providers import Provider, request_json
from .schema import Batch, digest, plan, write_json

LOG = logging.getLogger("ai4swe.application")
BUSY = {"checking", "running", "stopping"}
PRESETS = {"quick-demo": "Quick demo", "local-pilot": "Local coding pilot", "study-draft": "Study draft"}


class ApplicationError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def project_root(path=None):
    if path is not None:
        return Path(path).expanduser().resolve()
    source_root = Path(__file__).resolve().parents[2]
    return source_root if (source_root / "configs").is_dir() else Path.cwd().resolve()


def read_batch(folder):
    folder = Path(folder).resolve()
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    if digest({k: v for k, v in manifest.items() if k != "manifest_hash"}) != manifest.get("manifest_hash"):
        raise ApplicationError("The saved batch manifest does not match its integrity hash.")
    results = []
    for expected in manifest["rows"]:
        path = folder / "attempts" / expected["run_id"] / "result.json"
        if path.exists():
            result = json.loads(path.read_text(encoding="utf-8"))
            if any(result[k] != expected[k] for k in ("run_id", "task_id", "condition", "repeat")):
                raise ApplicationError("A saved result does not match its batch plan.")
            if result["evidence_kind"] != manifest["config"]["mode"] or result["backend"] != manifest["config"]["backend"]:
                raise ApplicationError("Saved result evidence type differs from its batch.")
            results.append(result)
    return manifest, results, summarize(results, len(manifest["rows"]))


class Application:
    def __init__(self, root=None):
        self.root = project_root(root)
        self.runtime = self.root / ".runtime"
        self.runtime.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.cancel = threading.Event()
        self.shutdown_requested = threading.Event()
        self.thread = None
        self.revision = 0
        self.sequence = 0
        self.events = []
        self.phase = "idle"
        self.message = "Choose a setup and press Start. The quick demo needs no models."
        self.error = None
        self.output = None
        self.results = []
        self.summary = None
        self.models = []
        self.checks = []
        self.operation = None
        self.started = None
        self.ui = None
        self.preset = "quick-demo"
        self.batch = demo_batch(1, task_ids=["code-clamp"])
        saved = self.runtime / "configuration.json"
        if saved.exists():
            try:
                self.batch = Batch.read(saved)
                self.preset = "custom"
                self.message = "Saved configuration loaded. Start creates a fresh batch."
            except (ValueError, TypeError, KeyError, OSError):
                self.message = "Saved configuration could not be loaded. Quick demo is selected."
        self.record("ready", self.message)

    def record(self, kind, message, **data):
        with self.lock:
            self.sequence += 1
            self.revision += 1
            event = {"sequence": self.sequence, "time": now(), "kind": kind, "message": message, **data}
            self.events.append(event)
            self.events = self.events[-500:]
            LOG.info("%s", json.dumps(event))

    def require_idle(self):
        if self.phase in BUSY:
            raise ApplicationError("An operation is already active. Stop it or wait before changing setup.", 409)

    def resolve(self, path):
        path = Path(path).expanduser()
        return (path if path.is_absolute() else self.root / path).resolve()

    def configure(self, **options):
        allowed = {"preset", "config_path", "config", "task_ids", "model_ids", "model_names", "models", "repeats", "limits"}
        if set(options) - allowed:
            raise ApplicationError("Unknown configuration options: " + ", ".join(sorted(set(options) - allowed)))
        with self.lock:
            self.require_idle()
            if sum(k in options for k in ("preset", "config_path", "config")) > 1:
                raise ApplicationError("Choose one preset, config file, or config object.")
            candidate = self.batch
            preset = options.get("preset", "custom")
            if "preset" in options:
                if preset == "quick-demo":
                    candidate = demo_batch(1, task_ids=["code-clamp"])
                elif preset in {"local-pilot", "study-draft"}:
                    candidate = Batch.read(self.root / "configs" / (preset + ".json"))
                else:
                    raise ApplicationError("Unknown preset. Choose quick-demo, local-pilot, or study-draft.")
            elif "config_path" in options:
                candidate = Batch.read(self.resolve(options["config_path"]))
            elif "config" in options:
                candidate = Batch.from_dict(options["config"])
            values = asdict(candidate)
            for key in ("task_ids", "models", "repeats"):
                if key in options:
                    values[key] = options[key]
            if "model_ids" in options:
                ids = options["model_ids"]
                selected = {m["id"]: m for m in values["models"]}
                if not ids or len(set(ids)) != len(ids) or set(ids) - selected.keys():
                    raise ApplicationError("Model IDs must select unique models from the current setup.")
                values["models"] = [selected[mid] for mid in ids]
            if "model_names" in options:
                names = options["model_names"]
                if len(names) != len(values["models"]):
                    raise ApplicationError("Supply one model name per selected model.")
                for model, name in zip(values["models"], names, strict=True):
                    if name != model["model"]:
                        if model["provider"] == "scripted":
                            raise ApplicationError("Use a local/hosted preset to change real models.")
                        model["model"], model["revision"] = name, ""
                        installed = next((m for m in self.models if m["name"] == name
                                          and m["base_url"] == model["base_url"]), None)
                        if installed:
                            model["revision"] = installed["digest"]
                            model["family"] = installed.get("details", {}).get("family") or name
            if "limits" in options:
                values["limits"].update(options["limits"])
            candidate = Batch.from_dict(values)
            write_json(self.runtime / "configuration.json", asdict(candidate))
            self.batch, self.preset = candidate, preset
            self.message, self.error = f"Setup ready: {len(plan(candidate))} runs. Press Start when ready.", None
            if self.phase == "error":
                self.phase = "idle"
            self.record("configured", self.message, evidence_kind=candidate.mode)
        return self.state()

    def check(self, inventory_only=False):
        with self.lock:
            self.require_idle()
            self.phase, self.error = "checking", None
            self.operation = uuid.uuid4().hex
            self.message = "Reading installed models..." if inventory_only else "Checking model connections..."
            batch = self.batch
            self.record("checking", self.message)

        def work():
            inventory, checks = [], []
            try:
                endpoints = {m.base_url for m in batch.models if m.provider == "ollama"}
                if inventory_only and not endpoints:
                    endpoints.add("http://127.0.0.1:11434")
                for endpoint in sorted(endpoints):
                    data = request_json(endpoint.rstrip("/") + "/api/tags", timeout=5)
                    inventory.extend({**m, "base_url": endpoint} for m in data.get("models", []))
                if not inventory_only:
                    for model in batch.models:
                        try:
                            identity = {"synthetic": True} if model.provider == "scripted" else Provider(model).identity()
                            checks.append({"id": model.id, "available": True, "identity": identity})
                        except (ValueError, RuntimeError, OSError) as exc:
                            checks.append({"id": model.id, "available": False, "error": str(exc)})
                with self.lock:
                    self.models = inventory
                    self.checks = checks
                    failures = sum(not c["available"] for c in checks)
                    self.phase = "idle" if not failures else "error"
                    self.error = "; ".join(c["error"] for c in checks if not c["available"]) or None
                    self.message = (f"Found {len(inventory)} installed models." if inventory_only
                                    else f"Connection checks finished: {len(checks) - failures}/{len(checks)} available. No inference issued.")
                    self.record("checked", self.message)
            except Exception as exc:
                self.fail("Connection check failed", exc)

        self.thread = threading.Thread(target=work, daemon=True)
        self.thread.start()
        return self.state()

    def fail(self, description, error):
        LOG.exception(description)
        with self.lock:
            self.phase = "error"
            self.error = f"{type(error).__name__}: {error}"
            self.message = description + ": " + str(error)
            self.record("error", self.message)

    def start(self, output=None, output_parent=None, resume=False):
        with self.lock:
            self.require_idle()
            if output is not None and output_parent is not None:
                raise ApplicationError("Choose an output directory or parent folder, not both.")
            if resume and output is None:
                raise ApplicationError("Resume requires the exact batch output path.")
            batch = self.batch
            if output is not None:
                destination = self.resolve(output)
            else:
                parent = self.resolve(output_parent) if output_parent else self.root / "runs"
                name = f"{batch.name}-{datetime.now(UTC):%Y%m%d-%H%M%S}z-{uuid.uuid4().hex[:8]}"
                destination = parent / name
            if destination.exists() and not resume:
                raise ApplicationError("Output already exists. Choose a new path or explicitly resume it.")
            if resume:
                manifest, _, _ = read_batch(destination)
                batch = Batch.from_dict(manifest["config"])
            from .safety import validate_execution
            validate_execution(batch)
            self.cancel.clear()
            self.phase, self.error = "running", None
            self.batch, self.output = batch, destination
            self.results, self.summary = [], None
            self.operation = uuid.uuid4().hex
            self.started = time.monotonic()
            self.message = "Preparing the batch and checking model identities..."
            self.record("started", self.message, output=str(destination), evidence_kind=batch.mode)

        def progress(result, count, total):
            with self.lock:
                self.results = [r for r in self.results if r["run_id"] != result["run_id"]] + [result]
                self.message = f"{count}/{total} finished: {result['task_id']} / {result['condition']} / {result['status']}"
                self.record("progress", self.message, run_id=result["run_id"], success=result["success"])

        def work():
            try:
                kwargs = {"provider_factory": ScriptedProvider} if batch.mode == "synthetic" else {}
                results = run_batch(batch, destination, resume=resume, cancel=self.cancel, progress=progress, **kwargs)
                from .analysis import report
                summary = report(destination)
                with self.lock:
                    self.results, self.summary = results, summary
                    self.phase = "cancelled" if self.cancel.is_set() else "completed"
                    self.message = f"{summary['completed']}/{summary['planned']} runs finished. Results are ready."
                    self.record("finished", self.message, evidence_kind=batch.mode)
            except Exception as exc:
                self.fail("Run could not finish", exc)

        self.thread = threading.Thread(target=work, daemon=True)
        self.thread.start()
        return self.state()

    def stop(self):
        with self.lock:
            if self.phase not in {"running", "stopping"}:
                raise ApplicationError("There is no active run to stop.", 409)
            self.cancel.set()
            self.phase = "stopping"
            self.message = "Stop requested. Waiting for the current call to return or time out."
            self.record("stopping", self.message)
        return self.state()

    def inspect(self, path):
        with self.lock:
            self.require_idle()
            destination = self.resolve(path)
            _, results, summary = read_batch(destination)
            self.output, self.results, self.summary = destination, results, summary
            self.phase, self.error = "viewing", None
            self.message = "Viewing saved results. Setup for new runs is unchanged."
            self.record("viewing", self.message, output=str(destination))
        return self.state()

    def history(self):
        folders = set()
        runs = self.root / "runs"
        if runs.exists():
            folders.update(p.parent for pattern in ("*/manifest.json", "*/*/manifest.json") for p in runs.glob(pattern))
        if self.output:
            folders.add(self.output)
        entries = []
        for folder in sorted(folders, key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True)[:100]:
            try:
                manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
                count = sum((folder / "attempts" / r["run_id"] / "result.json").exists() for r in manifest["rows"])
                entries.append({"path": str(folder), "name": folder.name, "mode": manifest["config"]["mode"],
                                "completed": count, "planned": len(manifest["rows"])})
            except (OSError, ValueError, KeyError):
                continue
        return entries

    def detail(self, run_id):
        with self.lock:
            if self.output is None:
                raise ApplicationError("Open or start a batch first.")
            result = next((r for r in self.results if r["run_id"] == run_id), None)
            if result is None:
                raise ApplicationError("Unknown completed run ID.", 404)
            folder = self.output / "attempts" / run_id
        events = []
        trajectory = folder / "trajectory.jsonl"
        if trajectory.exists():
            with trajectory.open(encoding="utf-8") as handle:
                for line in handle:
                    event = json.loads(line)
                    if event["event"] not in {"model_request", "public_packet", "finish"}:
                        events.append(event)
        artifacts = [str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file() and "__pycache__" not in p.parts]
        return {"result": result, "events": events[-100:], "artifacts": sorted(artifacts)[:100], "folder": str(folder)}

    def heartbeat(self, pid, revision):
        with self.lock:
            self.ui = {"pid": pid, "rendered_revision": revision, "last_seen": time.monotonic()}
        return {"ok": True}

    def state(self):
        with self.lock:
            rows = plan(self.batch)
            ui = dict(self.ui) if self.ui else None
            if ui:
                ui["attached"] = time.monotonic() - ui.pop("last_seen") < 5
            data = {"revision": self.revision, "phase": self.phase, "message": self.message, "error": self.error,
                    "project": str(self.root), "preset": self.preset, "config": asdict(self.batch),
                    "planned": len(rows), "completed": len(self.results), "successes": sum(r["success"] for r in self.results),
                    "output": str(self.output) if self.output else None, "results": copy.deepcopy(self.results),
                    "summary": copy.deepcopy(self.summary), "models": copy.deepcopy(self.models), "checks": copy.deepcopy(self.checks),
                    "operation": self.operation, "ui": ui, "shutdown_requested": self.shutdown_requested.is_set(),
                    "elapsed_seconds": time.monotonic() - self.started if self.started and self.phase in BUSY else None}
        if data["phase"] in {"running", "stopping"} and data["output"]:
            completed = {r["run_id"] for r in data["results"]}
            pending = next((r for r in rows if r["run_id"] not in completed), None)
            if pending:
                live = Path(data["output"]) / "attempts" / pending["run_id"] / "live.json"
                try:
                    data["live"] = {**pending, **json.loads(live.read_text(encoding="utf-8"))}
                except (ValueError, OSError):
                    data["live"] = pending
        return data

    def shutdown(self):
        with self.lock:
            self.require_idle()
            self.shutdown_requested.set()
            self.record("shutdown", "Application shutdown requested.")
        return {"ok": True}
