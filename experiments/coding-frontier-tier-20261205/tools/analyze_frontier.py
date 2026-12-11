"""Pre-specified analysis of the frontier coding tier (docs/frontier-tier-preregistration.md). Stdlib only.

    analyze_frontier.py OUT CAMPAIGN [CAMPAIGN ...]

Each CAMPAIGN is a prepared campaign folder (plan.json, trials.csv, calls.csv). Written on Dec 6 before any
measurement call; it was run on the screen (calibration) data only to check the code, and screen data is never
pooled with measurement data.

Rules taken from the pre-registration:
- Unit of independence: the task instance. Completed = state 'done' and neither status nor failure is
  'unknown' or 'interrupted_native_call'; anything else is missing (never imputed, never counted as a failure).
- Primary: delta_opus = success(opus-low-plans-c) - success(solo-c), matched on instance and coder, over the
  three coders; mean of matched differences; percentile bootstrap over instances, 4,000 resamples, seed 680.
  Benefit if delta > 0 and the 95% interval excludes 0; no useful benefit if the one-sided 95% upper bound is
  below +10 pp; otherwise inconclusive. Per band, then both bands pooled.
- Partial credit = mean over the instance's private groups of passed_cases / cases (a group missing from a
  completed result counts 0; a completed workflow with no graded code scores 0).
- Failure taxonomy only (success is never changed): a call whose CLI evidence says the response exceeded the
  output token maximum (the 8,192-token stage allowance, thinking included) is labelled 'output_token_cap'
  instead of the harness label 'output_format'.
"""
import csv
import json
import math
import random
import sqlite3
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
OPUS = 'opus-low'
SMALL = ('luna-low', 'hydrogen-low', 'haiku-low')
PLAN_CAP = 4000
LOST = {'unknown', 'interrupted_native_call'}  # lost to infrastructure: missing, never a failure
RESAMPLES, SEED = 4000, 680


def load(folder):
    folder = Path(folder)
    plan = json.loads((folder / 'plan.json').read_text(encoding='utf-8'))
    with open(folder / 'trials.csv', newline='', encoding='utf-8') as handle:
        trials = list(csv.DictReader(handle))
    calls = Counter()
    if (folder / 'calls.csv').exists():
        with open(folder / 'calls.csv', newline='', encoding='utf-8') as handle:
            for row in csv.DictReader(handle):
                calls[row['job']] += 1
    plans, checks, capped = {}, {}, set()
    db = sqlite3.connect(f"file:{Path(plan['database']).as_posix()}?mode=ro", uri=True)
    try:
        for job, folder_name, result in db.execute('SELECT job, folder, result FROM attempts'):
            if isinstance(result, str) and json.loads(result).get('error_kind') == 'output_format':
                for native in Path(folder_name).glob('cli/*/native.json'):
                    if 'output token maximum' in native.read_text(encoding='utf-8', errors='replace'):
                        capped.add(job)
        for job, stage, value in db.execute('SELECT job, stage, value FROM phases'):
            if stage == 'plan' and isinstance(value, str):
                text = json.loads(value)
                plans[job] = len(text) if isinstance(text, str) else None
        for job, result in db.execute('SELECT id, result FROM jobs'):
            if isinstance(result, str):
                checks[job] = json.loads(result).get('checks') or {}
    finally:
        db.close()
    band = plan.get('band') or folder.name
    groups = defaultdict(set)
    for job, found in checks.items():
        task = next((t['task'] for t in trials if t['id'] == job), None)
        if task:
            groups[task] |= {g for g in found if g != 'public'}
    rows = []
    for t in trials:
        completed = t['state'] == 'done' and not {t['status'], t['failure_kind']} & LOST
        found = checks.get(t['id'], {})
        names = sorted(groups[t['task']])
        fractions = [found[g]['passed_cases'] / found[g]['cases'] if g in found and found[g].get('cases') else 0.0
                     for g in names]
        rows.append({'id': t['id'], 'band': band, 'task': t['task'], 'instance': f"{band}:{t['task']}",
                     'family': t['task'].split('-')[1], 'condition': t['condition'], 'planner': t['planner'],
                     'coder': t['coder'], 'completed': completed,
                     'success': (t['success'] == 'True') if completed else None,
                     'partial': (statistics.fmean(fractions) if fractions else 0.0) if completed else None,
                     'status': t['status'],
                     'failure_kind': 'output_token_cap' if t['id'] in capped and t['success'] != 'True'
                     else t['failure_kind'] or ('' if t['success'] == 'True' else t['status']),
                     'tokens': float(t['known_tokens'] or 0), 'active_seconds': float(t['active_seconds'] or 0),
                     'calls': calls.get(t['id'], 0), 'plan_chars': plans.get(t['id'])})
    return plan, rows


