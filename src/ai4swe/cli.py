from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .analysis import report
from .control import add_commands
from .demo import ScriptedProvider, demo_batch
from .doctor import doctor
from .engine import freeze, run_batch
from .schema import Batch, plan, write_json
from .tasks import SUITE_VERSION, TASKS, suite_hash


def parser():
    p = argparse.ArgumentParser(prog="ai4swe", description="CSCI 680 solo/fixed-pair experiment harness")
    sub = p.add_subparsers(dest="command", required=True)
    d = sub.add_parser("doctor", help="read-only machine/tool/model probes; no inference")
    d.add_argument("--config")
    d.add_argument("--output")
    sub.add_parser("tasks", help="show public task goals")
    vm_command = sub.add_parser("vm", help="portable VM preparation and controls; no host reboot or feature changes", add_help=False)
    vm_command.add_argument("vm_args", nargs=argparse.REMAINDER)
    for name in ("plan", "freeze", "run"):
        command = sub.add_parser(name)
        command.add_argument("--config", required=True)
        if name != "plan":
            command.add_argument("--output", required=True)
        else:
            command.add_argument("--output")
        if name == "run":
            command.add_argument("--resume", action="store_true")
    d = sub.add_parser("demo", help="run scripted synthetic validation; never a scored benchmark")
    d.add_argument("--output", required=True)
    d.add_argument("--repeats", type=int, default=5)
    d.add_argument("--backend", choices=("simulated", "native"), default="simulated")
    d.add_argument("--tasks", nargs="+")
    d.add_argument("--resume", action="store_true")
    r = sub.add_parser("report")
    r.add_argument("batch")
    export = sub.add_parser("export", help="export scored outcomes grouped by full task")
    export.add_argument("batch")
    export.add_argument("--output", required=True)
    bill = sub.add_parser("reconcile", help="import actual hosted charges by response ID")
    bill.add_argument("batch")
    bill.add_argument("--csv", required=True)
    ui = sub.add_parser("ui", help="open the experiment console and its command backend")
    ui.add_argument("--project")
    ui.add_argument("--state")
    add_commands(sub)
    sandbox = sub.add_parser("sandbox", help="prepare or verify isolated Python; never invokes a model")
    sandbox.add_argument("operation", choices=("prepare", "check", "self-test"))
    sandbox.add_argument("--output")
    night = sub.add_parser("overnight", help="prepare, explicitly launch, inspect or stop a guarded night run")
    night.add_argument("operation", choices=("prepare", "run", "status", "stop"))
    night.add_argument("--plan")
    night.add_argument("--output")
    night.add_argument("--confirm")
    night.add_argument("--require-conductor", action="store_true", help="prepare a plan requiring fresh explicit AI check-ins")
    conductor = sub.add_parser("conductor", help="explicit AI heartbeat or read-only night-run status")
    conductor.add_argument("operation", choices=("heartbeat", "status"))
    conductor.add_argument("--plan", required=True)
    calibration = sub.add_parser("calibrate", help="prepare/run serial subscription-only timing pilots")
    calibration.add_argument("operation", choices=("prepare", "smoke", "run", "status", "stop", "report"))
    calibration.add_argument("--output", required=True)
    calibration.add_argument("--providers", nargs="+", choices=("terra", "haiku", "hydrogen"))
    calibration.add_argument("--tasks", nargs="+")
    calibration.add_argument("--repeats", type=int, default=2)
    calibration.add_argument("--prior", nargs="+", help="terminal diagnostic roots whose usage must carry forward")
    calibration.add_argument("--design", choices=("solo", "matrix"), default="solo")
    calibration.add_argument("--turns", type=int, default=16, help="shared leader/worker turn allowance; frozen before execution")
    calibration.add_argument("--sampling", choices=("full", "small-matrix"), default="full")
    calibration.add_argument("--seconds", type=float, default=900, help="total per-trial time including verification")
    calibration.add_argument("--deadline", help="absolute timezone-aware stop deadline")
    reasoning = sub.add_parser("reasoning", help="prepare or explicitly start the isolated reasoning/effort study")
    reasoning.add_argument("operation", choices=("prepare", "doctor", "start"))
    reasoning.add_argument("--output")
    reasoning.add_argument("--stage", choices=("pilot", "effort-screen", "factorial"), default="factorial")
    reasoning.add_argument("--repeats", type=int, default=1)
    reasoning.add_argument("--same-model-controls", action="store_true")
    reasoning.add_argument("--seed", type=int, default=680)
    reasoning.add_argument("--plan", help="prepared reasoning directory, required for start")
    reasoning.add_argument("--deadline", help="absolute timezone-aware stop deadline, required for start")
    reasoning.add_argument("--max-trials", type=int)
    reasoning.add_argument("--max-requests", type=int)
    reasoning.add_argument("--max-tokens", type=int)
    compact = sub.add_parser('compact', help='durable two-stage coding campaign with automatic quotas and reports')
    compact.add_argument('operation', choices=('prepare', 'run', 'auto', 'daemon', 'status', 'stop', 'report', 'worker'))
    compact.add_argument('--output')
    compact.add_argument('--packet')
    compact.add_argument('--calibration', action='store_true')
    compact.add_argument('--calibration-output')
    compact.add_argument('--repeats', type=int, default=3)
    compact.add_argument('--tier', choices=('repair', 'implement', 'mid', 'opus', 'frontier', 'frontier2', 'frontier2b'),
                         default='repair')
    compact.add_argument('--families', nargs='+', help='frontier tiers only: the families to include')
    compact.add_argument('--band', choices=('screen', 'rescreen', 'medium', 'hard'), help='frontier tiers only')
    compact.add_argument('--initial-minutes', type=int, default=90)
    compact.add_argument('--deadline')
    compact.add_argument('--minutes', type=int, default=480)
    compact.add_argument('--max-jobs', type=int)
    study = sub.add_parser('coding-study', help='calibrate a fixed coding protocol, then collect prospective held-out data')
    study.add_argument('operation', choices=('probe', 'calibrate', 'prepare', 'run', 'status', 'stop'))
    study.add_argument('--output', required=True)
    study.add_argument('--baseline')
    study.add_argument('--admission')
    study.add_argument('--repeats', type=int, default=3)
    study.add_argument('--deadline')
    suite = sub.add_parser('suite', help='unified VM coding/browser/visual-desktop preparation, tests and bounded execution')
    suite.add_argument('operation', choices=('prepare', 'doctor', 'self-test', 'run', 'status', 'stop', 'report'))
    suite.add_argument('--output')
    suite.add_argument('--plan')
    suite.add_argument('--models', nargs='+', choices=('luna', 'terra', 'sol', 'haiku', 'opus', 'hydrogen', 'argon'), default=['luna', 'haiku'])
    suite.add_argument('--efforts', nargs='+', choices=('low', 'medium', 'high'), default=['low'])
    suite.add_argument('--domains', nargs='+', choices=('coding', 'browser', 'desktop'), default=['coding', 'browser', 'desktop'])
    suite.add_argument('--tasks', nargs='+')
    suite.add_argument('--pairing', choices=('solo', 'cross-model', 'all-configs'), default='cross-model')
    suite.add_argument('--repeats', type=int, default=1)
    suite.add_argument('--deadline')
    suite.add_argument('--max-trials', type=int)
    suite.add_argument('--max-requests', type=int)
    suite.add_argument('--max-tokens', type=int)
    suite.add_argument('--codex-quota-ceiling', type=int, choices=(80, 95), default=80)
    suite.add_argument('--select', nargs='+', help='run only these frozen run IDs (suite run)')
    suite.add_argument('--model-requests', nargs='+', default=[], help='per-model request caps, e.g. luna-low=60')
    suite.add_argument('--model-tokens', nargs='+', default=[],
                       help='per-model conservative token caps, e.g. luna-low=900000')
    suite.add_argument('--solver', choices=('reference', 'wrong'), default='reference',
                       help='self-test policy; wrong applies UI-2 wrong policies that must fail')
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
                                                     args.initial_minutes, args.deadline, args.tier,
                                                     args.families, args.band)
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
        if args.command == 'coding-study':
            from . import coding_study
            root = Path(args.output).resolve()
            if args.operation == 'probe':
                value = coding_study.probe(root)
            elif args.operation == 'calibrate':
                if not args.admission:
                    raise ValueError('Calibration requires --admission with passed native probes')
                value = coding_study.calibrate(root, args.admission)
            elif args.operation == 'prepare':
                if not args.baseline:
                    raise ValueError('Measurement preparation requires --baseline with a passed calibration')
                document = coding_study.prepare(root, args.baseline, args.repeats, args.deadline)
                value = {'prepared': True, 'armed': False, 'rows': len(document['rows']), 'deadline': document['deadline']}
            elif args.operation == 'run':
                value = coding_study.run(root)
            elif args.operation == 'stop':
                (root / 'STOP').write_text('Explicit coding-study stop\n')
                for p in root.glob('cells/*/permit.json'):
                    (p.parent / 'STOP').write_text('Explicit coding-study stop\n')
                value = {'stop_requested': True}
            else:
                value = json.loads((root / 'state.json').read_text())
            print(json.dumps(value, indent=2))
            return 0 if not value.get('fatal') else 1
        if args.command == 'suite':
            from . import suite
            if args.operation == 'doctor':
                result = suite.doctor(args.models, args.efforts)
                if args.output:
                    write_json(Path(args.output), result)
            else:
                if not args.output:
                    raise ValueError('suite operations require --output')
                root = Path(args.output).resolve()
                if args.operation == 'prepare':
                    doc = suite.prepare(root, args.models, args.efforts, args.domains, args.repeats, args.pairing, args.tasks)
                    result = {'path': str(root / 'plan.json'), 'armed': False, 'models': len(doc['config']['models']),
                              'tasks': len(doc['config']['task_ids']), 'planned_trials': len(doc['rows'])}
                elif args.operation == 'self-test':
                    result = suite.self_test(root, args.tasks, args.solver)
                elif args.operation == 'run':
                    if any(v is None for v in (args.plan, args.deadline, args.max_trials, args.max_requests, args.max_tokens)):
                        raise ValueError('suite run requires --plan, --deadline, --max-trials, --max-requests and --max-tokens')
                    def caps(items):
                        return {k: int(v) for k, v in (item.split('=', 1) for item in items)} or None
                    result = suite.run(args.plan, root, args.deadline, args.max_trials, args.max_requests, args.max_tokens,
                                       args.codex_quota_ceiling, select=args.select,
                                       max_requests_by_model=caps(args.model_requests),
                                       max_tokens_by_model=caps(args.model_tokens),
                                       progress=lambda r, n, total: print(json.dumps({'completed': n, 'full_planned': total,
                                           'task': r['task_id'], 'success': r['success'], 'status': r['status']}), flush=True))
                elif args.operation == 'stop':
                    (root / 'STOP').write_text('Explicit unified suite stop\n')
                    result = {'stop_requested': True, 'active_call_limit_seconds': 180}
                elif args.operation == 'report':
                    result = suite.report(root / 'batch' if (root / 'batch').exists() else root)
                else:
                    result = json.loads((root / 'completion.json').read_text()) if (root / 'completion.json').exists() else {
                        'ledger': json.loads((root / 'ledger.json').read_text()),
                        'permit_armed': json.loads((root / 'permit.json').read_text())['armed']}
            print(json.dumps(result, indent=2))
            return int(result.get('passed') is False or bool(result.get('fatal')))
        if args.command == "reasoning":
            from . import reasoning
            if args.operation == "doctor":
                result = reasoning.doctor()
                if args.output:
                    write_json(Path(args.output), result)
                print(json.dumps(result, indent=2))
                return int(not result["passed"])
            if not args.output:
                raise ValueError("reasoning prepare/start requires --output")
            if args.operation == "prepare":
                doc = reasoning.prepare(args.output, args.stage, args.repeats, args.same_model_controls, args.seed)
                print(json.dumps({"plan": str(Path(args.output).resolve() / "plan.json"), "armed": False,
                                  **doc["counts"], "serial_time_ceiling_hours": doc["serial_time_ceiling_hours"]}, indent=2))
                return 0
            if any(v is None for v in (args.plan, args.deadline, args.max_trials, args.max_requests, args.max_tokens)):
                raise ValueError("start requires --plan, --deadline, --max-trials, --max-requests and --max-tokens")
            reasoning.prepare_execution(args.plan, args.output, args.deadline, args.max_trials, args.max_requests, args.max_tokens)
            from . import calibration
            result = calibration.run(args.output, progress=lambda model, state: print(json.dumps({"route": model, **state}), flush=True))
            print(json.dumps(result, indent=2))
            return int(any(v.get("status") in {"failed", "blocked", "stopped"} for v in result.get("routes", {}).values()))
        if args.command == "calibrate":
            from . import calibration
            root = Path(args.output).resolve()
            if args.operation == "prepare":
                result = calibration.prepare(root, args.providers, args.repeats, args.tasks, args.prior,
                                             args.design, args.turns, args.sampling, args.seconds, args.deadline)
                result = {"execution": result["execution"], "plan": str(root / "plan.json"),
                          "routes": {k: ("blocked" if v.get("blocked") else "ready")
                                     for k, v in result["identities"].items()}}
            elif args.operation in {"smoke", "run"}:
                def update(mid, state):
                    print(json.dumps({"provider": mid, **state}), flush=True)
                result = calibration.run(root, args.operation == "smoke", update)
            elif args.operation == "status":
                result = json.loads((root / "status.json").read_text(encoding="utf-8"))
            elif args.operation == "stop":
                (root / "STOP").write_text("Explicit calibration stop\n", encoding="utf-8")
                result = {"status": "stop requested", "output": str(root)}
            else:
                result = calibration.summarize(root)
            print(json.dumps(result, indent=2))
            if args.operation in {"smoke", "run"}:
                return int(any(v.get("status") in {"failed", "blocked", "stopped"}
                               for v in result.get("routes", {}).values()))
            return 0
        if args.command == "ui":
            from .ui import launch
            launch(args.project, args.state)
            return 0
        if args.command == "app":
            from .control import command
            result = command(args)
            if result is not None:
                print(json.dumps(result, indent=2))
            failed = isinstance(result, dict) and result.get("phase") == "error"
            return 1 if failed and (getattr(args, "wait", False) or args.app_command == "wait") else 0
        if args.command == "sandbox":
            from .sandbox import prepare, readiness, self_test
            result = {"prepare": prepare, "check": readiness, "self-test": self_test}[args.operation]()
            if args.output:
                write_json(Path(args.output), result)
            print(json.dumps(result, indent=2))
            return 1 if result.get("passed") is False else 0
        if args.command == "conductor":
            from . import conductor
            result = getattr(conductor, args.operation)(args.plan)
            print(json.dumps(result, indent=2))
            return 0
        if args.command == "overnight":
            from . import overnight
            from .application import project_root
            if args.operation == "prepare":
                if not args.output:
                    raise ValueError("overnight prepare requires --output DIR")
                result = overnight.prepare(project_root(), args.output, require_conductor=args.require_conductor)
                result = {k: result[k] for k in ("execution_status", "not_before", "not_after", "planned_live_runs", "coverage", "plan_hash")}
            elif args.operation == "run":
                if not args.plan:
                    raise ValueError("overnight run requires --plan FILE")
                result = overnight.run(args.plan, args.confirm)
            elif args.operation == "stop":
                result = overnight.request_stop(project_root())
            else:
                if not args.output:
                    raise ValueError("overnight status requires --output RUN_DIR")
                result = json.loads((Path(args.output) / "overnight-status.json").read_text(encoding="utf-8"))
            print(json.dumps(result, indent=2))
            return 1 if result.get("status") == "error" else 0
        batch = Batch.read(args.config) if getattr(args, "config", None) else None
        if args.command == "doctor":
            result = doctor(batch)
        elif args.command == "tasks":
            result = {"suite": SUITE_VERSION, "suite_hash": suite_hash(), "tasks": [t.public_packet() for t in TASKS.values()]}
        elif args.command == "plan":
            result = {"name": batch.name, "mode": batch.mode, "rows": plan(batch), "runs": len(plan(batch))}
        elif args.command == "freeze":
            manifest = freeze(batch, Path(args.output).resolve())
            result = {"manifest_hash": manifest["manifest_hash"], "planned": len(manifest["rows"])}
        elif args.command in {"run", "demo"}:
            factory = None
            if args.command == "demo":
                if args.tasks and set(args.tasks) - TASKS.keys():
                    raise ValueError("unknown task ID")
                batch = demo_batch(args.repeats, args.backend, args.tasks)
                factory = ScriptedProvider

            def progress(r, count, total):
                print(f"[{count}/{total}] {r['task_id']} {r['condition']} {r['status']} success={r['success']}", flush=True)

            kwargs = {"provider_factory": factory} if factory else {}
            run_batch(batch, args.output, args.resume, progress=progress, **kwargs)
            result = report(args.output)
            print(json.dumps({"completed": result["completed"], "planned": result["planned"],
                              "evidence_kind": result["evidence_kind"], "report": str(Path(args.output) / "analysis" / "report.md")}, indent=2))
            return 0
        elif args.command == "report":
            result = report(args.batch)
        elif args.command == "export":
            from .dataset import export_outcomes
            result = export_outcomes(args.batch, args.output)
        elif args.command == "reconcile":
            from .billing import reconcile
            result = reconcile(args.batch, args.csv)
            report(args.batch)
        else:
            raise ValueError("unknown command")
        if getattr(args, "output", None) and args.command in {"doctor", "plan"}:
            write_json(Path(args.output), result)
            print(json.dumps({"saved": args.output, "runs": result.get("runs")}, indent=2))
        else:
            print(json.dumps(result, indent=2))
        return 0
    except (ValueError, OSError, RuntimeError) as exc:
        print(f"ai4swe: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
