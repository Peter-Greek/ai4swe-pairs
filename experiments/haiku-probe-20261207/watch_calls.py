"""Read-only per-call watcher for a probe campaign: one line per finished call, any safety halt, and the end.

Usage: watch_calls.py CAMPAIGN
"""
import json
import sqlite3
import sys
import time
from pathlib import Path

plan = json.loads((Path(sys.argv[1]) / 'plan.json').read_text(encoding='utf-8'))
url = 'file:' + Path(plan['database']).as_posix() + '?mode=ro'
total = len(plan['rows'])
seen, halted = set(), False
while True:
    try:
        db = sqlite3.connect(url, uri=True, timeout=10)
        rows = db.execute('select id, job, stage, finished, result from attempts where finished is not null').fetchall()
        jobs = db.execute("select id, result from jobs where state='done'").fetchall()
        meta = dict(db.execute('select key, value from meta').fetchall())
        providers = db.execute('select id, state, reason from providers').fetchall()
        db.close()
    except sqlite3.Error as exc:
        print('database read failed:', exc, flush=True)
        time.sleep(30)
        continue
    if meta.get('security_halt') and not halted:
        halted = True
        print('SAFETY HALT', meta['security_halt'], flush=True)
    for attempt, job, stage, finished, result in rows:
        if attempt in seen:
            continue
        seen.add(attempt)
        value = json.loads(result or '{}')
        reply = value.get('reply') or {}
        print(f"{finished[11:19]}Z {job[5:-15]} {stage}: {value.get('status')}/{value.get('error_kind')} "
              f"out={reply.get('output_tokens')} known={value.get('known_tokens')} {round(value.get('seconds') or 0)}s; "
              f"done {len(jobs)}/{total}", flush=True)
    phase = json.loads(meta.get('session') or '{}').get('phase')
    if len(jobs) >= total or phase in ('needs-attention', 'stopped'):
        print('end:', phase, [(j[0][5:-15], json.loads(j[1] or '{}').get('status')) for j in jobs],
              [tuple(p) for p in providers], flush=True)
        break
    time.sleep(30)