def cell(index, instance, planner, coder, measure):
    row = index.get((instance, planner, coder))
    return None if row is None or not row['completed'] else float(row[measure])


def contrast(rows, pairs, measure='success'):
    """pairs(coder) -> (planner_a, coder_a, planners_b, coder_b): a minus the mean of the completed b cells."""
    index = {(r['instance'], r['planner'], r['coder']): r for r in rows}
    by_instance = defaultdict(list)
    for instance in sorted({r['instance'] for r in rows}):
        for coder in SMALL:
            pa, ca, pbs, cb = pairs(coder)
            a = cell(index, instance, pa, ca, measure)
            bs = [v for v in (cell(index, instance, pb, cb, measure) for pb in pbs) if v is not None]
            if a is not None and bs:
                by_instance[instance].append(a - statistics.fmean(bs))
    return bootstrap(by_instance)


def bootstrap(by_instance):
    instances = sorted(by_instance)
    flat = [d for i in instances for d in by_instance[i]]
    if not flat:
        return {'n_instances': 0, 'n_pairs': 0, 'estimate': None}
    rng, draws = random.Random(SEED), []
    for _ in range(RESAMPLES):
        sample = [d for i in rng.choices(instances, k=len(instances)) for d in by_instance[i]]
        draws.append(statistics.fmean(sample))
    draws.sort()
    q = lambda p: draws[min(len(draws) - 1, max(0, math.ceil(p * len(draws)) - 1))]  # noqa: E731
    return {'n_instances': len(instances), 'n_pairs': len(flat), 'estimate': round(statistics.fmean(flat), 4),
            'ci95': [round(q(.025), 4), round(q(.975), 4)], 'upper95_one_sided': round(q(.95), 4)}


def decide(result):
    if result.get('estimate') is None:
        return 'no data'
    if result['estimate'] > 0 and result['ci95'][0] > 0:
        return 'benefit'
    if result['upper95_one_sided'] < 0.10:
        return 'no useful benefit'
    return 'inconclusive'


def spearman(xs, ys):
    def ranks(v):
        order = sorted(range(len(v)), key=v.__getitem__)
        out, i = [0.0] * len(v), 0
        while i < len(v):
            j = i
            while j + 1 < len(v) and v[order[j + 1]] == v[order[i]]:
                j += 1
            for k in range(i, j + 1):
                out[order[k]] = (i + j) / 2
            i = j + 1
        return out
    if len(xs) < 3:
        return None
    rx, ry = ranks(xs), ranks(ys)
    mx, my = statistics.fmean(rx), statistics.fmean(ry)
    sx = math.sqrt(sum((a - mx) ** 2 for a in rx))
    sy = math.sqrt(sum((b - my) ** 2 for b in ry))
    return None if not sx or not sy else round(sum((a - mx) * (b - my) for a, b in zip(rx, ry, strict=True))
                                              / (sx * sy), 4)


def rate(rows, measure='success'):
    done = [r for r in rows if r['completed']]
    return {'completed': len(done), 'missing': len(rows) - len(done),
            'rate': round(statistics.fmean(float(r[measure]) for r in done), 4) if done else None}


