from __future__ import annotations

import importlib.util
import platform
import shutil
import sys
from dataclasses import asdict

from .engine import machine_info
from .providers import ProviderError, request_json


def doctor(batch=None):
    result = {"machine": machine_info(), "dependencies": {}, "models": [], "notes": []}
    for name in ("playwright", "psutil", "pywinauto"):
        result["dependencies"][name] = importlib.util.find_spec(name) is not None
    if result["dependencies"]["playwright"]:
        try:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                result["browser"] = {"available": True, "version": browser.version}
                browser.close()
        except Exception as exc:
            result["browser"] = {"available": False, "error": type(exc).__name__, "fix": "python -m playwright install chromium"}
    result["desktop"] = {"platform": platform.system(),
                         "adapter_installed": result["dependencies"]["pywinauto"] if sys.platform == "win32"
                         else bool(shutil.which("swiftc") and shutil.which("osascript")) if sys.platform == "darwin" else False,
                         "live_accessibility": "requires native fixture integration test"}
    try:
        data = request_json("http://127.0.0.1:11434/api/tags", timeout=3)
        result["ollama"] = {"available": True, "models": data.get("models", [])}
    except ProviderError as exc:
        result["ollama"] = {"available": False, "error": str(exc)}
    if batch:
        from .providers import Provider
        for model in batch.models:
            try:
                identity = {"synthetic": True} if model.provider == "scripted" else Provider(model).identity()
                result["models"].append({"id": model.id, "available": True, "config": asdict(model), "identity": identity})
            except ProviderError as exc:
                result["models"].append({"id": model.id, "available": False, "error": str(exc)})
    result["notes"] = ["Read-only probes; no model inference, downloads, or hosted billing.",
                       "VRAM and service RSS are distinct; GPU memory is not inferred from Windows AdapterRAM.",
                       "Native desktop automation needs an interactive session; macOS also needs Accessibility permission."]
    return result
