"""Print one line per finished UI-4 workflow and per notable driver event; exits when the pipeline ends.

Read-only. Meant for a monitor: `watch.py` (from any folder). Lines already present at start are skipped
unless --all is given.
"""
import json
import sys
import time
from pathlib import Path

TIER = Path(__file__).resolve().parents[1]
LOGS = [TIER / 'pipeline-log.jsonl', TIER / 'screen/collection-log.jsonl', TIER / 'measurement/collection-log.jsonl']
EVENTS = {'window_start', 'window_end', 'driver_end', 'pipeline_stop', 'pipeline_end', 'bands', 'step',
          'waiting_for_reset', 'usage_limit_pause', 'soft_pause_claude', 'stop_file_written', 'resource_wait',
          'codex_quota_error'}


def short(event):
    kind = event['event']
    if kind == 'gauge':
        return f"gauge {event.get('label')} 5h={event.get('five_hour')} 7d={event.get('seven_day')} {event.get('decision')}"
    if kind == 'window_end':
        return (f"window_end {event.get('run')} completed={event.get('completed')} successes={event.get('successes')} "
                f"fatal={event.get('fatal')} skipped={event.get('skipped')}")
    if kind == 'window_start':
        return f"window_start {event.get('stage')} {event.get('run')} rows={event.get('rows')} deadline={event.get('deadline')}"
    if kind == 'step':
        return f"step {event.get('label')} exit={event.get('exit_code')} {event.get('stdout', '')[-300:]}"
    keep = {k: v for k, v in event.items() if k not in {'at', 'event', 'totals', 'rows', 'ledger'}}
    return f"{kind} {json.dumps(keep, default=str)[:400]}"


def main():
    offsets = {p: (p.stat().st_size if p.exists() and '--all' not in sys.argv else 0) for p in LOGS}
    seen = set() if '--all' in sys.argv else {str(p) for p in TIER.glob('*/runs/*/batch/attempts/*/result.json')}
    while True:
        for path in LOGS:
            if not path.exists():
                continue
            with open(path, encoding='utf-8') as handle:
                handle.seek(offsets[path])
                chunk = handle.read()
                offsets[path] = handle.tell()
            for line in chunk.splitlines():
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if event['event'] in EVENTS or (event['event'] == 'gauge' and event.get('decision') != 'ok'):
                    print(event['at'][11:19], short(event), flush=True)
                if event['event'] in {'pipeline_stop', 'pipeline_end'}:
                    return 0
        for path in sorted(TIER.glob('*/runs/*/batch/attempts/*/result.json')):
            if str(path) in seen:
                continue
            seen.add(str(path))
            try:
                r = json.loads(path.read_text(encoding='utf-8'))
            except ValueError:
                seen.discard(str(path))
                continue
            checks = r.get('checks') or {}
            print(r['finished_at'][11:19], f"{path.parts[-6]} {r['task_id']} {r['condition']} {r['status']} "
                  f"success={r['success']} checks={sum(bool(c.get('passed')) for c in checks.values())}/{len(checks)} "
                  f"calls={r['model_calls']} tools={r['tool_calls']} tokens={r['known_tokens']} "
                  f"s={round(r['elapsed_seconds'])} err={(r.get('error') or '')[:80]}", flush=True)
        time.sleep(30)


if __name__ == '__main__':
    sys.exit(main())