def analyse(rows):
    conditions = sorted({r['condition'] for r in rows})
    out = {'instances': len({r['instance'] for r in rows}), 'workflows': len(rows),
           'by_condition': {c: rate([r for r in rows if r['condition'] == c]) for c in conditions}}
    primary = contrast(rows, lambda c: (OPUS, c, [c], c))
    out['primary_delta_opus'] = {**primary, 'decision': decide(primary),
                                 'per_coder': {c: contrast([r for r in rows if r['coder'] == c],
                                                           lambda k: (OPUS, k, [k], k)) for c in SMALL}}
    has = lambda planner: any(r['planner'] == planner for r in rows)  # noqa: E731
    secondary = {}
    if any(r['planner'] in SMALL and r['planner'] != r['coder'] for r in rows):
        secondary['opus_vs_small_cross_plans'] = contrast(rows, lambda c: (OPUS, c, [p for p in SMALL if p != c], c))
    if has('none'):
        secondary['solo_minus_direct'] = contrast(rows, lambda c: (c, c, ['none'], c))
        secondary['opus_plans_minus_direct'] = contrast(rows, lambda c: (OPUS, c, ['none'], c))
    secondary['opus_solo_minus_opus_planned_pair'] = contrast(rows, lambda c: (OPUS, OPUS, [OPUS], c))
    secondary['partial_credit'] = {'delta_opus': contrast(rows, lambda c: (OPUS, c, [c], c), 'partial')}
    if 'opus_vs_small_cross_plans' in secondary:
        secondary['partial_credit']['opus_vs_small_cross_plans'] = contrast(
            rows, lambda c: (OPUS, c, [p for p in SMALL if p != c], c), 'partial')
    if has('none'):
        secondary['partial_credit']['solo_minus_direct'] = contrast(rows, lambda c: (c, c, ['none'], c), 'partial')
    secondary['partial_credit']['by_condition'] = {c: rate([r for r in rows if r['condition'] == c], 'partial')
                                                   for c in conditions}
    secondary['by_family_condition'] = {f: {c: rate([r for r in rows if r['family'] == f and r['condition'] == c])
                                            for c in conditions} for f in sorted({r['family'] for r in rows})}
    planned = [r for r in rows if r['planner'] != 'none' and r['plan_chars'] is not None]
    secondary['plan_length'] = {
        p: {'n': len(v), 'median_chars': statistics.median(v), 'at_cap_rate': round(sum(x >= PLAN_CAP for x in v) / len(v), 4)}
        for p in sorted({r['planner'] for r in planned}) for v in [[r['plan_chars'] for r in planned if r['planner'] == p]]}
    pair_rows = [r for r in planned if r['planner'] != r['coder'] and r['completed']]
    secondary['plan_length_vs_pair_success_spearman'] = {
        p: spearman([r['plan_chars'] for r in pair_rows if r['planner'] == p],
                    [float(r['success']) for r in pair_rows if r['planner'] == p])
        for p in sorted({r['planner'] for r in pair_rows})}
    index = {(r['instance'], r['planner'], r['coder']): r for r in rows}
    points = []
    for r in pair_rows:
        ps = cell(index, r['instance'], r['planner'], r['planner'], 'success')
        cs = cell(index, r['instance'], r['coder'], r['coder'], 'success')
        if ps is not None and cs is not None:
            points.append((r['coder'], ps, cs, float(r['success'])))
    demeaned = []
    for coder in SMALL:
        mine = [p for p in points if p[0] == coder]
        if mine:
            means = [statistics.fmean(p[k] for p in mine) for k in (1, 2, 3)]
            demeaned += [tuple(p[k] - means[k - 1] for k in (1, 2, 3)) for p in mine]
    secondary['correlations_within_coder_spearman'] = {
        'n': len(demeaned),
        'planner_solo_vs_pair': spearman([d[0] for d in demeaned], [d[2] for d in demeaned]),
        'coder_solo_vs_pair': spearman([d[1] for d in demeaned], [d[2] for d in demeaned])}
    secondary['cost_by_condition'] = {
        c: {'mean_tokens': round(statistics.fmean(r['tokens'] for r in v)), 'mean_active_seconds':
            round(statistics.fmean(r['active_seconds'] for r in v), 1), 'mean_calls': round(statistics.fmean(
                r['calls'] for r in v), 2)}
        for c in conditions for v in [[r for r in rows if r['condition'] == c and r['completed']]] if v}
    secondary['failure_taxonomy'] = {c: dict(Counter(r['failure_kind'] or 'passed' for r in rows
                                                      if r['condition'] == c and r['completed']))
                                     for c in conditions}
    out['secondary'] = secondary
    return out


def main(out, folders):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    bands, everything, roles = {}, [], set()
    for folder in folders:
        plan, rows = load(folder)
        roles.add(plan.get('data_role', 'measurement'))
        bands[rows[0]['band'] if rows else Path(folder).name] = analyse(rows)
        everything += rows
    if len(roles) > 1:
        sys.exit('screen (calibration) and measurement data are never pooled')
    result = {'data_role': roles.pop(), 'bands': bands}
    if len(bands) > 1:
        result['pooled'] = analyse(everything)
    bands_file = HERE / 'bands.json'
    if bands_file.exists() and result['data_role'] != 'calibration':
        screen = json.loads(bands_file.read_text(encoding='utf-8'))['families']
        result['regression_to_mean'] = {
            f: {'screen_small_solo_rate': round(v['small_solo_passes'] / max(1, v['small_solo_completed']), 4),
                'measurement_small_solo': rate([r for r in everything if r['family'] == f
                                                and r['planner'] == r['coder'] and r['coder'] in SMALL])}
            for f, v in screen.items() if any(r['family'] == f for r in everything)}
    with open(out / 'trials-analysed.csv', 'w', newline='', encoding='utf-8') as handle:
        writer = csv.DictWriter(handle, fieldnames=list(everything[0]))
        writer.writeheader()
        writer.writerows(everything)
    (out / 'analysis.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({k: {'primary': v['primary_delta_opus']} for k, v in bands.items()}, indent=2))


if __name__ == '__main__':
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2:])
