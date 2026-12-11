"""One-off operator review for the frontier screen campaign (Dec 6): attention -> deferred per documented policy."""
import json
import os
import sqlite3
import time
from pathlib import Path

import psutil

root = Path('%LOCALAPPDATA%/AI4SWE/campaigns/screen-3e29747e2902')
for p in psutil.process_iter(['name', 'cmdline']):
    if p.pid == os.getpid() or 'python' not in (p.info['name'] or '').lower():
        continue
    argv = p.info['cmdline'] or []
    assert not (('compact' in argv and 'run' in argv) or any(a.endswith('run_coding.py') for a in argv)), argv
src = sqlite3.connect(root / 'state.sqlite3')
meta = dict(src.execute('select key, value from meta').fetchall())
assert 'security_halt' not in meta, meta.get('security_halt')
unknown = dict(src.execute('select provider, sum(unknown) from attempts group by provider').fetchall())
providers = src.execute('select id, state, until, reason from providers').fetchall()
print('unknown per provider', unknown)
print('before', [(p[0], p[1], p[2]) for p in providers])
assert all(unknown.get(p[0], 0) <= 1 for p in providers)
stamp = time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())
backup = root / f'state.before-attention-review-{stamp}.sqlite3'
dst = sqlite3.connect(backup)
src.backup(dst)
dst.close()
note = (f' | operator review {stamp} by claude4 session: unit cleanup verified (guest VM terminated; one uncertain '
        'call on this account); first-uncertainty policy applied: deferred to the original 1-hour retry, never replayed')
changed = [p[0] for p in providers if p[1] == 'attention']
with src:
    for pid, state, _until, reason in providers:
        if state == 'attention':
            src.execute("update providers set state='deferred', reason=? where id=?", (reason + note, pid))
    src.execute('insert into events(timestamp, kind, data) values (?,?,?)',
                (time.strftime('%Y-%m-%dT%H:%M:%S+00:00', time.gmtime()), 'operator_review',
                 json.dumps({'action': 'attention->deferred', 'providers': changed, 'backup': backup.name,
                             'reason': 'unit cleanup verified by VM termination; one uncertain call per account'})))
print('after', src.execute('select id, state, until from providers').fetchall())
print('backup', backup)
