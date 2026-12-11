"""One-off operator review for the frontier2 screen (Dec 6): clear the halt left by one transport failure.

Approved by the user on Dec 6 ("Clear and relaunch"). Every check below must hold, or nothing changes:
- no campaign driver or compact runner is running, and the account VM is stopped (its units ended with it);
- the halt names exactly one attempt, and its saved native envelope shows a transport error only: no step
  other than the user input and error messages, zero tokens, and no executed native action by the
  harness's own audit (compact_audit.executed_native);
- the halted account had no other uncertain call.
Then: back up the database, remove `security_halt`, and apply the documented first-uncertainty policy to
the Google account (deferred until one hour after the failure, never replayed). The halted workflow keeps
its recorded status; nothing is replayed or regraded.
"""
import json
import os
import sqlite3
import time
from datetime import UTC, datetime
from pathlib import Path

import psutil

from ai4swe import compact_audit

PROJECT = Path(__file__).resolve().parents[3]
PLAN = json.loads((PROJECT / 'experiments/coding-frontier2-tier-20261206/screen/plan.json').read_text())
DB = Path(PLAN['database'])
ATTEMPT = 'f4cc439a496d4dc78d163af7d6a4b075'
PROVIDER = 'google-subscription'

for p in psutil.process_iter(['name', 'cmdline']):
    if p.pid == os.getpid() or 'python' not in (p.info['name'] or '').lower():
        continue
    argv = p.info['cmdline'] or []
    assert not (('compact' in argv and 'run' in argv) or any(a.endswith(('run_coding.py', 'run_coding2.py'))
                                                             for a in argv)), argv
    assert not any('qemu' in (a or '').lower() for a in argv), argv
assert not any('qemu' in (p.info['name'] or '').lower() for p in psutil.process_iter(['name']))
vm = json.loads((Path(os.environ['LOCALAPPDATA']) / 'AI4SWE/vm/active.json').read_text())
assert vm['running'] is False, vm

src = sqlite3.connect(DB)
src.row_factory = sqlite3.Row
meta = {r['key']: r['value'] for r in src.execute('select key, value from meta')}
halt = json.loads(meta['security_halt'])
assert halt == {'attempt': ATTEMPT, 'reason': 'unverified native event'}, halt
attempt = dict(src.execute('select * from attempts where id=?', (ATTEMPT,)).fetchone())
assert attempt['provider'] == PROVIDER
result = json.loads(attempt['result'])
assert result['error_kind'] == 'unverified_native_event' and result['security_event'] is False
assert result['known_tokens'] == 0, result
natives = list(Path(attempt['folder']).glob('cli/*/native.json'))
assert len(natives) == 1, natives
native = json.loads(natives[0].read_text())
assert native['unit'] == 'ai4swe-call-' + ATTEMPT
assert not compact_audit.executed_native(PROVIDER, native['stdout'])
steps, final = set(), None
for line in native['stdout'].splitlines():
    event = json.loads(line)
    if event.get('event') == 'step_update':
        steps.add(event['step_update']['step_type'])
    elif event.get('event') == 'result':
        final = event['result']
assert steps <= {'user_input', 'error_message'}, steps
assert final['status'] == 'ERROR' and final['usage']['total_tokens'] == 0, final
assert 'server gave HTTP response to HTTPS client' in final['error']
unknown = src.execute('select coalesce(sum(unknown), 0) from attempts where provider=?', (PROVIDER,)).fetchone()[0]
assert unknown == 0, unknown
provider = dict(src.execute('select * from providers where id=?', (PROVIDER,)).fetchone())
assert provider['state'] == 'attention', provider

stamp = time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())
backup = DB.with_name(f'state.before-operator-review-{stamp}.sqlite3')
dst = sqlite3.connect(backup)
src.backup(dst)
dst.close()
failed_at = datetime.fromisoformat(result['finished_at'])
until = failed_at.timestamp() + 3600
note = (f' | operator review {stamp} by the claude4 session, approved by the user: transport failure only '
        '(VM proxy logged daily-cloudcode-pa.googleapis.com unreachable once after 60 allowed connections; '
        'zero tokens; no native step besides input and error messages; no executed action); VM stopped so '
        'units ended; first-uncertainty policy applied: deferred one hour after the failure, never replayed')
with src:
    src.execute("delete from meta where key='security_halt'")
    src.execute("update providers set state='deferred', until=?, reason=? where id=?",
                (until, (provider['reason'] or '') + note, PROVIDER))
    src.execute('insert into events(timestamp, kind, data) values (?,?,?)',
                (datetime.now(UTC).isoformat(), 'operator_review',
                 json.dumps({'action': 'security_halt cleared; attention->deferred', 'attempt': ATTEMPT,
                             'provider': PROVIDER, 'until': until, 'backup': backup.name,
                             'approved_by': 'user (Dec 6, "Clear and relaunch")'})))
print('after', [dict(r) for r in src.execute('select id, state, until from providers')])
print('halt present:', src.execute("select count(*) from meta where key='security_halt'").fetchone()[0])
print('backup', backup)
