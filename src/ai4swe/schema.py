from __future__ import annotations

import hashlib
import json
import math
import random
import re
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.parse import urlparse


def canonical(value) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def digest(value) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def write_json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    # Windows readers/antivirus may briefly deny replacement while a GUI/CLI
    # observer reads the previous snapshot. Retain atomic replacement and retry.
    for attempt in range(20):
        try:
            temp.replace(path)
            break
        except PermissionError:
            if attempt == 19:
                raise
            time.sleep(0.01)


@dataclass(frozen=True)
class Limits:
    seconds: float = 180
    tokens: int = 24000
    turns: int = 40
    tool_calls: int = 30
    output_tokens: int = 2048
    verification_seconds: float = 0

    def __post_init__(self):
        for key, val in asdict(self).items():
            if key == "verification_seconds" and val == 0 and not isinstance(val, bool):
                continue  # Legacy batches reserved no verification time.
            if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val) or val <= 0:
                raise ValueError(f"limits.{key} must be positive and finite")
            if key not in {"seconds", "verification_seconds"} and not isinstance(val, int):
                raise ValueError(f"limits.{key} must be an integer")
        if self.verification_seconds >= self.seconds:
            raise ValueError("verification reserve must be smaller than the total time limit")


@dataclass(frozen=True)
class Model:
    id: str
    provider: str
    model: str
    family: str
    base_url: str = "http://127.0.0.1:11434"
    key_env: str = ""
    context: int = 8192
    temperature: float = 0.2
    revision: str = ""
    think: bool | None = False
    effort: str | None = None
    input_usd_per_million: float | None = None
    output_usd_per_million: float | None = None

    def __post_init__(self):
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", self.id):
            raise ValueError("model.id must be a lowercase identifier")
        if self.provider not in {"scripted", "ollama", "openai", "anthropic",
                                 "codex-subscription", "claude-subscription", "google-subscription"}:
            raise ValueError(f"unknown provider: {self.provider}")
        if self.provider.endswith("-subscription"):
            if self.effort not in {"low", "medium", "high"} or self.key_env:
                raise ValueError("subscription providers require low/medium/high effort and no API key")
        if not self.model or not self.family or self.context < 512:
            raise ValueError("model name, family, and context >= 512 are required")
        parsed = urlparse(self.base_url)
        if (parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password
                or parsed.query or parsed.fragment):
            raise ValueError("base_url must be an HTTP(S) URL without embedded credentials")
        if parsed.scheme != "https" and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
            raise ValueError("non-loopback model endpoints require HTTPS")
        if not isinstance(self.temperature, (int, float)) or not math.isfinite(self.temperature):
            raise ValueError("temperature must be finite")
        for price in (self.input_usd_per_million, self.output_usd_per_million):
            if price is not None and (not math.isfinite(price) or price < 0):
                raise ValueError("prices must be nonnegative and finite")


