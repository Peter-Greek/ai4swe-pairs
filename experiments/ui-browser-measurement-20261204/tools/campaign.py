"""Shared, read-only helpers for the UI-2 browser measurement: run order, attempts, validity and budgets.

Never contacts a VM or model. Rules are those in docs/ui2-browser-preregistration.md.
"""
import json
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

CAMPAIGN = Path(__file__).resolve().parents[1]
PROJECT = CAMPAIGN.parents[1]
PLAN = CAMPAIGN / 'plan'
RUNS = CAMPAIGN / 'runs'
CUTOFF = datetime(2026, 12, 9, 17, 0, tzinfo=UTC)  # Dec 9, 12:00 Eastern (EST, UTC-5)
BUDGET = {'codex': (200, 3_000_000), 'claude': (1000, 10_000_000), 'google': (700, 10_000_000)}
PROVIDER = {'luna-low': 'codex', 'haiku-low': 'claude', 'opus-low': 'claude', 'hydrogen-low': 'google'}
CONDITIONS = ['solo-hydrogen-low', 'solo-haiku-low', 'luna-low-leads-hydrogen-low', 'luna-low-leads-haiku-low',
              'opus-low-leads-haiku-low']
RESERVATION = (65536 + 8192 + 32768) * 3  # largest single-call reservation under UI2_LIMITS
MAX_ATTEMPTS = 3
HARNESS_REFUSALS = ('SafetyError', 'ProviderPaused', 'Inference window ended', 'Host resource reserve')


def prereg():
    return json.loads((CAMPAIGN / 'preregistration.json').read_text(encoding='utf-8'))


def rows_by_id():
    plan = json.loads((PLAN / 'plan.json').read_text(encoding='utf-8'))
    return {r['run_id']: r for r in plan['rows']}


def providers_of(row):
    return {PROVIDER[m] for m in (row['leader'], row['worker']) if m}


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


def attempts():
    """run_id -> attempts in time order, each {'run', 'path', 'result', 'kind'}."""
    found = defaultdict(list)
    for path in sorted(RUNS.glob('*/batch/attempts/*/result.json')):
        result = json.loads(path.read_text(encoding='utf-8'))
        found[result['run_id']].append({'run': path.parents[3].name, 'path': path, 'result': result,
                                        'kind': classify(result)})
    for items in found.values():
        items.sort(key=lambda a: a['result'].get('finished_at') or '')
    return found


def valid_results():
    """run_id -> the first valid attempt's result (the analysed one)."""
    out = {}
    for run_id, items in attempts().items():
        valid = [a for a in items if a['kind'] == 'valid']
        if valid:
            out[run_id] = {**valid[0]['result'], '_run': valid[0]['run'], '_path': str(valid[0]['path'])}
    return out


def ledgers():
    return {p.parent.name: json.loads(p.read_text(encoding='utf-8')) for p in sorted(RUNS.glob('*/ledger.json'))}


def usage():
    """Per-provider totals over every measurement run ledger (conservative charge)."""
    totals = {p: {'requests': 0, 'known_tokens': 0, 'conservative_charge': 0, 'unknown_calls': 0,
                  'usage_limit_calls': 0} for p in BUDGET}
    unknown = []
    for name, ledger in ledgers().items():
        if ledger.get('unknown_usage'):
            unknown.append(name)
        for model, values in ledger.get('current_usage_by_model', {}).items():
            for key in totals[PROVIDER[model]]:
                totals[PROVIDER[model]][key] += values.get(key, 0)
    for provider, (requests, tokens) in BUDGET.items():
        totals[provider]['remaining_requests'] = requests - totals[provider]['requests']
        totals[provider]['remaining_tokens'] = tokens - totals[provider]['conservative_charge']
        totals[provider]['at_cap'] = (totals[provider]['remaining_requests'] < 2
                                      or totals[provider]['remaining_tokens'] < RESERVATION + 50_000)
    return totals, unknown


def pending():
    """Pre-registered order minus rows with a valid result; rows at the attempt limit are 'exhausted'."""
    done, tried = valid_results(), attempts()
    order = prereg()['run_order']
    todo = [r for r in order if r not in done and len(tried.get(r, [])) < MAX_ATTEMPTS]
    exhausted = [r for r in order if r not in done and len(tried.get(r, [])) >= MAX_ATTEMPTS]
    return todo, exhausted
