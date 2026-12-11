"""Bounded driver for one compact campaign (second frontier coding tier) under the account usage gauge.

Runs `compact run` sessions (each at most --session-minutes) until the campaign is complete, needs
attention, the gauge says stop, the hour limit or the cutoff is reached. The gauge is read before each
session and every 40 minutes during it: a Claude pause writes PAUSE-claude-subscription in the campaign
folder (no new Claude call; running calls finish; other providers continue), a gauge stop writes STOP.
The compact runner starts and stops the account VM itself. No scheduled task or daemon is created.

Copied on Dec 6 from the first tier's run_coding.py with one change: outside the campaign's execution windows
(the initial window, then 03:00-11:00 New York time, from the frozen plan) the driver sleeps until the next
window instead of starting a session that exits at once, so no gauge probe or session runs while calls are
not allowed. The windows come from ai4swe.compact_campaign.next_window, the runner's own rule.

    .venv/Scripts/python.exe experiments/coding-frontier2-tier-20261206/tools/run_coding2.py CAMPAIGN --hours 20
"""
import argparse
import json
import subprocess
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from ai4swe.compact_campaign import next_window

PROJECT = Path(__file__).resolve().parents[3]
PYTHON = PROJECT / '.venv/Scripts/python.exe'
GAUGE = PROJECT / 'experiments/claude-usage-gauge/gauge.py'
CUTOFF = datetime(2026, 12, 9, 17, 0, tzinfo=UTC)
GAUGE_EVERY = 40 * 60
NO_WINDOW = 0x08000000
PAUSE = 'PAUSE-claude-subscription'
WINDOW_MARGIN = timedelta(minutes=6)  # the runner stops starting work 280 s before a window ends


def now():
    return datetime.now(UTC)