@dataclass(frozen=True)
class Batch:
    name: str
    models: tuple[Model, ...]
    task_ids: tuple[str, ...]
    repeats: int = 5
    seed: int = 680
    mode: str = "pilot"
    backend: str = "native"
    limits: Limits = field(default_factory=Limits)
    sampling: str = "full"
    pairing: str = "distinct-configs"
    protocol: str = "json-actions-v1"

    def __post_init__(self):
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", self.name):
            raise ValueError("batch.name must be a lowercase identifier")
        if self.mode not in {"synthetic", "pilot", "scored"} or self.backend not in {"native", "simulated", "wasi", "vm"}:
            raise ValueError("invalid batch mode/backend")
        if self.sampling not in {"full", "small-matrix"}:
            raise ValueError("invalid sampling design")
        if self.pairing not in {"distinct-configs", "cross-model", "all-configs", "solo"}:
            raise ValueError("invalid pairing design")
        if self.protocol not in {'json-actions-v1', 'coding-actions-v2'}:
            raise ValueError('Unknown action protocol')
        if self.sampling == "small-matrix" and (self.mode != "pilot" or self.repeats != 1 or len(self.models) < 2):
            raise ValueError("small matrix requires a pilot, one repeat and at least two models")
        if not isinstance(self.repeats, int) or isinstance(self.repeats, bool) or not 1 <= self.repeats <= 100:
            raise ValueError("repeats must be an integer in 1..100")
        if not self.models or len({m.id for m in self.models}) != len(self.models):
            raise ValueError("models must have unique IDs")
        if not self.task_ids or len(set(self.task_ids)) != len(self.task_ids):
            raise ValueError("task_ids must be nonempty and unique")
        if self.mode != "synthetic" and (self.backend == "simulated" or any(m.provider == "scripted" for m in self.models)):
            raise ValueError("scripted providers and simulated environments are synthetic only")
        if self.mode == "scored":
            if any(m.provider.endswith("-subscription") for m in self.models):
                raise ValueError("subscription CLI transports are calibration pilots; immutable model/control attestation is unavailable")
            if self.repeats != 5 or len(self.models) < 2:
                raise ValueError("scored study requires five repeats and at least two models")
            if len({m.family for m in self.models}) != len(self.models):
                raise ValueError("scored models need distinct declared families")
            if any(not m.revision for m in self.models):
                raise ValueError("scored models require pinned revisions/digests")

    @classmethod
    def read(cls, path):
        obj = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        return cls.from_dict(obj)

    @classmethod
    def from_dict(cls, value):
        obj = dict(value)
        obj["models"] = tuple(Model(**m) for m in obj["models"])
        obj["task_ids"] = tuple(obj["task_ids"])
        obj["limits"] = Limits(**obj.get("limits", {}))
        batch = cls(**obj)
        from .tasks import TASKS
        if set(batch.task_ids) - TASKS.keys():
            raise ValueError("unknown tasks: " + str(sorted(set(batch.task_ids) - TASKS.keys())))
        if batch.backend == "wasi" and any(TASKS[t].domain != "coding" for t in batch.task_ids):
            raise ValueError("WASI sandbox batches support coding tasks only; UI tasks need an isolated VM")
        if batch.backend == 'simulated' and any(TASKS[t].suite in {'ui-1', 'ui-2', 'ui-2-visual', 'ui-3', 'ui-4'} for t in batch.task_ids):
            raise ValueError('UI-1/UI-2 fixtures require the disposable VM backend')
        if batch.mode == "scored":
            counts = {d: sum(TASKS[t].domain == d for t in batch.task_ids) for d in ("coding", "browser", "desktop")}
            if set(counts.values()) != {4}:
                raise ValueError("scored study requires four tasks per domain")
        return batch


def plan(batch: Batch) -> list[dict]:
    conditions = []
    for model in batch.models:
        conditions.append({"condition": f"solo-{model.id}", "leader": None, "worker": model.id})
    for leader in batch.models:
        for worker in batch.models:
            physical_differs = (leader.provider, leader.model) != (worker.provider, worker.model)
            include = (batch.pairing == "all-configs" or
                       batch.pairing == "cross-model" and physical_differs or
                       batch.pairing == "distinct-configs" and leader.id != worker.id)
            if include:
                conditions.append({"condition": f"{leader.id}-leads-{worker.id}", "leader": leader.id, "worker": worker.id})
    rows = [dict(task_id=t, repeat=r, **c) for t in batch.task_ids for r in range(1, batch.repeats + 1) for c in conditions]
    rng = random.Random(batch.seed)
    if batch.sampling == "small-matrix":
        # Every condition has the same anchor task. Additional tasks rotate the
        # solo model, supplying broad coverage without pretending to be factorial.
        anchor = [dict(task_id=batch.task_ids[0], repeat=1, **c) for c in conditions]
        rng.shuffle(anchor)
        extras = [dict(task_id=t, repeat=1, **conditions[i % len(batch.models)])
                  for i, t in enumerate(batch.task_ids[1:])]
        rows = []
        while anchor or extras:
            if anchor:
                rows.append(anchor.pop(0))
            if extras:
                rows.append(extras.pop(0))
    else:
        rng.shuffle(rows)
    for index, row in enumerate(rows):
        row["index"] = index
        row["run_id"] = f"{index:04d}-{row['task_id']}-{row['condition']}-r{row['repeat']}"
    return rows
