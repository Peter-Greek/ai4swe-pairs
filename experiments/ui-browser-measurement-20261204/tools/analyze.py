"""Pre-registered analysis of the UI-2 browser measurement (docs/ui2-browser-preregistration.md).

Read-only: result files, ledgers and the coding campaigns' queue databases. No model or VM.
Writes analysis.json, analysis.md and trials.csv in the campaign folder.

    .venv/Scripts/python.exe experiments/ui-browser-measurement-20261204/tools/analyze.py
"""
import csv
import importlib.util
import json
import random
import statistics
from collections import Counter, defaultdict
from pathlib import Path

import campaign as C

REPS, SEED, MARGIN = 4000, 680, 0.10
SOLO_OF = {'luna-low-leads-hydrogen-low': 'solo-hydrogen-low', 'luna-low-leads-haiku-low': 'solo-haiku-low',
           'opus-low-leads-haiku-low': 'solo-haiku-low'}
CODING = ['experiments/compact-mid-measurement-20261128', 'experiments/compact-implement-measurement-20261128-v2',
          'experiments/compact-measurement-20261124-v2']


def failure(result):
    """Failure taxonomy (pre-registered categories)."""
    if result['success']:
        return 'pass'
    if C.classify(result) == 'infrastructure':
        return 'infrastructure'
    status, error = result['status'], result.get('error') or ''
    if status in {'turn_limit', 'tool_limit', 'token_limit', 'token_overrun', 'time_limit', 'time_overrun',
                  'watchdog_timeout', 'input_reservation_limit'}:
        return 'limit: ' + status
    if status == 'error':
        return 'transport error' if error.startswith('ProviderError') else 'error'
    if status != 'completed':
        return status
    failed = [k for k, v in result['checks'].items() if not v['passed']]
    if any(k.endswith('-recorded') or k.startswith('exactly-one') for k in failed):
        return 'not saved or duplicate'
    return 'wrong answer'


def protocol_errors(path):
    lines = Path(path).parent.joinpath('trajectory.jsonl').read_text(encoding='utf-8').splitlines()
    return sum(json.loads(x).get('event') == 'protocol_error' for x in lines if x.strip())


def rows():
    out = []
    for run_id, r in C.valid_results().items():
        counters = r.get('counters') or {}
        out.append({'run_id': run_id, 'task': r['task_id'], 'family': r['task_id'].split('-')[1],
                    'condition': r['condition'], 'leader': r['leader'] or '', 'worker': r['worker'],
                    'success': bool(r['success']), 'quality': r['quality'], 'status': r['status'],
                    'failure': failure(r), 'calls': r['model_calls'], 'tool_calls': r['tool_calls'],
                    'turns': r['turns'], 'protocol_errors': protocol_errors(r['_path']),
                    'tokens': r['known_tokens'], 'token_usage_complete': r['token_usage_complete'],
                    'leader_tokens': counters.get('leader_tokens', 0),
                    'agent_seconds': round(r.get('agent_seconds') or 0, 1),
                    'elapsed_seconds': round(r['elapsed_seconds'], 1), 'run': r['_run']})
    return sorted(out, key=lambda x: (x['task'], x['condition']))


def bootstrap(per_instance):
    """Percentile bootstrap of the mean of per-instance values over instances."""
    keys = sorted(per_instance)
    if not keys:
        return None
    values = [per_instance[k] for k in keys]
    rng = random.Random(SEED)
    means = sorted(statistics.fmean(rng.choice(values) for _ in values) for _ in range(REPS))

    def q(p):
        return means[min(REPS - 1, int(p * REPS))]
    return {'mean': statistics.fmean(values), 'instances': len(keys), 'ci95': [q(0.025), q(0.975)],
            'ci90': [q(0.05), q(0.95)], 'upper95_one_sided': q(0.95),
            'better': sum(v > 0 for v in values), 'worse': sum(v < 0 for v in values),
            'rejects_pair_better_by_10pp': q(0.95) < MARGIN,
            'equivalent_within_10pp': -MARGIN < q(0.05) and q(0.95) < MARGIN}


