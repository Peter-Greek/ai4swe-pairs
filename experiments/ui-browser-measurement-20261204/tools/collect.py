"""Bounded collection driver for the pre-registered UI-2 browser measurement (Dec 4, 2026).

Each window: account gauge -> per-provider remainders from all earlier ledgers -> Codex quota through
a short metadata-only account-VM session -> pending rows in the pre-registered order -> one `suite run`
with per-model caps equal to the remainders and a deadline -> classification, so excluded rows are
re-queued. During a window the gauge is read every 40 minutes; a Claude pause is written to the run's
provider pause file (soft: no new Claude workflow) and a gauge stop writes the run's STOP file.

Stops on: unknown usage, an unexpected fatal run error, a gauge stop, nothing runnable, the window
limit or the cutoff. It starts no scheduled task or daemon and leaves the account VM stopped.

    .venv/Scripts/python.exe experiments/ui-browser-measurement-20261204/tools/collect.py --max-windows 4
    .venv/Scripts/python.exe experiments/ui-browser-measurement-20261204/tools/collect.py --dry-run
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import campaign as C

PYTHON = C.PROJECT / '.venv/Scripts/python.exe'
GAUGE = C.PROJECT / 'experiments/claude-usage-gauge/gauge.py'
LOG = C.CAMPAIGN / 'collection-log.jsonl'
QUOTA_LOG = C.CAMPAIGN / 'codex-quota.jsonl'
WINDOW = timedelta(hours=3, minutes=50)
GAUGE_EVERY = 40 * 60
CODEX_NEAR = 70  # percent used in either Codex window; the hard per-call ceiling stays 80
NO_WINDOW = 0x08000000
MONTHS = {m: i for i, m in enumerate(('Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec').split(), 1)}


def now():
    return datetime.now(UTC)


def log(event, **data):
    line = {'at': now().isoformat(), 'event': event, **data}
    with open(LOG, 'a', encoding='utf-8') as handle:
        handle.write(json.dumps(line, default=str) + '\n')
    print(json.dumps(line, default=str), flush=True)


def gauge(label):
    try:
        proc = subprocess.run([str(PYTHON), str(GAUGE), label], capture_output=True, text=True, timeout=180,
                              cwd=C.PROJECT, creationflags=NO_WINDOW)
        row = json.loads(proc.stdout.strip().splitlines()[-1])
    except Exception as exc:  # A failed gauge counts as a Claude pause (user rule).
        row = {'decision': 'pause-claude-5h', 'error': f'gauge failed: {type(exc).__name__}'}
    log('gauge', **{k: row.get(k) for k in ('label', 'five_hour', 'seven_day', 'five_hour_resets_at',
                                            'decision', 'error')})
    return row


def reset_time(detail, paused_at):
    """Parse 'resets 9:30am (UTC)' or 'resets Dec 5, 9am (UTC)'; fall back to five hours."""
    match = re.search(r'resets\s+(?:([A-Z][a-z]{2})\s+(\d{1,2}),?\s+(?:at\s+)?)?(\d{1,2})(?::(\d{2}))?\s*([ap]m)\s*\(UTC\)',
                      detail or '')
    if not match:
        return paused_at + timedelta(hours=5)
    hour, minute = int(match[3]) % 12 + (12 if match[5] == 'pm' else 0), int(match[4] or 0)
    if match[1] in MONTHS:
        moment = datetime(paused_at.year, MONTHS[match[1]], int(match[2]), hour, minute, tzinfo=UTC)
    else:
        moment = paused_at.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if moment <= paused_at:
            moment += timedelta(days=1)
    return moment + timedelta(minutes=5)


def account_vm_running():
    from ai4swe import vm
    state = vm.active(vm.home())
    return bool(state and state.get('running'))


def stop_account_vm(reason):
    from ai4swe import vm
    if not account_vm_running():
        return
    log('stopping_account_vm', reason=reason)
    try:
        vm.request(vm.home(), 'stop')
    except (ValueError, TimeoutError) as exc:
        log('account_vm_stop_error', error=str(exc))
    end = time.monotonic() + 150
    while time.monotonic() < end and account_vm_running():
        time.sleep(2)
    log('account_vm_stopped', running=account_vm_running())


def codex_quota(label):
    """Metadata-only Codex quota read through a short account-VM session (no inference)."""
    from ai4swe import vm, vm_clients
    if account_vm_running():
        raise RuntimeError('account VM already running before the quota check')
    state = vm.start(vm.home(), 'login', minutes=12, visible=False)
    try:
        os.environ[vm_clients.VM_ENV] = Path(state['run']).name
        until = time.monotonic() + 120
        while True:
            try:
                if vm.ssh(vm.home(), 'true', timeout=10)['exit_code'] == 0:
                    break
            except (TimeoutError, OSError):
                pass
            if time.monotonic() > until:
                raise RuntimeError('account VM SSH not ready for the quota check')
            time.sleep(1)
        vm_clients.deploy()
        account = vm_clients.remote({'op': 'metadata', 'provider': 'codex-subscription'})['account']
        quota = account.get('quota') or {}
        line = {'checked_at': now().isoformat(), 'label': label, 'plan': account.get('plan'),
                'primary_used': (quota.get('primary') or {}).get('usedPercent'),
                'secondary_used': (quota.get('secondary') or {}).get('usedPercent'),
                'credits': quota.get('credits'), 'spend_control_reached': quota.get('spendControlReached')}
        with open(QUOTA_LOG, 'a', encoding='utf-8') as handle:
            handle.write(json.dumps(line) + '\n')
        return line
    finally:
        os.environ.pop(vm_clients.VM_ENV, None)
        stop_account_vm('quota check finished')


def caps_for(select, rows, totals):
    models = sorted({m for r in select for m in (rows[r]['leader'], rows[r]['worker']) if m})
    requests, tokens = {}, {}
    for provider in sorted({C.PROVIDER[m] for m in models}):
        left_requests, left_tokens = totals[provider]['remaining_requests'], totals[provider]['remaining_tokens']
        mine = [m for m in models if C.PROVIDER[m] == provider]
        if mine == ['haiku-low', 'opus-low']:
            leaders = sum(rows[r]['leader'] == 'opus-low' for r in select)
            requests['opus-low'] = min(left_requests // 2, 6 * leaders + 4)
            tokens['opus-low'] = min(left_tokens // 3, 90_000 * leaders + C.RESERVATION + 60_000)
            requests['haiku-low'] = left_requests - requests['opus-low']
            tokens['haiku-low'] = left_tokens - tokens['opus-low']
        else:
            (model,) = mine
            requests[model], tokens[model] = left_requests, left_tokens
    return requests, tokens


def soft_pause_claude(run, reason):
    path = run / 'provider-pauses.json'
    pauses = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    if 'claude-subscription' not in pauses:
        pauses['claude-subscription'] = {'model_id': None, 'detail': reason, 'soft': True,
                                         'paused_at': now().isoformat(), 'reserved_tokens_charged': 0}
        tmp = path.with_suffix('.json.tmp')
        tmp.write_text(json.dumps(pauses, indent=2) + '\n', encoding='utf-8')
        tmp.replace(path)
        log('soft_pause_claude', run=run.name, reason=reason)


def run_window(index, select, requests, tokens, deadline, claude_rows):
    out = C.RUNS / f'w{index:02d}'
    argv = [str(PYTHON), '-m', 'ai4swe', 'suite', 'run', '--plan', str(C.PLAN), '--output', str(out),
            '--deadline', deadline.isoformat(), '--max-trials', str(len(select)),
            '--max-requests', str(sum(requests.values())), '--max-tokens', str(sum(tokens.values())),
            '--select', *select, '--model-requests', *[f'{k}={v}' for k, v in requests.items()],
            '--model-tokens', *[f'{k}={v}' for k, v in tokens.items()]]
    log('window_start', run=out.name, rows=len(select), deadline=deadline, requests=requests, tokens=tokens)
    C.RUNS.mkdir(exist_ok=True)
    with open(C.RUNS / f'w{index:02d}.log', 'w', encoding='utf-8') as handle:
        proc = subprocess.Popen(argv, cwd=C.PROJECT, stdout=handle, stderr=subprocess.STDOUT, creationflags=NO_WINDOW)
    last, stopped = time.monotonic(), False
    while proc.poll() is None:
        time.sleep(30)
        if claude_rows and time.monotonic() - last >= GAUGE_EVERY and out.exists():
            last = time.monotonic()
            reading = gauge(f'w{index:02d}-during')
            if reading['decision'] == 'stop-all' and not stopped:
                (out / 'STOP').write_text('Gauge: weekly usage at the stop threshold\n')
                stopped = True
                log('stop_file_written', run=out.name, reason='gauge stop-all')
            elif reading['decision'] != 'ok':
                soft_pause_claude(out, f"gauge {reading['decision']}: five_hour={reading.get('five_hour')} "
                                       f"seven_day={reading.get('seven_day')}")
        if now() > deadline + timedelta(minutes=20) and not stopped:
            (out / 'STOP').write_text('Driver: run exceeded its deadline\n')
            stopped = True
            log('stop_file_written', run=out.name, reason='deadline exceeded')
    return out, proc.returncode


def summarize_run(out):
    completion = json.loads((out / 'completion.json').read_text(encoding='utf-8')) if (out / 'completion.json').exists() else {}
    kinds = {}
    for path in sorted(out.glob('batch/attempts/*/result.json')):
        result = json.loads(path.read_text(encoding='utf-8'))
        kinds[result['run_id']] = {'status': result['status'], 'success': result['success'],
                                   'kind': C.classify(result), 'calls': result['model_calls'],
                                   'tokens': result['known_tokens']}
    return completion, kinds


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--max-windows', type=int, default=4)
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    rows = C.rows_by_id()
    claude_blocked_until, claude_stopped, resource_retries, launched = None, False, 0, 0
    excluded_conditions = set()
    log('driver_start', max_windows=args.max_windows, dry_run=args.dry_run, pid=os.getpid())
    reason = 'window limit'
    try:
        while launched < args.max_windows:
            if now() >= C.CUTOFF - timedelta(minutes=30):
                reason = 'cutoff'
                break
            totals, unknown = C.usage()
            if unknown:
                reason = f'unknown usage in {unknown}'
                break
            todo, exhausted = C.pending()
            if not todo:
                reason = 'complete' if not exhausted else f'attempt limit reached for {exhausted}'
                break
            reading = {'decision': 'ok'} if args.dry_run else gauge(f'w{launched + 1:02d}-before')
            if reading['decision'] == 'stop-all':
                reason = 'gauge stop-all'
                break
            if reading['decision'] == 'no-new-claude-work':
                claude_stopped = True
            elif reading['decision'] == 'pause-claude-5h':
                epoch = reading.get('five_hour_resets_at')
                claude_blocked_until = (datetime.fromtimestamp(epoch, UTC) + timedelta(minutes=5) if epoch
                                        else now() + timedelta(hours=1))
            blocked = {p for p, v in totals.items() if v['at_cap']}
            if claude_stopped or (claude_blocked_until and now() < claude_blocked_until):
                blocked.add('claude')
            runnable = [r for r in todo if not C.providers_of(rows[r]) & blocked
                        and not ('opus' in excluded_conditions and rows[r]['leader'] == 'opus-low')]
            if any('codex' in C.providers_of(rows[r]) for r in runnable) and not args.dry_run:
                try:
                    quota = codex_quota(f'before w{launched + 1:02d}')
                    log('codex_quota', **quota)
                    used = [quota.get('primary_used'), quota.get('secondary_used')]
                    near = any(not isinstance(u, (int, float)) or u >= CODEX_NEAR for u in used)
                except Exception as exc:
                    log('codex_quota_error', error=f'{type(exc).__name__}: {exc}')
                    near = True
                if near:
                    blocked.add('codex')
                    runnable = [r for r in runnable if 'codex' not in C.providers_of(rows[r])]
            log('window_plan', pending=len(todo), runnable=len(runnable), blocked=sorted(blocked),
                claude_blocked_until=claude_blocked_until, totals=totals)
            if not runnable:
                wake = claude_blocked_until if ('claude' in blocked and not claude_stopped) else None
                if wake and now() < wake < C.CUTOFF - timedelta(hours=1) and not args.dry_run:
                    log('waiting_for_claude_reset', until=wake)
                    time.sleep(max(60, (wake - now()).total_seconds()))
                    continue
                reason = f'nothing runnable; blocked={sorted(blocked)}'
                break
            requests, tokens = caps_for(runnable, rows, totals)
            deadline = min(now() + WINDOW, C.CUTOFF)
            if args.dry_run:
                log('dry_run', select=runnable, requests=requests, tokens=tokens, deadline=deadline)
                reason = 'dry run'
                break
            index = len(list(C.RUNS.glob('w*.log'))) + 1 if C.RUNS.exists() else 1
            claude_rows = any('claude' in C.providers_of(rows[r]) for r in runnable)
            out, code = run_window(index, runnable, requests, tokens, deadline, claude_rows)
            launched += 1
            completion, kinds = summarize_run(out)
            ledger = completion.get('ledger') or {}
            log('window_end', run=out.name, exit_code=code, fatal=completion.get('fatal'),
                completed=completion.get('completed'), successes=completion.get('successes'),
                pauses=completion.get('provider_pauses'), skipped=len(completion.get('skipped_paused') or []),
                window_stop=completion.get('window_stop'), ledger=ledger, rows=kinds)
            stop_account_vm('after window')
            if not args.dry_run:
                gauge(f'w{index:02d}-after')
            hard = {k: v for k, v in (completion.get('provider_pauses') or {}).items() if not v.get('soft')}
            if 'claude-subscription' in hard:
                info = hard['claude-subscription']
                claude_blocked_until = reset_time(info.get('detail'), datetime.fromisoformat(info['paused_at']))
                log('claude_usage_limit', detail=info.get('detail'), blocked_until=claude_blocked_until)
            if ledger.get('unknown_usage'):
                reason = f'unknown usage in {out.name}'
                break
            fatal = completion.get('fatal')
            opus_probe = out / 'opus-low-memory-probe.json'
            if (fatal and not (out / 'batch/manifest.json').exists() and 'opus' not in excluded_conditions
                    and any(rows[r]['leader'] == 'opus-low' for r in runnable) and not opus_probe.exists()
                    and (out / 'haiku-low-memory-probe.json').exists() and fatal.startswith('ProviderError')):
                # Opus failed admission before any workflow started: drop condition 5 (reported as missing).
                excluded_conditions.add('opus')
                log('opus_admission_failed', fatal=fatal, action='condition 5 excluded; other rows continue')
                continue
            if fatal:
                requests_made = ledger.get('requests', 0)
                if not requests_made and ('host RAM' in fatal or 'free disk' in fatal) and resource_retries < 4:
                    resource_retries += 1
                    log('resource_wait', fatal=fatal, retry=resource_retries)
                    time.sleep(900)
                    continue
                reason = f'fatal in {out.name}: {fatal}'
                break
    finally:
        try:
            stop_account_vm('driver exit')
        except Exception as exc:
            log('final_vm_check_error', error=str(exc))
        todo, exhausted = C.pending()
        totals, unknown = C.usage()
        log('driver_end', reason=reason, pending=len(todo), exhausted=exhausted, totals=totals, unknown=unknown)


if __name__ == '__main__':
    sys.exit(main())
