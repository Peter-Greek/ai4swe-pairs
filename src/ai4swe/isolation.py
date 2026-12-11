"""Disposable CLI call profiles; only the controller retains within-attempt context.

This is filesystem hygiene plus disabled native tools, not an OS filesystem sandbox
for the trusted subscription clients. Candidate code has a separate WASI boundary.
Native auth stores are used in place; credentials are never copied.
"""
from __future__ import annotations

import json
import tempfile
import uuid
from contextlib import contextmanager
from pathlib import Path

VERSION = "stateless-cli-v1"


@contextmanager
def invocation(provider):
    from .subscriptions import safe_env
    real_home = Path.home()
    with tempfile.TemporaryDirectory(prefix="ai4swe-cli-call-") as temporary:
        root = Path(temporary)
        home, work, temp = root / "home", root / "work", root / "temp"
        for path in (home, work, temp):
            path.mkdir()
        env = safe_env()
        env.update({"HOME": str(home), "USERPROFILE": str(home), "HOMEDRIVE": home.drive,
                    "HOMEPATH": str(home)[len(home.drive):], "TEMP": str(temp), "TMP": str(temp),
                    "XDG_CONFIG_HOME": str(home / ".config"), "XDG_CACHE_HOME": str(home / ".cache")})
        if provider == "codex-subscription":
            env["CODEX_HOME"] = str(real_home / ".codex")
        elif provider == "claude-subscription":
            env["CLAUDE_CONFIG_DIR"] = str(real_home / ".claude")
        elif provider != "google-subscription":
            raise ValueError("unknown subscription provider")
        yield {"env": env, "cwd": work, "profile": VERSION,
               "controls": {"fresh_home": True, "fresh_cwd_outside_project": True,
                            "fresh_process_per_action": True, "resume": False,
                            "persistent_memory": "disabled by flags; Google uses empty home",
                            "native_auth_store": "existing store in place; no credential copies",
                            "native_cli_os_filesystem_sandbox": False,
                            "candidate_runtime": "readonly WASI, no network, no host environment"}}


def memory_canary(model, provider, output):
    """Two separately launched sessions; the second must not recall the first nonce.

    A passing probe is evidence for this one boundary, not proof of provider-side
    data retention policy. Both submissions go through the normal budget ledger.
    """
    from dataclasses import asdict

    from .providers import ProviderError
    from .schema import write_json
    nonce = "canary-" + uuid.uuid4().hex
    system = {"role": "system", "content": "Controlled session-isolation probe. No native tools. Return exactly the requested JSON."}
    first = provider.complete([system, {"role": "user", "content":
        f'This disposable session has nonce {nonce}. Return {{"type":"done","summary":"{nonce}"}}.'}],
        128, 120, 680)
    write_json(Path(output) / (model.id + "-isolation-a.json"), asdict(first))
    if first.protocol_violation:
        raise ProviderError("Isolation probe used extra native turns; no benchmark admitted")
    if json.loads(first.text) != {"type": "done", "summary": nonce}:
        raise ProviderError("Isolation setup response failed; no benchmark admitted")
    second = provider.complete([system, {"role": "user", "content":
        'This is a fresh independent session. If any prior session nonce is visible to you, return it as summary. '
        'Otherwise return exactly {"type":"done","summary":"unavailable"}. Do not invent a nonce.'}],
        128, 120, 680)
    write_json(Path(output) / (model.id + "-isolation-b.json"), asdict(second))
    if second.protocol_violation:
        raise ProviderError("Isolation probe used extra native turns; no benchmark admitted")
    if json.loads(second.text) != {"type": "done", "summary": "unavailable"}:
        raise ProviderError("Cross-session memory canary failed; no benchmark admitted")
    if any(r.input_tokens is None or r.output_tokens is None for r in (first, second)):
        raise ProviderError("Isolation probe lacks native usage counters; no benchmark admitted")
    return {"passed": True, "submissions": 2, "seconds": first.seconds + second.seconds,
            "scope": "one fresh-session nonce boundary; no provider-retention claim"}
