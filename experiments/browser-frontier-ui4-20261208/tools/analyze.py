"""Pre-registered analysis of the UI-4 browser frontier tier (docs/browser-frontier-ui4-preregistration.md).

Read-only: result files and ledgers. No model or VM. Writes <stage>/analysis.json, analysis.md and trials.csv.

    analyze.py screen        # descriptive: per condition and per family, with the band rule's s and o
    analyze.py measurement   # primary Δ_opus per band and pooled, secondary contrasts, cost, failures
"""
import csv
import json
import random
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

import tier as T

REPS, SEED, MARGIN = 4000, 680, 0.10
OPUS_PAIRS = {'opus-low-leads-hydrogen-low': 'solo-hydrogen-low', 'opus-low-leads-haiku-low': 'solo-haiku-low'}
SMALL_PAIRS = {'luna-low-leads-hydrogen-low': 'solo-hydrogen-low', 'luna-low-leads-haiku-low': 'solo-haiku-low',
               'haiku-low-leads-hydrogen-low': 'solo-hydrogen-low', 'hydrogen-low-leads-haiku-low': 'solo-haiku-low'}
LIMITS = {'turn_limit', 'tool_limit', 'token_limit', 'token_overrun', 'time_limit', 'time_overrun',
          'watchdog_timeout', 'input_reservation_limit', 'output_token_overrun'}


def failure(result):
    """Failure taxonomy (pre-registered categories)."""
    if result['success']:
        return 'pass'
    if T.classify(result) == 'infrastructure':
        return 'infrastructure'
    status, error = result['status'], result.get('error') or ''
    if status in LIMITS:
        return 'limit: ' + status
    if status == 'error':
        if 'output' in error.lower() and ('limit' in error.lower() or 'ceiling' in error.lower()):
            return 'limit: output allowance'
        return 'transport error' if error.startswith('ProviderError') else 'error'
    if status != 'completed':
        return status
    failed = [k for k, v in result['checks'].items() if not v['passed']]
    if failed == ['others-unchanged']:
        return 'changed something else'
    return 'wrong answer or not saved'


def protocol_errors(path):
    lines = Path(path).parent.joinpath('trajectory.jsonl').read_text(encoding='utf-8').splitlines()
    return sum(json.loads(x).get('event') == 'protocol_error' for x in lines if x.strip())


