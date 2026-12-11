"""Shared, read-only helpers for the UI-4 browser frontier tier: stages, run order, validity and budgets.

Never contacts a VM or a model. Rules are those in docs/browser-frontier-ui4-preregistration.md.
"""
import json
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

TIER = Path(__file__).resolve().parents[1]
PROJECT = TIER.parents[1]
DOCUMENT = PROJECT / 'docs/browser-frontier-ui4-preregistration.md'
BANDS = TIER / 'bands.json'
CUTOFF = datetime(2026, 12, 9, 17, 0, tzinfo=UTC)  # December 9, 12:00 Eastern (EST, UTC-5)
FAMILIES = ('expenses', 'allocation', 'access', 'rota', 'claims')
PROVIDER = {'luna-low': 'codex', 'haiku-low': 'claude', 'opus-low': 'claude', 'hydrogen-low': 'google'}
BUDGETS = {'screen': {'claude': (2400, 36_000_000), 'google': (1500, 30_000_000)},
           'measurement': {'claude': (8000, 90_000_000), 'google': (5000, 60_000_000), 'codex': (1500, 16_000_000)}}
SCREEN_CONDITIONS = ['solo-hydrogen-low', 'solo-haiku-low', 'solo-opus-low']
FAST_SOLOS = ['solo-hydrogen-low', 'solo-haiku-low']
BLOCK_A = ['solo-hydrogen-low', 'solo-haiku-low', 'opus-low-leads-hydrogen-low', 'opus-low-leads-haiku-low']
BLOCK_B = ['luna-low-leads-hydrogen-low', 'luna-low-leads-haiku-low', 'haiku-low-leads-hydrogen-low',
           'hydrogen-low-leads-haiku-low', 'solo-opus-low']
WORKERS = ('hydrogen-low', 'haiku-low')
RESERVATION = (262144 + 32768 + 32768) * 3  # largest single-call reservation under UI4_LIMITS
MAX_ATTEMPTS = 3
HARNESS_REFUSALS = ('SafetyError', 'ProviderPaused', 'Inference window ended', 'Host resource reserve')


def classify(result):
    """'infrastructure' (excluded, re-run) or 'valid' (counts), per the pre-registration."""
    status, error = result['status'], result.get('error') or ''
    if status in {'infrastructure_interrupted', 'cancelled', 'cleanup_error'}:
        return 'infrastructure'
    if status in {'error', 'worker_crash'} and not result.get('model_calls'):
        return 'infrastructure'
    if status == 'error' and any(error.startswith(p) or p in error[:200] for p in HARNESS_REFUSALS):
        return 'infrastructure'
    return 'valid'


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


class Stage:
    def __init__(self, name):
        if name not in BUDGETS:
            raise ValueError('stage is screen or measurement')
        self.name, self.root = name, TIER / name
        self.plan, self.runs = self.root / 'plan', self.root / 'runs'
        self.log_path = self.root / 'collection-log.jsonl'
        self.budget = BUDGETS[name]

    def prereg(self):
        return read(self.root / 'preregistration.json')

    def rows_by_id(self):
        return {r['run_id']: r for r in read(self.plan / 'plan.json')['rows']}

    def reviewed(self):
        """Operator review decisions in <stage>/reviewed.json (README run log explains each one).

        'infrastructure_attempts': [{'run', 'run_id', 'reason'}] - attempts whose failure the operator caused or
        that the infrastructure caused in a way classify() cannot see; they count as infrastructure (excluded and
        re-run, still counted toward MAX_ATTEMPTS). 'acknowledged_unknown_usage': [{'run', 'reason'}] - run
        ledgers whose unknown usage was reviewed; their conservative charge stays in the totals.
        """
        path = self.root / 'reviewed.json'
        data = read(path) if path.exists() else {}
        infra = {(e['run'], e['run_id']): e['reason'] for e in data.get('infrastructure_attempts', [])}
        acknowledged = {e['run']: e['reason'] for e in data.get('acknowledged_unknown_usage', [])}
        return infra, acknowledged

    def operator_blocks(self):
        """Providers the operator blocked until a time, from <stage>/provider-blocks.json:
        {provider: {'until': ISO time, 'reason': ...}}. Used for refusals the harness cannot recognize (Dec 8: Google
        quota with a stated reset). The driver starts no workflow of a blocked provider before 'until'."""
        path = self.root / 'provider-blocks.json'
        data = read(path) if path.exists() else {}
        return {p: datetime.fromisoformat(v['until']) for p, v in data.items()}

    def attempts(self):
        """run_id -> attempts in time order, each {'run', 'path', 'result', 'kind', 'review'}."""
        found = defaultdict(list)
        infra, _ = self.reviewed()
        for path in sorted(self.runs.glob('*/batch/attempts/*/result.json')):
            result = read(path)
            run = path.parents[3].name
            review = infra.get((run, result['run_id']))
            found[result['run_id']].append({'run': run, 'path': path, 'result': result, 'review': review,
                                            'kind': 'infrastructure' if review else classify(result)})
        for items in found.values():
            items.sort(key=lambda a: a['result'].get('finished_at') or '')
        return found

    def valid_results(self):
        """run_id -> the first valid attempt's result (the analysed one)."""
        out = {}
        for run_id, items in self.attempts().items():
            valid = [a for a in items if a['kind'] == 'valid']
            if valid:
                out[run_id] = {**valid[0]['result'], '_run': valid[0]['run'], '_path': str(valid[0]['path'])}
        return out

    def ledgers(self):
        return {p.parent.name: read(p) for p in sorted(self.runs.glob('*/ledger.json'))}

    def usage(self):
        """Per-provider totals over every run ledger of this stage (conservative charge)."""
        totals = {p: {'requests': 0, 'known_tokens': 0, 'conservative_charge': 0, 'unknown_calls': 0,
                      'usage_limit_calls': 0} for p in self.budget}
        unknown = []
        _, acknowledged = self.reviewed()
        for name, ledger in self.ledgers().items():
            if ledger.get('unknown_usage') and name not in acknowledged:
                unknown.append(name)
            for model, values in ledger.get('current_usage_by_model', {}).items():
                for key in totals[PROVIDER[model]]:
                    totals[PROVIDER[model]][key] += values.get(key, 0)
        for provider, (requests, tokens) in self.budget.items():
            totals[provider]['remaining_requests'] = requests - totals[provider]['requests']
            totals[provider]['remaining_tokens'] = tokens - totals[provider]['conservative_charge']
            totals[provider]['at_cap'] = (totals[provider]['remaining_requests'] < 2
                                          or totals[provider]['remaining_tokens'] < RESERVATION + 50_000)
        return totals, unknown

    def pending(self):
        """Registered order minus rows with a valid result; rows at the attempt limit are 'exhausted'."""
        done, tried = self.valid_results(), self.attempts()
        order = self.prereg()['run_order']
        todo = [r for r in order if r not in done and len(tried.get(r, [])) < MAX_ATTEMPTS]
        exhausted = [r for r in order if r not in done and len(tried.get(r, [])) >= MAX_ATTEMPTS]
        return todo, exhausted


def providers_of(row):
    return {PROVIDER[m] for m in (row['leader'], row['worker']) if m}


def now():
    return datetime.now(UTC)
