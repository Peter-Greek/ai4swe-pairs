"""Read-only watcher for the frontier2 screen (claude4 session). Prints one line per notable change.

Polls the campaign database (read-only), the driver log and the process list every 60 s. Prints: progress
every 10 finished workflows, any safety halt, session phase changes, accounts on attention or deferral,
lost workflows, the driver or runner disappearing, and driver events such as gauge pauses or its end.
It never writes to the campaign. Usage: python watch_screen.py [CAMPAIGN]
"""
import json
import sqlite3
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import psutil

HERE = Path(__file__).resolve().parents[1]
CAMPAIGN = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / 'screen'
PLAN = json.loads((CAMPAIGN / 'plan.json').read_text(encoding='utf-8'))
LOG = CAMPAIGN.parent / (CAMPAIGN.name + '-driver-log.jsonl')
EVENTS = {'claude_paused', 'claude_resumed', 'stop_file_written', 'stop_requested_during_session', 'driver_end',
          'waiting_for_window', 'waiting_for_claude_reset', 'driver_start'}
QUIET_PHASES = {'running', 'waiting-for-accounts', None}


def say(text):
    print(f"{datetime.now(UTC).strftime('%H:%MZ')} {text}", flush=True)


def snapshot():
    db = sqlite3.connect('file:' + Path(PLAN['database']).as_posix() + '?mode=ro', uri=True, timeout=10)
    db.row_factory = sqlite3.Row
    try:
        meta = {r['key']: r['value'] for r in db.execute('select key, value from meta')}
        jobs = [dict(r) for r in db.execute("select id, result from jobs where state='done'")]
        providers = {r['id']: (r['state'], r['reason']) for r in db.execute('select id, state, reason from providers')}
        active = db.execute('select count(*) from attempts where finished is null').fetchone()[0]
    finally:
        db.close()
    results = [json.loads(j['result'] or '{}') for j in jobs]
    return {'halt': meta.get('security_halt'), 'phase': json.loads(meta.get('session') or '{}').get('phase'),
            'done': len(jobs), 'passed': sum(bool(r.get('success')) for r in results),
            'lost': sorted(j['id'] for j, r in zip(jobs, results, strict=True)
                           if r.get('status') in ('unknown', 'interrupted_native_call', 'unverified_native_event')),
            'providers': providers, 'active': active}


def alive():
    names = {'driver': False, 'runner': False}
    for p in psutil.process_iter(['cmdline']):
        argv = ' '.join(p.info['cmdline'] or [])
        names['driver'] |= 'run_coding2.py' in argv
        names['runner'] |= 'compact run' in argv and str(CAMPAIGN.name) in argv
    return names


def main():
    last, offset, total = None, LOG.stat().st_size if LOG.exists() else 0, len(PLAN['rows'])
    while True:
        try:
            now = snapshot()
        except sqlite3.Error as exc:
            say(f'database read failed: {exc}')
            time.sleep(60)
            continue
        procs = alive()
        if last is None:
            say(f"watching: {now['done']}/{total} done, {now['passed']} passed, phase {now['phase']}, "
                f"{now['active']} in flight, driver={procs['driver']} runner={procs['runner']}")
        else:
            if now['halt'] and not last['halt']:
                say(f"SAFETY HALT: {now['halt']}")
            if now['phase'] != last['phase'] and not (now['phase'] in QUIET_PHASES and last['phase'] in QUIET_PHASES):
                say(f"session phase {last['phase']} -> {now['phase']}")
            for pid, (state, reason) in now['providers'].items():
                if state != last['providers'].get(pid, (None,))[0] and state != 'ready':
                    say(f'account {pid}: {state} ({(reason or "")[:120]})')
            for job in set(now['lost']) - set(last['lost']):
                say(f'LOST workflow: {job}')
            if now['done'] // 10 != last['done'] // 10 or (now['done'] == total and last['done'] != total):
                say(f"progress {now['done']}/{total} done, {now['passed']} passed, {now['active']} in flight")
            if last.get('procs') != procs and not all(procs.values()):
                say(f"process check: driver={procs['driver']} runner={procs['runner']}")
        if LOG.exists() and LOG.stat().st_size > offset:
            with open(LOG, encoding='utf-8') as handle:
                handle.seek(offset)
                chunk = handle.read()
                offset = handle.tell()
            for line in chunk.splitlines():
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if event.get('event') in EVENTS:
                    say('driver: ' + json.dumps({k: v for k, v in event.items() if k != 'status'})[:300])
                elif event.get('event') == 'gauge' and event.get('decision') != 'ok':
                    say(f"gauge: {event.get('decision')} 5h={event.get('five_hour')} week={event.get('seven_day')} "
                        f"{event.get('error') or ''}")
        now['procs'] = procs
        last = now
        time.sleep(60)


if __name__ == '__main__':
    main()
