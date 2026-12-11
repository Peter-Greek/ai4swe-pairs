"""Relaunch the UI-4 pipeline once, after the running one exits, so that the updated tools take over (Dec 8).

The pipeline launched at 13:36 UTC loaded its code before the Google quota refusal (15:48 UTC). It keeps Google
blocked for only an hour after each window, so the first window that selects the remaining Hydrogen rows ends at
the Hydrogen memory canary (a refused call, before any row starts) and the pipeline stops. This script waits for
that pipeline's processes to exit, then relaunches the pipeline (hidden, through launch_pipeline.ps1). The new
code blocks Google until its stated reset (screen/provider-blocks.json), counts the Hydrogen rows as lost to the
cutoff and writes bands.json by the registered rule.

It relaunches only if the old pipeline stopped for that expected reason (a fatal ProviderError in a window or
'nothing runnable'), no `suite run` is alive, both VM slots are stopped and the cutoff is more than 55 minutes
away. Anything else (unknown usage, a gauge stop, complete) is logged and left for review. Never kills anything
and never writes a STOP file.

    handoff.py --pids 70728 38820 59848
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import timedelta
from pathlib import Path

import psutil

import tier as T

LOG = T.TIER / 'handoff-log.jsonl'
PIPELINE_LOG = T.TIER / 'pipeline-log.jsonl'
NO_WINDOW = 0x08000000


def log(event, **data):
    line = {'at': T.now().isoformat(), 'event': event, **data}
    for path in (LOG, PIPELINE_LOG):
        with open(path, 'a', encoding='utf-8') as handle:
            handle.write(json.dumps({**line, 'event': 'handoff', 'step': event} if path == PIPELINE_LOG else line,
                                    default=str) + '\n')
    print(json.dumps(line, default=str), flush=True)


def last_pipeline_event():
    events = [json.loads(line) for line in PIPELINE_LOG.read_text(encoding='utf-8').splitlines() if line.strip()]
    events = [e for e in events if e['event'] != 'handoff']
    return events[-1] if events else {}


def relaunch_reason_ok(event):
    reason = event.get('reason') or ''
    if event.get('event') != 'pipeline_stop':
        return False
    return bool(re.match(r'screen incomplete: (fatal in w\d+: ProviderError|nothing runnable)', reason))


def suite_runs_alive():
    alive = []
    for proc in psutil.process_iter(['pid', 'name', 'cmdline']):
        try:
            cmd = ' '.join(proc.info['cmdline'] or [])
        except (psutil.Error, TypeError):
            continue
        if 'ai4swe' in cmd and ' suite run' in cmd:
            alive.append(proc.info['pid'])
    return alive


def vm_running():
    home = Path(os.environ['LOCALAPPDATA']) / 'AI4SWE/vm'
    states = {}
    for name in ('active.json', 'ui-active.json'):
        path = home / name
        states[name] = bool(path.exists() and json.loads(path.read_text(encoding='utf-8')).get('running'))
    return states


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--pids', type=int, nargs='+', required=True)
    args = parser.parse_args()
    procs = []
    for pid in args.pids:
        try:
            procs.append(psutil.Process(pid))
        except psutil.NoSuchProcess:
            pass
    log('waiting', pids=[p.pid for p in procs])
    while any(p.is_running() and p.status() != psutil.STATUS_ZOMBIE for p in procs):
        if T.now() >= T.CUTOFF:
            log('gave_up', reason='cutoff reached while the old pipeline was still running')
            return 1
        time.sleep(30)
    time.sleep(20)  # let the old pipeline's last log lines land
    event = last_pipeline_event()
    log('old_pipeline_exited', last_event=event)
    if not relaunch_reason_ok(event):
        log('not_relaunched', reason='old pipeline ended for another reason; left for review')
        return 0
    if T.now() >= T.CUTOFF - timedelta(minutes=55):
        log('not_relaunched', reason='within 55 minutes of the cutoff')
        return 0
    for _ in range(10):
        alive, vms = suite_runs_alive(), vm_running()
        if not alive and not any(vms.values()):
            break
        log('waiting_for_idle', suite_runs=alive, vms=vms)
        time.sleep(30)
    else:
        log('not_relaunched', reason='a suite run or VM stayed active')
        return 1
    launcher = T.TIER / 'tools/launch_pipeline.ps1'
    proc = subprocess.run(['pwsh', '-NoProfile', '-NonInteractive', '-File', str(launcher)], capture_output=True,
                          text=True, creationflags=NO_WINDOW, timeout=120)
    log('relaunched', exit_code=proc.returncode, stdout=proc.stdout[-500:], stderr=proc.stderr[-500:])
    return proc.returncode


if __name__ == '__main__':
    sys.exit(main())
