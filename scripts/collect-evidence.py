"""Curate local initialization evidence; never upload or contact a model provider."""
import hashlib
import json
import shutil
from datetime import UTC, datetime
from pathlib import Path

from ai4swe.schema import digest, write_json

ROOT = Path(__file__).resolve().parents[1]
BATCHES = {
    "bringup-pilot": "local-pilot-20261111-01",
    "structured-pilot": "local-structured-pilot-20261111-02",
    "synthetic-matrix": "synthetic-240-20261111-01",
    "native-controls": "native-controls-20261111-01",
}


def collect():
    audits = []
    for label, name in BATCHES.items():
        source = ROOT / "runs" / name
        destination = ROOT / "experiments" / "evidence" / label
        destination.mkdir(parents=True, exist_ok=True)
        manifest = json.loads((source / "manifest.json").read_text(encoding="utf-8"))
        snapshot = source / "protocol" / "source" / "ai4swe"
        fingerprint = digest({str(p.relative_to(snapshot)): p.read_bytes().hex() for p in sorted(snapshot.rglob("*"))
                              if p.is_file() and "__pycache__" not in p.parts and p.suffix in {".py", ".ps1", ".swift"}})
        if fingerprint != manifest["source_hash"]:
            raise ValueError(f"source snapshot differs from manifest: {name}")
        shutil.copyfile(source / "manifest.json", destination / "manifest.json")
        for path in (source / "protocol").rglob("*"):
            if path.is_file() and "__pycache__" not in path.parts and path.suffix in {".py", ".ps1", ".swift", ".json"}:
                target = destination / path.relative_to(source)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, target)
        for filename in ("report.md", "summary.json", "summary.csv"):
            path = source / "analysis" / filename
            if path.exists():
                shutil.copyfile(path, destination / filename)
        results = []
        diagnostics = []
        for row in manifest["rows"]:
            folder = source / "attempts" / row["run_id"]
            if not (folder / "result.json").exists():
                continue
            result = json.loads((folder / "result.json").read_text(encoding="utf-8"))
            results.append(result)
            if label.endswith("pilot"):
                target = destination / "trajectories" / (row["run_id"] + ".jsonl")
                target.parent.mkdir(exist_ok=True)
                shutil.copyfile(folder / "trajectory.jsonl", target)
                events = [json.loads(line) for line in (folder / "trajectory.jsonl").read_text(encoding="utf-8").splitlines()]
                diagnostics.append({"run_id": row["run_id"], "condition": row["condition"],
                                    "status": result["status"], "success": result["success"],
                                    "quality": result["quality"], "tokens": result["tokens"],
                                    "seconds": result["elapsed_seconds"],
                                    "protocol_errors": sum(e["event"] == "protocol_error" for e in events),
                                    "tool_errors": sum(e["event"] == "tool_result" and "error" in e["observation"] for e in events)})
        write_json(destination / "trial-results.json", results)
        if diagnostics:
            write_json(destination / "diagnostics.json", diagnostics)
        audits.append({"batch": name, "label": label, "snapshot_matches_manifest": True,
                       "planned": len(manifest["rows"]), "completed": len(results),
                       "successes": sum(r["success"] for r in results), "evidence_kind": manifest["config"]["mode"]})
    write_json(ROOT / "experiments" / "batch-audit.json", audits)
    evidence = ROOT / "experiments"
    hashes = [{"path": str(p.relative_to(evidence)).replace("\\", "/"),
               "sha256": hashlib.sha256(p.read_bytes()).hexdigest(), "bytes": p.stat().st_size}
              for p in sorted(evidence.rglob("*"))
              if p.is_file() and p.name != "evidence-manifest.json" and "__pycache__" not in p.parts
              and not p.name.endswith("process-id.txt")]
    write_json(evidence / "evidence-manifest.json", {"created_at": datetime.now(UTC).isoformat(),
                                                    "provenance": "Local AI4SWE initialization; paths relative to experiments/",
                                                    "files": hashes})
    print(json.dumps(audits, indent=2))


if __name__ == "__main__":
    collect()