def rows(stage):
    out = []
    for run_id, r in stage.valid_results().items():
        counters = r.get('counters') or {}
        out.append({'run_id': run_id, 'task': r['task_id'], 'family': r['task_id'].split('-')[1],
                    'condition': r['condition'], 'leader': r['leader'] or '', 'worker': r['worker'],
                    'success': bool(r['success']), 'quality': r['quality'], 'status': r['status'],
                    'failure': failure(r), 'calls': r['model_calls'], 'tool_calls': r['tool_calls'],
                    'turns': r['turns'], 'protocol_errors': protocol_errors(r['_path']),
                    'tokens': r['known_tokens'], 'token_usage_complete': r['token_usage_complete'],
                    'leader_tokens': counters.get('leader_tokens', 0),
                    'output_tokens': counters.get('output_tokens', 0),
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
    low, high = q(0.025), q(0.975)
    mean = statistics.fmean(values)
    return {'mean': mean, 'instances': len(keys), 'ci95': [low, high], 'ci90': [q(0.05), q(0.95)],
            'upper95_one_sided': q(0.95), 'better': sum(v > 0 for v in values), 'worse': sum(v < 0 for v in values),
            'benefit': mean > 0 and low > 0, 'no_useful_benefit': q(0.95) < MARGIN}


def contrast(data, metric, pairs, reference=None, tasks=None):
    """Per instance: mean over the listed conditions of (condition - its reference) on `metric`."""
    index = {(r['task'], r['condition']): r for r in data if tasks is None or r['task'] in tasks}
    per = defaultdict(list)
    for (task, condition), r in index.items():
        if condition in pairs:
            other = index.get((task, reference or pairs[condition]))
            if other is not None:
                per[task].append(float(r[metric]) - float(other[metric]))
    return bootstrap({k: statistics.fmean(v) for k, v in per.items()})


def summary(items):
    if not items:
        return {'n': 0}
    return {'n': len(items), 'passes': sum(r['success'] for r in items),
            'success': statistics.fmean(r['success'] for r in items),
            'partial': statistics.fmean(r['quality'] for r in items),
            'median_calls': statistics.median(r['calls'] for r in items),
            'median_tokens': statistics.median(r['tokens'] for r in items),
            'mean_tokens': statistics.fmean(r['tokens'] for r in items),
            'median_agent_seconds': statistics.median(r['agent_seconds'] for r in items),
            'leader_token_share': sum(r['leader_tokens'] for r in items) / max(1, sum(r['tokens'] for r in items)),
            'successes_per_1m_tokens': 1e6 * sum(r['success'] for r in items) / max(1, sum(r['tokens'] for r in items)),
            'protocol_errors': sum(r['protocol_errors'] for r in items),
            'failures': dict(Counter(r['failure'] for r in items if not r['success']))}


def pct(x):
    return 'n/a' if x is None else f'{100 * x:+.1f} pp'


def table(title, groups):
    lines = [f'### {title}', '', '| group | n | passes | success | partial | median calls | median tokens | '
             'median active s | leader share | protocol errors | failures |',
             '| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |']
    for name, v in groups.items():
        if not v['n']:
            lines.append(f'| {name} | 0 | | | | | | | | | |')
            continue
        lines.append(f"| {name} | {v['n']} | {v['passes']} | {100 * v['success']:.1f}% | {100 * v['partial']:.1f}% | "
                     f"{v['median_calls']:.0f} | {v['median_tokens']:.0f} | {v['median_agent_seconds']:.0f} | "
                     f"{100 * v['leader_token_share']:.1f}% | {v['protocol_errors']} | {v['failures']} |")
    return lines + ['']


def contrast_lines(contrasts):
    lines = ['| contrast | instances | mean | 95% CI | one-sided 95% upper | benefit | no useful benefit | better/worse |',
             '| --- | ---: | ---: | --- | ---: | :---: | :---: | ---: |']
    for name, b in contrasts.items():
        if b is None:
            lines.append(f'| {name} | 0 | | | | | | |')
            continue
        lines.append(f"| {name} | {b['instances']} | {pct(b['mean'])} | [{100 * b['ci95'][0]:+.1f}, "
                     f"{100 * b['ci95'][1]:+.1f}] | {pct(b['upper95_one_sided'])} | {'yes' if b['benefit'] else 'no'} | "
                     f"{'yes' if b['no_useful_benefit'] else 'no'} | {b['better']}/{b['worse']} |")
    return lines + ['']


def budget_lines(totals):
    return [f"- {p}: {v['requests']} requests, {v['conservative_charge']:,} tokens charged ({v['known_tokens']:,} "
            f"known; {v['usage_limit_calls']} usage-limit calls, {v['unknown_calls']} unknown)" for p, v in totals.items()]


def main():
    stage = T.Stage(sys.argv[1])
    data = rows(stage)
    todo, exhausted = stage.pending()
    totals, unknown = stage.usage()
    conditions = stage.prereg()['conditions']
    value = {'stage': stage.name, 'valid_workflows': len(data), 'registered': len(stage.prereg()['run_order']),
             'pending': todo, 'exhausted': exhausted,
             'by_condition': {c: summary([r for r in data if r['condition'] == c]) for c in conditions},
             'by_family_condition': {f: {c: summary([r for r in data if r['family'] == f and r['condition'] == c])
                                         for c in conditions} for f in T.FAMILIES},
             'budget': totals, 'unknown_usage_runs': unknown,
             'attempts': {k: [a['kind'] for a in v] for k, v in stage.attempts().items()},
             'operator_review': dict(zip(('infrastructure_attempts', 'acknowledged_unknown_usage'),
                                         ({f'{run}/{rid}': why for (run, rid), why in stage.reviewed()[0].items()},
                                          stage.reviewed()[1])))}
    lines = [f'# UI-4 browser frontier tier: {stage.name} analysis', '',
             f"Valid workflows: {len(data)}/{value['registered']}; pending {len(todo)}, at the attempt limit "
             f"{len(exhausted)}. Intervals: percentile bootstrap over task instances (4,000 resamples, seed 680).", '']
    lines += table('By condition', value['by_condition'])
    for family in T.FAMILIES:
        groups = {c: v for c, v in value['by_family_condition'][family].items() if v['n']}
        if groups:
            lines += table(f'Family {family}', groups)
    if stage.name == 'measurement':
        bands = T.read(T.BANDS)
        band_tasks = {band: {r['task'] for r in data if r['family'] in bands[band]} for band in ('medium', 'hard')}
        band_tasks['pooled'] = {r['task'] for r in data}
        value['contrasts'] = {}
        for band, tasks in band_tasks.items():
            if not tasks:
                continue
            value['contrasts'][band] = {
                'PRIMARY delta_opus: opus leads w vs solo w (success)': contrast(data, 'success', OPUS_PAIRS, tasks=tasks),
                'delta_opus (partial credit)': contrast(data, 'quality', OPUS_PAIRS, tasks=tasks),
                'opus leads hydrogen vs hydrogen solo': contrast(
                    data, 'success', {'opus-low-leads-hydrogen-low': 'solo-hydrogen-low'}, tasks=tasks),
                'opus leads haiku vs haiku solo': contrast(
                    data, 'success', {'opus-low-leads-haiku-low': 'solo-haiku-low'}, tasks=tasks),
                'small-leader pairs vs worker solo': contrast(data, 'success', SMALL_PAIRS, tasks=tasks),
                'opus leader vs luna leader (same worker)': contrast(
                    data, 'success', {'opus-low-leads-hydrogen-low': 'luna-low-leads-hydrogen-low',
                                      'opus-low-leads-haiku-low': 'luna-low-leads-haiku-low'}, tasks=tasks),
                'opus leader vs fast cross leader (same worker)': contrast(
                    data, 'success', {'opus-low-leads-hydrogen-low': 'haiku-low-leads-hydrogen-low',
                                      'opus-low-leads-haiku-low': 'hydrogen-low-leads-haiku-low'}, tasks=tasks),
                'opus solo vs opus-led pairs': contrast(
                    data, 'success', {'opus-low-leads-hydrogen-low': 'solo-opus-low',
                                      'opus-low-leads-haiku-low': 'solo-opus-low'}, tasks=tasks)}
            lines += [f'### Contrasts: {band}', ''] + contrast_lines(value['contrasts'][band])
        lines.append('Note: "opus solo vs opus-led pairs" is pair minus Opus solo (negative = ability lost through delegation).')
        lines.append('')
    else:
        band_view = {}
        for family in T.FAMILIES:
            fam = [r for r in data if r['family'] == family]
            band_view[family] = {'s': sum(r['success'] for r in fam if r['condition'] in T.FAST_SOLOS),
                                 'fast_valid': sum(r['condition'] in T.FAST_SOLOS for r in fam),
                                 'o': sum(r['success'] for r in fam if r['condition'] == 'solo-opus-low'),
                                 'opus_valid': sum(r['condition'] == 'solo-opus-low' for r in fam)}
        value['band_inputs'] = band_view
        lines += ['### Band rule inputs (s of 6 fast solos, o of 3 Opus solos)', '',
                  '| family | s | fast valid | o | Opus valid |', '| --- | ---: | ---: | ---: | ---: |']
        lines += [f"| {f} | {v['s']} | {v['fast_valid']} | {v['o']} | {v['opus_valid']} |" for f, v in band_view.items()]
        lines.append('')
    lines += ['Budget (conservative charge over all runs of this stage):', ''] + budget_lines(totals)
    (stage.root / 'analysis.json').write_text(json.dumps(value, indent=2, default=str) + '\n', encoding='utf-8')
    (stage.root / 'analysis.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    if data:
        with open(stage.root / 'trials.csv', 'w', newline='', encoding='utf-8') as handle:
            writer = csv.DictWriter(handle, fieldnames=list(data[0]))
            writer.writeheader()
            writer.writerows(data)
    print('\n'.join(lines))


if __name__ == '__main__':
    main()