class Driver:
    def __init__(self, campaign):
        self.campaign = Path(campaign).resolve()
        self.log_path = self.campaign.parent / (self.campaign.name + '-driver-log.jsonl')
        self.claude_until = None
        self.claude_stopped = False

    def log(self, event, **data):
        line = {'at': now().isoformat(), 'event': event, **data}
        with open(self.log_path, 'a', encoding='utf-8') as handle:
            handle.write(json.dumps(line, default=str) + '\n')
        print(json.dumps(line, default=str), flush=True)

    def gauge(self, label):
        try:
            proc = subprocess.run([str(PYTHON), str(GAUGE), label], capture_output=True, text=True, timeout=180,
                                  cwd=PROJECT, creationflags=NO_WINDOW)
            row = json.loads(proc.stdout.strip().splitlines()[-1])
        except Exception as exc:
            row = {'decision': 'pause-claude-5h', 'error': f'gauge failed: {type(exc).__name__}'}
        self.log('gauge', **{k: row.get(k) for k in ('label', 'five_hour', 'seven_day', 'five_hour_resets_at',
                                                     'decision', 'error')})
        return row

    def apply(self, reading):
        """Returns False when all work must stop."""
        decision = reading['decision']
        if decision == 'stop-all':
            (self.campaign / 'STOP').write_text('Gauge: weekly usage at the stop threshold\n')
            self.log('stop_file_written', reason='gauge stop-all')
            return False
        if decision == 'no-new-claude-work':
            self.claude_stopped = True
        elif decision == 'pause-claude-5h':
            epoch = reading.get('five_hour_resets_at')
            self.claude_until = (datetime.fromtimestamp(epoch, UTC) + timedelta(minutes=5) if epoch
                                 else now() + timedelta(hours=1))
        paused = self.claude_stopped or (self.claude_until is not None and now() < self.claude_until)
        path = self.campaign / PAUSE
        if paused and not path.exists():
            path.write_text(f'gauge {decision} at {now().isoformat()}\n')
            self.log('claude_paused', decision=decision, until=self.claude_until, permanent=self.claude_stopped)
        elif not paused and path.exists():
            path.unlink()
            self.log('claude_resumed')
        return True

    def status(self):
        proc = subprocess.run([str(PYTHON), '-m', 'ai4swe', 'compact', 'status', '--output', str(self.campaign)],
                              capture_output=True, text=True, timeout=120, cwd=PROJECT, creationflags=NO_WINDOW)
        try:
            return json.loads(proc.stdout)
        except ValueError:
            return {'error': proc.stdout[-500:] + proc.stderr[-500:]}

    @staticmethod
    def brief(state):
        return {'done': state.get('done'), 'planned': state.get('planned'), 'passed': state.get('passed'),
                'pending': state.get('pending'), 'phase': (state.get('session') or {}).get('phase'),
                'session_error': (state.get('session') or {}).get('error'), 'error': state.get('error'),
                'providers': {p['id']: [p['state'], p['until'], p['reason']] for p in state.get('providers') or []}}

    def session(self, minutes, index):
        log = self.campaign.parent / f'{self.campaign.name}-session-{index:02d}.log'
        argv = [str(PYTHON), '-m', 'ai4swe', 'compact', 'run', '--output', str(self.campaign), '--minutes', str(minutes)]
        self.log('session_start', minutes=minutes, log=log.name)
        with open(log, 'w', encoding='utf-8') as handle:
            proc = subprocess.Popen(argv, cwd=PROJECT, stdout=handle, stderr=subprocess.STDOUT, creationflags=NO_WINDOW)
        last = time.monotonic()
        while proc.poll() is None:
            time.sleep(30)
            if time.monotonic() - last >= GAUGE_EVERY:
                last = time.monotonic()
                if not self.apply(self.gauge(f'{self.campaign.name}-during')):
                    self.log('stop_requested_during_session')
        self.log('session_end', exit_code=proc.returncode)

    def wait_for_window(self, end):
        """Sleep until calls are allowed (False if no usable window starts before the driver's end)."""
        plan = json.loads((self.campaign / 'plan.json').read_text(encoding='utf-8'))
        while True:
            window = next_window(plan, now())
            if window is None:
                return False
            start, finish = window
            if start <= now() and now() + WINDOW_MARGIN < finish:
                return True
            target = start if start > now() else finish + timedelta(seconds=30)
            if target + WINDOW_MARGIN >= end:
                return False
            self.log('waiting_for_window', until=target)
            time.sleep(max(30.0, (target - now()).total_seconds()))

    def run(self, hours, session_minutes):
        end = min(now() + timedelta(hours=hours), CUTOFF)
        self.log('driver_start', campaign=self.campaign.name, end=end)
        reason, index = 'hour limit', 0
        while now() + timedelta(minutes=6) < end:
            if not self.wait_for_window(end):
                reason = 'no execution window before the driver end'
                break
            if not self.apply(self.gauge(f'{self.campaign.name}-before')):
                reason = 'gauge stop-all'
                break
            state = self.status()
            self.log('status', **self.brief(state))
            if state.get('error'):
                reason = 'status error'
                break
            if not state.get('pending'):
                reason = 'complete'
                break
            index += 1
            self.session(min(session_minutes, int((end - now()).total_seconds() / 60) - 1), index)
            state = self.status()
            self.log('status', **self.brief(state))
            phase = (state.get('session') or {}).get('phase') or state.get('phase')
            if phase in {'needs-attention', 'stopped'} or (self.campaign / 'STOP').exists():
                reason = f'phase {phase}'
                break
            if not state.get('pending'):
                reason = 'complete'
                break
            if (self.campaign / PAUSE).exists() and self.claude_until and not self.claude_stopped:
                wait = (self.claude_until - now()).total_seconds()
                if 0 < wait < (end - now()).total_seconds():
                    self.log('waiting_for_claude_reset', seconds=wait)
                    time.sleep(wait)
        self.log('driver_end', reason=reason, status=self.brief(self.status()))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('campaign')
    parser.add_argument('--hours', type=float, default=6)
    parser.add_argument('--session-minutes', type=int, default=240)
    args = parser.parse_args()
    Driver(args.campaign).run(args.hours, args.session_minutes)


if __name__ == '__main__':
    main()