def contrast(data, metric, pairs, reference=None):
    """Per instance: mean over the listed pair conditions of (pair - reference) on `metric`."""
    index = {(r['task'], r['condition']): r for r in data}
    per = defaultdict(list)
    for (task, condition), r in index.items():
        if condition in pairs:
            other = index.get((task, reference or SOLO_OF[condition]))
            if other is not None:
                per[task].append(float(r[metric]) - float(other[metric]))
    return bootstrap({k: statistics.fmean(v) for k, v in per.items()})


def by_condition(data):
    out = {}
    for condition in C.CONDITIONS:
        items = [r for r in data if r['condition'] == condition]
        if not items:
            out[condition] = {'n': 0}
            continue
        out[condition] = {
            'n': len(items), 'passes': sum(r['success'] for r in items),
            'success': statistics.fmean(r['success'] for r in items),
            'partial': statistics.fmean(r['quality'] for r in items),
            'median_calls': statistics.median(r['calls'] for r in items),
            'median_tokens': statistics.median(r['tokens'] for r in items),
            'mean_tokens': statistics.fmean(r['tokens'] for r in items),
            'median_agent_seconds': statistics.median(r['agent_seconds'] for r in items),
            'leader_token_share': (sum(r['leader_tokens'] for r in items) / max(1, sum(r['tokens'] for r in items))),
            'successes_per_1m_tokens': 1e6 * sum(r['success'] for r in items) / max(1, sum(r['tokens'] for r in items)),
            'protocol_errors': sum(r['protocol_errors'] for r in items),
            'failures': dict(Counter(r['failure'] for r in items if not r['success'])),
            'ceiling_limited_solo': condition.startswith('solo-') and sum(r['success'] for r in items) >= 15}
    return out


