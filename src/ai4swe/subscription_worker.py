"""Trusted bootstrap: no CLI starts until the parent attaches a kill-on-close Job."""
import json
import subprocess
import sys


def main():
    packet = json.load(sys.stdin)
    result = subprocess.run(packet["argv"], input=packet["stdin"], cwd=packet["cwd"],
                            env=packet["env"], text=True, encoding="utf-8", creationflags=0x08000000)
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
