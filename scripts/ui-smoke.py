"""Legacy filename: exercise command actions and view data without UI automation."""
import argparse
import json
from pathlib import Path

from ai4swe.application import Application, project_root
from ai4swe.control import Client, Server
from ai4swe.schema import write_json
from ai4swe.ui import detail_text


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--result", default="experiments/application-command-smoke.json")
    parser.add_argument("--project")
    options = parser.parse_args()
    root = project_root(options.project)
    server = None
    try:
        try:
            client = Client(root=root)
            client.request("health")
        except ValueError:
            server = Server(Application(root)).start()
            client = Client(server.path)
        client.request("configure", {"preset": "quick-demo", "task_ids": ["code-clamp", "code-slug", "code-csv"]})
        client.request("start", {})
        state = client.wait(120)
        detail = client.request("results?run_id=" + state["results"][0]["run_id"]) if state["results"] else None
        checks = {"completed": state["completed"] == 12, "successes": state["successes"] == 12,
                  "synthetic": state["config"]["mode"] == "synthetic", "saved_checks": detail is not None and "PASS" in detail_text(detail)}
        result = {"passed": all(checks.values()), "checks": checks, "output": state["output"],
                  "ui_automation": False, "description": "Command API and view-data smoke; no GUI inputs or screenshots."}
        target = Path(options.result)
        write_json(target if target.is_absolute() else root / target, result)
        print(json.dumps(result, indent=2))
        return 0 if result["passed"] else 1
    finally:
        if server:
            server.close()


if __name__ == "__main__":
    raise SystemExit(main())
