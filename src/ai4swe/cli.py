from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .schema import write_json

# Trimmed for the ai4swe-pairs repository: only the compact plan/code campaign, the WASI
# sandbox and the VM passthrough remain. The compact branch below is unchanged from the
# original CLI; see CHANGES_FROM_ORIGINAL.md for the removed exploratory commands.


def parser():
    p = argparse.ArgumentParser(prog="ai4swe", description="CSCI 680 solo/fixed-pair experiment harness")
    sub = p.add_subparsers(dest="command", required=True)
    vm_command = sub.add_parser("vm", help="portable VM preparation and controls; no host reboot or feature changes", add_help=False)
    vm_command.add_argument("vm_args", nargs=argparse.REMAINDER)
    sandbox = sub.add_parser("sandbox", help="prepare or verify isolated Python; never invokes a model")
    sandbox.add_argument("operation", choices=("prepare", "check", "self-test"))
    sandbox.add_argument("--output")
    compact = sub.add_parser('compact', help='durable two-stage coding campaign with automatic quotas and reports')
    compact.add_argument('operation', choices=('prepare', 'run', 'auto', 'daemon', 'status', 'stop', 'report', 'worker'))
    compact.add_argument('--output')
    compact.add_argument('--packet')
    compact.add_argument('--calibration', action='store_true')
    compact.add_argument('--calibration-output')
    compact.add_argument('--repeats', type=int, default=3)
    compact.add_argument('--tier', choices=('repair', 'implement', 'mid'), default='repair')
    compact.add_argument('--initial-minutes', type=int, default=90)
    compact.add_argument('--deadline')
    compact.add_argument('--minutes', type=int, default=480)
    compact.add_argument('--max-jobs', type=int)
    return p


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "vm":
        from .vm import main as vm_main
        return vm_main(argv[1:])
    args = parser().parse_args(argv)
    try:
        if args.command == 'compact':
            from . import compact_campaign
            if args.operation == 'worker':
                from .compact_worker import execute
                if not args.packet:
                    raise ValueError('A controller packet is required')
                outcome = execute(args.packet)
                value = {k: outcome[k] for k in ('status', 'known_tokens', 'unknown')}
            else:
                if not args.output:
                    raise ValueError('A campaign output folder is required')
                if args.operation == 'prepare':
                    value = compact_campaign.prepare(args.output, args.repeats, args.calibration,
                                                     args.initial_minutes, args.deadline, args.tier)
                elif args.operation == 'run':
                    value = compact_campaign.run(args.output, args.minutes, args.max_jobs)
                elif args.operation == 'auto':
                    value = compact_campaign.auto(args.output, args.calibration_output, args.minutes)
                elif args.operation == 'daemon':
                    from .compact_daemon import run as daemon_run
                    value = daemon_run(args.output, args.calibration_output)
                elif args.operation == 'stop':
                    (Path(args.output) / 'STOP').write_text('Explicit campaign stop\n')
                    value = {'stop_requested': True}
                elif args.operation == 'report':
                    value = compact_campaign.export(args.output)
                else:
                    value = compact_campaign.status(args.output)
            print(json.dumps(value, indent=2))
            return 0
        if args.command == "sandbox":
            from .sandbox import prepare, readiness, self_test
            result = {"prepare": prepare, "check": readiness, "self-test": self_test}[args.operation]()
            if args.output:
                write_json(Path(args.output), result)
            print(json.dumps(result, indent=2))
            return 1 if result.get("passed") is False else 0
        raise ValueError("unknown command")
    except (ValueError, OSError, RuntimeError) as exc:
        print(f"ai4swe: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
