"""Write a stage's preregistration.json once: document SHA-256, plan hash, the selected rows and the run order.

    register.py screen        # 15 screen instances x 3 solo conditions
    register.py measurement   # needs bands.json; r1..r4 of every banded family x 9 conditions

Screen order: instances cal1, cal2, cal3, families interleaved; per instance the three solos in an order
seeded by 680 + instance index. Measurement order: block A (primary) for every instance (r1..r4, families
interleaved), then block B, each instance's conditions seeded by 680 + instance index. No model or VM is
contacted.
"""
import hashlib
import json
import random
import sys
from datetime import UTC, datetime

import tier as T


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def order_for(instances, blocks, index):
    order = []
    for block in blocks:
        for i, task in enumerate(instances):
            names = list(block)
            random.Random(680 + i).shuffle(names)
            order += [index[(task, c)] for c in names]
    return order


def main():
    stage = T.Stage(sys.argv[1])
    target = stage.root / 'preregistration.json'
    if target.exists():
        sys.exit('preregistration.json already exists; it is written once')
    plan = T.read(stage.plan / 'plan.json')
    if plan['task_suites'] != ['ui-4'] or plan['native_call_seconds'] != 600:
        sys.exit('plan is not a UI-4 plan')
    index = {(r['task_id'], r['condition']): r['run_id'] for r in plan['rows']}
    extra = {}
    if stage.name == 'screen':
        instances = [f'b4-{f}-{s}' for s in ('cal1', 'cal2', 'cal3') for f in T.FAMILIES]
        conditions, blocks = T.SCREEN_CONDITIONS, [T.SCREEN_CONDITIONS]
    else:
        bands = T.read(T.BANDS)
        families = [f for f in T.FAMILIES if bands['families'][f]['band'] in {'medium', 'hard'}]
        if not families:
            sys.exit('both bands are empty; stage 2 does not run')
        instances = [f'b4-{f}-r{k}' for k in range(1, 5) for f in families]
        conditions, blocks = T.BLOCK_A + T.BLOCK_B, [T.BLOCK_A, T.BLOCK_B]
        extra = {'bands_sha256': sha(T.BANDS), 'families': families,
                 'band_of_family': {f: bands['families'][f]['band'] for f in families}}
    if set(plan['config']['task_ids']) != set(instances):
        sys.exit('plan tasks differ from the registered instances')
    order = order_for(instances, blocks, index)
    assert len(order) == len(set(order)) == len(instances) * len(conditions)
    value = {'document': '../../../docs/browser-frontier-ui4-preregistration.md', 'sha256': sha(T.DOCUMENT),
             'stage': stage.name, 'plan_hash': plan['plan_hash'], 'source_hash': plan['source_hash'],
             'suite_hash': plan['suite_hash'], 'ui2_worker_sha256': plan['ui2_worker_sha256'],
             'baseline_sha256': plan['baseline_sha256'], 'conditions': conditions, 'instances': instances,
             'run_order': order, 'selected_run_ids': sorted(order), 'planned_rows_in_plan': len(plan['rows']),
             'budgets': {k: {'requests': v[0], 'tokens': v[1]} for k, v in stage.budget.items()},
             'cutoff_utc': T.CUTOFF.isoformat(), **extra,
             'model_calls_before_registration': 0 if not stage.runs.exists() else 'runs exist',
             'registered_at_utc': datetime.now(UTC).isoformat()}
    target.write_text(json.dumps(value, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({k: value[k] for k in ('stage', 'sha256', 'plan_hash', 'source_hash', 'registered_at_utc')}
                     | {'rows': len(order)}, indent=2))


if __name__ == '__main__':
    main()
