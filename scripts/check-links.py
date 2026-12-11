"""Check relative Markdown links in the new project docs and connected context notes."""
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

project = Path(__file__).resolve().parents[1]
workspace = project.parents[2]
documents = [project / "README.md", project / "progress.md", *project.glob("docs/*.md"),
             project / "experiments" / "README.md", workspace / "context" / "systems" / "ai4swe-experiment-harness.md"]
failures = []
checked = 0
for document in documents:
    if not document.exists():
        failures.append(f"missing document: {document}")
        continue
    content = re.sub(r"```[\s\S]*?```", "", document.read_text(encoding="utf-8"))
    for match in re.finditer(r"\[[^\]]*\]\((<[^>]+>|[^\s)]+)\)", content):
        target = match.group(1).strip("<>")
        if urlsplit(target).scheme or target.startswith("#"):
            continue
        path = (document.parent / unquote(target.split("#")[0])).resolve()
        checked += 1
        if not path.exists():
            failures.append(f"{document.name}: {target}")
print(f"Checked {checked} relative Markdown links")
if failures:
    raise SystemExit("\n".join(failures))
print("All relative targets exist")
