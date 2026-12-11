"""Run the registered UI-4 stages end to end, each step mechanical and pre-registered:

1. collect the screen (stage 1) until it is complete or cannot continue;
2. write bands.json by the band rule (tools/bands.py), only when screen collection has ended;
3. if a band is non-empty: prepare the measurement plan, register it (tools/register.py measurement) and
   collect it (stage 2). If both bands are empty, stop: stage 2 does not run.

Every step writes its own log; this file adds pipeline events to pipeline-log.jsonl. Stops at the cutoff, on
unknown usage, on a gauge stop or on any fatal error. Never uses a STOP file to relaunch anything.

    pipeline.py [--screen-windows 6] [--measurement-windows 10]
"""
import argparse
import json
import subprocess
import sys

import tier as T
from collect import NO_WINDOW, PYTHON, Collector

LOG = T.TIER / 'pipeline-log.jsonl'
TOOLS = T.TIER / 'tools'


def log(event, **data):
    line = {'at': T.now().isoformat(), 'event': event, **data}
    with open(LOG, 'a', encoding='utf-8') as handle:
        handle.write(json.dumps(line, default=str) + '\n')
    print(json.dumps(line, default=str), flush=True)


def step(argv, label):
    proc = subprocess.run(argv, cwd=T.PROJECT, capture_output=True, text=True, creationflags=NO_WINDOW, timeout=900)
    log('step', label=label, exit_code=proc.returncode, stdout=proc.stdout[-3000:], stderr=proc.stderr[-2000:])
    return proc.returncode == 0


def lost_to_cutoff(stage, todo):
    """True when there are pending rows and each needs a provider blocked by the operator until after the cutoff."""
    past = {p for p, until in stage.operator_blocks().items() if until >= T.CUTOFF}
    rows = stage.rows_by_id() if todo else {}
    return bool(todo) and all(T.providers_of(rows[r]) & past for r in todo)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--screen-windows', type=int, default=6)
    parser.add_argument('--measurement-windows', type=int, default=10)
    args = parser.parse_args()
    log('pipeline_start')
    screen = T.Stage('screen')
    reason = Collector(screen).collect(args.screen_windows)
    todo, _ = screen.pending()
    final = reason == 'complete' or reason.startswith('attempt limit') or reason == 'cutoff'
    lost = lost_to_cutoff(screen, todo)
    if not final and reason.startswith('nothing runnable') and lost:
        # Every pending row needs a provider the operator blocked until after the cutoff (Dec 8: Google quota):
        # those cells are lost to the cutoff, exactly as if collection had waited for it.
        log('screen_rows_lost_to_cutoff', rows=todo, blocks={p: str(u) for p, u in screen.operator_blocks().items()})
        final = True
    if todo and not final:
        log('pipeline_stop', reason=f'screen incomplete: {reason}', pending=len(todo))
        return 1
    if not T.BANDS.exists() and not step([str(PYTHON), str(TOOLS / 'bands.py'), '--final'], 'bands'):
        log('pipeline_stop', reason='bands step failed')
        return 1
    bands = T.read(T.BANDS)
    families = bands['medium'] + bands['hard']
    log('bands', medium=bands['medium'], hard=bands['hard'],
        families={f: (v['band'], v['s'], v['o']) for f, v in bands['families'].items()})
    if not families:
        log('pipeline_stop', reason='both bands empty: stage 2 does not run')
        return 0
    if T.now() >= T.CUTOFF:
        log('pipeline_stop', reason='cutoff before stage 2')
        return 0
    measurement = T.Stage('measurement')
    if not (measurement.plan / 'plan.json').exists():
        tasks = [f'b4-{f}-r{k}' for k in range(1, 5) for f in T.FAMILIES if f in families]
        if not step([str(PYTHON), '-m', 'ai4swe', 'suite', 'prepare', '--output', str(measurement.plan),
                     '--models', 'luna', 'hydrogen', 'haiku', 'opus', '--domains', 'browser',
                     '--pairing', 'cross-model', '--tasks', *tasks], 'prepare measurement'):
            log('pipeline_stop', reason='measurement prepare failed')
            return 1
    if not (measurement.root / 'preregistration.json').exists():
        if not step([str(PYTHON), str(TOOLS / 'register.py'), 'measurement'], 'register measurement'):
            log('pipeline_stop', reason='measurement registration failed')
            return 1
    reason = Collector(measurement).collect(args.measurement_windows)
    log('pipeline_end', measurement_reason=reason)
    return 0


if __name__ == '__main__':
    sys.exit(main())
