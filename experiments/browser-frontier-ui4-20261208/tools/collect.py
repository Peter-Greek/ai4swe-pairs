"""Bounded collection driver for one registered UI-4 stage (adapted from the UI-2 driver of December 4).

Each window: account gauge -> per-provider remainders from all earlier ledgers of the stage -> Codex quota
through a short metadata-only account-VM session (measurement only, when Luna rows are runnable) -> pending
rows in the registered order -> one `suite run` with per-model caps and a deadline -> classification, so
excluded rows are re-queued. During a window the gauge is read every 40 minutes; a Claude pause is written to
the run's provider pause file (soft: no new Claude workflow) and a gauge stop writes the run's STOP file.
A 5-hour pause waits for its reset; the weekly no-new-Claude rule waits for the weekly reset if that comes at
least two hours before the cutoff. A Google or Codex usage-limit pause blocks that provider for an hour.

Stops on: unknown usage, an unexpected fatal run error, a gauge stop, nothing runnable, the window limit or the
cutoff. It starts no scheduled task or daemon and leaves the account VM stopped.

    collect.py screen --max-windows 6
    collect.py measurement --dry-run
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

import tier as T

PYTHON = T.PROJECT / '.venv/Scripts/python.exe'
GAUGE = T.PROJECT / 'experiments/claude-usage-gauge/gauge.py'
QUOTA_LOG = T.TIER / 'codex-quota.jsonl'
WINDOW = timedelta(hours=3, minutes=50)
WINDOW_TOKENS = 50_000_000  # suite run's per-run token bound
GAUGE_EVERY = 40 * 60
CODEX_NEAR = 70  # percent used in either Codex window; the hard per-call ceiling stays 80
NO_WINDOW = 0x08000000
MONTHS = {m: i for i, m in enumerate(('Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec').split(), 1)}
LEADER_WEIGHT = 0.4  # a leader's share of a workflow's tokens, for splitting a provider's cap between models


class Collector:
    def __init__(self, stage, dry_run=False):
        self.stage, self.dry_run = stage, dry_run

    def log(self, event, **data):
        line = {'at': T.now().isoformat(), 'stage': self.stage.name, 'event': event, **data}
        self.stage.root.mkdir(parents=True, exist_ok=True)
        with open(self.stage.log_path, 'a', encoding='utf-8') as handle:
            handle.write(json.dumps(line, default=str) + '\n')
        print(json.dumps(line, default=str), flush=True)

    def gauge(self, label):
        try:
            proc = subprocess.run([str(PYTHON), str(GAUGE), label], capture_output=True, text=True, timeout=180,
                                  cwd=T.PROJECT, creationflags=NO_WINDOW)
            row = json.loads(proc.stdout.strip().splitlines()[-1])
        except Exception as exc:  # A failed gauge counts as a Claude pause (user rule).
            row = {'decision': 'pause-claude-5h', 'error': f'gauge failed: {type(exc).__name__}'}
        self.log('gauge', **{k: row.get(k) for k in ('label', 'five_hour', 'seven_day', 'five_hour_resets_at',
                                                     'seven_day_resets_at', 'decision', 'error')})
        return row

    # ---------------------------------------------------------------- account VM and Codex quota
    @staticmethod
    def account_vm_running():
        from ai4swe import vm
        state = vm.active(vm.home())
        return bool(state and state.get('running'))

    def stop_account_vm(self, reason):
        from ai4swe import vm
        if not self.account_vm_running():
            return
        self.log('stopping_account_vm', reason=reason)
        try:
            vm.request(vm.home(), 'stop')
        except (ValueError, TimeoutError) as exc:
            self.log('account_vm_stop_error', error=str(exc))
        end = time.monotonic() + 150
        while time.monotonic() < end and self.account_vm_running():
            time.sleep(2)
        self.log('account_vm_stopped', running=self.account_vm_running())

    def codex_quota(self, label):
        """Metadata-only Codex quota read through a short account-VM session (no inference)."""
        from ai4swe import vm, vm_clients
        if self.account_vm_running():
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
            line = {'checked_at': T.now().isoformat(), 'label': label, 'plan': account.get('plan'),
                    'primary_used': (quota.get('primary') or {}).get('usedPercent'),
                    'secondary_used': (quota.get('secondary') or {}).get('usedPercent'),
                    'credits': quota.get('credits'), 'spend_control_reached': quota.get('spendControlReached')}
            with open(QUOTA_LOG, 'a', encoding='utf-8') as handle:
                handle.write(json.dumps(line) + '\n')
            return line
        finally:
            os.environ.pop(vm_clients.VM_ENV, None)
            self.stop_account_vm('quota check finished')

    # ---------------------------------------------------------------- caps and windows
    @staticmethod
    def caps_for(select, rows, totals):
        """Per-model caps: each provider's remainder, split between its models by expected use."""
        weight = {}
        for run_id in select:
            row = rows[run_id]
            weight[row['worker']] = weight.get(row['worker'], 0) + 1
            if row['leader']:
                weight[row['leader']] = weight.get(row['leader'], 0) + LEADER_WEIGHT
        requests, tokens = {}, {}
        for provider in sorted({T.PROVIDER[m] for m in weight}):
            mine = sorted(m for m in weight if T.PROVIDER[m] == provider)
            total = sum(weight[m] for m in mine)
            left_requests, left_tokens = totals[provider]['remaining_requests'], totals[provider]['remaining_tokens']
            for i, model in enumerate(mine):
                if i == len(mine) - 1:
                    requests[model] = left_requests - sum(requests.get(m, 0) for m in mine[:-1])
                    tokens[model] = left_tokens - sum(tokens.get(m, 0) for m in mine[:-1])
                else:
                    requests[model] = max(2, int(left_requests * weight[model] / total))
                    tokens[model] = max(T.RESERVATION + 50_000, int(left_tokens * weight[model] / total))
        # `suite run` accepts at most 50M tokens per window (UI-4's larger stage caps exceed that); scale the
        # window's per-model caps down proportionally. Stage caps are still enforced across windows by the totals.
        whole = sum(tokens.values())
        if whole > WINDOW_TOKENS:
            tokens = {m: max(T.RESERVATION + 50_000, int(v * WINDOW_TOKENS / whole)) - 1 for m, v in tokens.items()}
            excess = sum(tokens.values()) - WINDOW_TOKENS
            if excess > 0:
                biggest = max(tokens, key=tokens.get)
                tokens[biggest] -= excess
        return requests, tokens

    def soft_pause_claude(self, run, reason):
        path = run / 'provider-pauses.json'
        pauses = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
        if 'claude-subscription' not in pauses:
            pauses['claude-subscription'] = {'model_id': None, 'detail': reason, 'soft': True,
                                             'paused_at': T.now().isoformat(), 'reserved_tokens_charged': 0}
            tmp = path.with_suffix('.json.tmp')
            tmp.write_text(json.dumps(pauses, indent=2) + '\n', encoding='utf-8')
            tmp.replace(path)
            self.log('soft_pause_claude', run=run.name, reason=reason)

    def run_window(self, index, select, requests, tokens, deadline, claude_rows):
        out = self.stage.runs / f'w{index:02d}'
        argv = [str(PYTHON), '-m', 'ai4swe', 'suite', 'run', '--plan', str(self.stage.plan), '--output', str(out),
                '--deadline', deadline.isoformat(), '--max-trials', str(len(select)),
                '--max-requests', str(sum(requests.values())), '--max-tokens', str(sum(tokens.values())),
                '--select', *select, '--model-requests', *[f'{k}={v}' for k, v in requests.items()],
                '--model-tokens', *[f'{k}={v}' for k, v in tokens.items()]]
        self.log('window_start', run=out.name, rows=len(select), deadline=deadline, requests=requests, tokens=tokens)
        self.stage.runs.mkdir(parents=True, exist_ok=True)
        with open(self.stage.runs / f'w{index:02d}.log', 'w', encoding='utf-8') as handle:
            proc = subprocess.Popen(argv, cwd=T.PROJECT, stdout=handle, stderr=subprocess.STDOUT,
                                    creationflags=NO_WINDOW)
        last, stopped = time.monotonic(), False
        while proc.poll() is None:
            time.sleep(30)
            if claude_rows and time.monotonic() - last >= GAUGE_EVERY and out.exists():
                last = time.monotonic()
                reading = self.gauge(f'{self.stage.name}-w{index:02d}-during')
                if reading['decision'] == 'stop-all' and not stopped:
                    (out / 'STOP').write_text('Gauge: weekly usage at the stop threshold\n')
                    stopped = True
                    self.log('stop_file_written', run=out.name, reason='gauge stop-all')
                elif reading['decision'] != 'ok':
                    self.soft_pause_claude(out, f"gauge {reading['decision']}: five_hour={reading.get('five_hour')} "
                                                f"seven_day={reading.get('seven_day')}")
            if T.now() > deadline + timedelta(minutes=20) and not stopped:
                (out / 'STOP').write_text('Driver: run exceeded its deadline\n')
                stopped = True
                self.log('stop_file_written', run=out.name, reason='deadline exceeded')
        return out, proc.returncode

    def summarize_run(self, out):
        path = out / 'completion.json'
        completion = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
        kinds = {}
        for result_path in sorted(out.glob('batch/attempts/*/result.json')):
            result = T.read(result_path)
            kinds[result['run_id']] = {'status': result['status'], 'success': result['success'],
                                       'kind': T.classify(result), 'calls': result['model_calls'],
                                       'tokens': result['known_tokens']}
        return completion, kinds

    # ---------------------------------------------------------------- main loop
    def collect(self, max_windows):
        rows = self.stage.rows_by_id()
        blocked_until = {}  # provider -> datetime
        claude_weekly_until, resource_retries, launched = None, 0, 0
        self.log('driver_start', max_windows=max_windows, dry_run=self.dry_run, pid=os.getpid())
        reason = 'window limit'
        try:
            while launched < max_windows:
                if T.now() >= T.CUTOFF - timedelta(minutes=55):  # a UI-4 workflow may take 50 minutes
                    reason = 'cutoff'
                    break
                totals, unknown = self.stage.usage()
                if unknown:
                    reason = f'unknown usage in {unknown}'
                    break
                todo, exhausted = self.stage.pending()
                if not todo:
                    reason = 'complete' if not exhausted else f'attempt limit reached for {exhausted}'
                    break
                reading = {'decision': 'ok'} if self.dry_run else self.gauge(f'{self.stage.name}-w{launched + 1:02d}-before')
                if reading['decision'] == 'stop-all':
                    reason = 'gauge stop-all'
                    break
                claude_weekly_until = None
                if reading['decision'] == 'no-new-claude-work':
                    epoch = reading.get('seven_day_resets_at')
                    claude_weekly_until = (datetime.fromtimestamp(epoch, UTC) + timedelta(minutes=10) if epoch
                                           else T.CUTOFF)
                elif reading['decision'] == 'pause-claude-5h':
                    epoch = reading.get('five_hour_resets_at')
                    blocked_until['claude'] = (datetime.fromtimestamp(epoch, UTC) + timedelta(minutes=5) if epoch
                                               else T.now() + timedelta(hours=1))
                blocked = {p for p, v in totals.items() if v['at_cap']}
                for provider, until in self.stage.operator_blocks().items():
                    if T.now() < until and blocked_until.get(provider, until) <= until:
                        blocked_until[provider] = until  # operator block (e.g. a provider quota with a known reset)
                blocked |= {p for p, until in blocked_until.items() if T.now() < until}
                if claude_weekly_until:
                    blocked.add('claude')
                runnable = [r for r in todo if not T.providers_of(rows[r]) & blocked]
                if any('codex' in T.providers_of(rows[r]) for r in runnable) and not self.dry_run:
                    try:
                        quota = self.codex_quota(f'{self.stage.name} before w{launched + 1:02d}')
                        self.log('codex_quota', **quota)
                        used = [quota.get('primary_used'), quota.get('secondary_used')]
                        near = any(not isinstance(u, (int, float)) or u >= CODEX_NEAR for u in used)
                    except Exception as exc:
                        self.log('codex_quota_error', error=f'{type(exc).__name__}: {exc}')
                        near = True
                    if near:
                        blocked.add('codex')
                        blocked_until['codex'] = T.now() + timedelta(hours=1)
                        runnable = [r for r in runnable if 'codex' not in T.providers_of(rows[r])]
                self.log('window_plan', pending=len(todo), runnable=len(runnable), blocked=sorted(blocked),
                         blocked_until=blocked_until, claude_weekly_until=claude_weekly_until, totals=totals)
                if not runnable:
                    wakes = [u for p, u in blocked_until.items() if p in blocked and T.now() < u]
                    if claude_weekly_until:
                        wakes.append(claude_weekly_until)
                    wake = min(wakes) if wakes else None
                    if wake and wake < T.CUTOFF - timedelta(hours=2) and not self.dry_run:
                        self.log('waiting_for_reset', until=wake, blocked=sorted(blocked))
                        time.sleep(max(60, (wake - T.now()).total_seconds()))
                        continue
                    reason = f'nothing runnable; blocked={sorted(blocked)}'
                    break
                requests, tokens = self.caps_for(runnable, rows, totals)
                deadline = min(T.now() + WINDOW, T.CUTOFF)
                if self.dry_run:
                    self.log('dry_run', select=runnable, requests=requests, tokens=tokens, deadline=deadline)
                    reason = 'dry run'
                    break
                index = len(list(self.stage.runs.glob('w*.log'))) + 1 if self.stage.runs.exists() else 1
                claude_rows = any('claude' in T.providers_of(rows[r]) for r in runnable)
                out, code = self.run_window(index, runnable, requests, tokens, deadline, claude_rows)
                launched += 1
                completion, kinds = self.summarize_run(out)
                ledger = completion.get('ledger') or {}
                self.log('window_end', run=out.name, exit_code=code, fatal=completion.get('fatal'),
                         completed=completion.get('completed'), successes=completion.get('successes'),
                         pauses=completion.get('provider_pauses'), skipped=len(completion.get('skipped_paused') or []),
                         window_stop=completion.get('window_stop'), ledger=ledger, rows=kinds)
                self.stop_account_vm('after window')
                self.gauge(f'{self.stage.name}-w{index:02d}-after')
                hard = {k: v for k, v in (completion.get('provider_pauses') or {}).items() if not v.get('soft')}
                for name, info in hard.items():
                    provider = {'claude-subscription': 'claude', 'google-subscription': 'google',
                                'codex-subscription': 'codex'}.get(name)
                    if provider:
                        until = (reset_time(info.get('detail'), datetime.fromisoformat(info['paused_at']))
                                 if provider == 'claude' else T.now() + timedelta(hours=1))
                        blocked_until[provider] = until
                        self.log('usage_limit_pause', provider=provider, detail=info.get('detail'), blocked_until=until)
                if ledger.get('unknown_usage'):
                    reason = f'unknown usage in {out.name}'
                    break
                fatal = completion.get('fatal')
                if fatal:
                    if not ledger.get('requests') and ('host RAM' in fatal or 'free disk' in fatal) and resource_retries < 4:
                        resource_retries += 1
                        self.log('resource_wait', fatal=fatal, retry=resource_retries)
                        time.sleep(900)
                        continue
                    reason = f'fatal in {out.name}: {fatal}'
                    break
        finally:
            try:
                self.stop_account_vm('driver exit')
            except Exception as exc:
                self.log('final_vm_check_error', error=str(exc))
            todo, exhausted = self.stage.pending()
            totals, unknown = self.stage.usage()
            self.log('driver_end', reason=reason, pending=len(todo), exhausted=exhausted, totals=totals, unknown=unknown)
        return reason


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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('stage', choices=('screen', 'measurement'))
    parser.add_argument('--max-windows', type=int, default=6)
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    Collector(T.Stage(args.stage), args.dry_run).collect(args.max_windows)
    return 0


if __name__ == '__main__':
    sys.exit(main())