def pooled(data, include_opus=True):
    """Coding pooled estimator (scripts/analyze_compact.py) with browser as one more stratum."""
    spec = importlib.util.spec_from_file_location('analyze_compact', C.PROJECT / 'scripts/analyze_compact.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    everything = []
    for folder in CODING:
        _, coding_rows = module.load(C.PROJECT / folder)
        everything += coding_rows
    for r in data:
        if r['condition'] == 'opus-low-leads-haiku-low' and not include_opus:
            continue
        planner = r['leader'] or r['worker']
        everything.append({'tier': 'browser', 'task': r['task'], 'condition': r['condition'], 'planner': planner,
                           'coder': r['worker'], 'done': True, 'success': r['success'], 'partial': r['quality']})
    out = {}
    for metric in ('success', 'partial'):
        diffs = module.matched(everything, module.low_cross_vs_low_solo, metric)
        result = module.bootstrap(diffs)
        result['strata'] = dict(Counter(k[0] for k in diffs))
        out[metric] = result
    return out


def pct(x):
    return 'n/a' if x is None else f'{100 * x:+.1f} pp'


def interval(b, key):
    return f"[{100 * b[key][0]:+.1f}, {100 * b[key][1]:+.1f}]"


def markdown(value):
    lines = ['# UI-2 browser measurement: analysis', '',
             f"Valid workflows: {value['valid_workflows']}/80; pending or missing: {value['missing']}. "
             'Intervals: percentile bootstrap over task instances (4,000 resamples, seed 680). '
             'Margin 10 pp.', '',
             '| condition | n | passes | success | partial | median calls | median tokens | median active s | leader share | protocol errors | failures |',
             '| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |']
    for condition, v in value['by_condition'].items():
        if not v['n']:
            lines.append(f'| {condition} | 0 | | | | | | | | | |')
            continue
        lines.append(f"| {condition} | {v['n']} | {v['passes']} | {100 * v['success']:.1f}% | {100 * v['partial']:.1f}% | "
                     f"{v['median_calls']:.0f} | {v['median_tokens']:.0f} | {v['median_agent_seconds']:.0f} | "
                     f"{100 * v['leader_token_share']:.1f}% | {v['protocol_errors']} | {v['failures']} |")
    lines += ['', '| contrast | instances | mean | 95% CI | 90% CI | one-sided 95% upper | rejects +10 | equivalent | better/worse |',
              '| --- | ---: | ---: | --- | --- | ---: | :---: | :---: | ---: |']
    for name, b in value['contrasts'].items():
        if b is None:
            lines.append(f'| {name} | 0 | | | | | | | |')
            continue
        lines.append(f"| {name} | {b['instances']} | {pct(b['mean'])} | {interval(b, 'ci95')} | {interval(b, 'ci90')} | "
                     f"{pct(b['upper95_one_sided'])} | {'yes' if b['rejects_pair_better_by_10pp'] else 'no'} | "
                     f"{'yes' if b['equivalent_within_10pp'] else 'no'} | {b['better']}/{b['worse']} |")
    for name, p in value.get('pooled', {}).items():
        b = p['success']
        lines.append(f"\nPooled ({name}): {pct(b['mean'])}, 95% CI {interval(b, 'ci95')}, one-sided upper "
                     f"{pct(b['upper95_one_sided'])}, {b['pairs']} matched pairs over {b['tasks']} instances {b['strata']}; "
                     f"partial {pct(p['partial']['mean'])}.")
    lines += ['', 'Budget (conservative charge over all measurement runs):', '']
    for provider, v in value['budget'].items():
        lines.append(f"- {provider}: {v['requests']} requests, {v['conservative_charge']:,} tokens charged "
                     f"({v['known_tokens']:,} known; {v['usage_limit_calls']} usage-limit calls, {v['unknown_calls']} unknown)")
    return '\n'.join(lines) + '\n'


def main():
    data = rows()
    contrasts = {
        'PRIMARY pairs vs worker solo (success)': contrast(data, 'success', set(SOLO_OF)),
        'pairs vs worker solo (partial credit)': contrast(data, 'quality', set(SOLO_OF)),
        'luna leads hydrogen vs hydrogen solo': contrast(data, 'success', {'luna-low-leads-hydrogen-low'}),
        'luna leads haiku vs haiku solo': contrast(data, 'success', {'luna-low-leads-haiku-low'}),
        'opus leads haiku vs haiku solo': contrast(data, 'success', {'opus-low-leads-haiku-low'}),
        'small-model pairs only (3, 4) vs solo': contrast(data, 'success', {'luna-low-leads-hydrogen-low',
                                                                          'luna-low-leads-haiku-low'}),
        'EXPLORATORY opus leader vs luna leader (haiku worker)': contrast(
            data, 'success', {'opus-low-leads-haiku-low'}, reference='luna-low-leads-haiku-low'),
        'opus leader vs luna leader (partial)': contrast(
            data, 'quality', {'opus-low-leads-haiku-low'}, reference='luna-low-leads-haiku-low'),
    }
    totals, unknown = C.usage()
    todo, exhausted = C.pending()
    value = {'valid_workflows': len(data), 'missing': len(todo) + len(exhausted), 'by_condition': by_condition(data),
             'contrasts': contrasts, 'budget': totals, 'unknown_usage_runs': unknown,
             'attempts': {k: [a['kind'] for a in v] for k, v in C.attempts().items()}}
    try:
        value['pooled'] = {'coding 36 + browser, all pairs': pooled(data),
                           'coding 36 + browser, without Opus': pooled(data, include_opus=False)}
    except Exception as exc:  # The coding databases live outside the project; report rather than fail.
        value['pooled_error'] = f'{type(exc).__name__}: {exc}'
    (C.CAMPAIGN / 'analysis.json').write_text(json.dumps(value, indent=2, default=str) + '\n', encoding='utf-8')
    (C.CAMPAIGN / 'analysis.md').write_text(markdown(value), encoding='utf-8')
    if data:
        with open(C.CAMPAIGN / 'trials.csv', 'w', newline='', encoding='utf-8') as handle:
            writer = csv.DictWriter(handle, fieldnames=list(data[0]))
            writer.writeheader()
            writer.writerows(data)
    print(markdown(value))


if __name__ == '__main__':
    main()
