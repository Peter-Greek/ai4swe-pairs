"""Write preregistration.json once: document SHA-256, plan hash, the 80 selected rows and the run order.

Run order: instances interleaved by family (invoices, shop, calendar, tickets for -1, then -2, ...); for
each instance conditions 1-4 in an order seeded by 680 + instance index; then condition 5 for every
instance in the same instance order. No model or VM is contacted.
"""
import hashlib
import json
import random
import sys
from datetime import UTC, datetime

import campaign as C

DOCUMENT = C.PROJECT / 'docs/ui2-browser-preregistration.md'
FAMILIES = ('invoices', 'shop', 'calendar', 'tickets')


def main():
    target = C.CAMPAIGN / 'preregistration.json'
    if target.exists():
        sys.exit('preregistration.json already exists; it is written once')
    plan = json.loads((C.PLAN / 'plan.json').read_text(encoding='utf-8'))
    index = {(r['task_id'], r['condition']): r['run_id'] for r in plan['rows']}
    instances = [f'b2-{family}-{k}' for k in range(1, 5) for family in FAMILIES]
    order = []
    for i, task in enumerate(instances):
        first = C.CONDITIONS[:4]
        random.Random(680 + i).shuffle(first)
        order += [index[(task, condition)] for condition in first]
    order += [index[(task, C.CONDITIONS[4])] for task in instances]
    assert len(order) == len(set(order)) == 80
    calls = sorted(C.RUNS.glob('*/ledger.json')) if C.RUNS.exists() else []
    value = {'document': '../../docs/ui2-browser-preregistration.md',
             'sha256': hashlib.sha256(DOCUMENT.read_bytes()).hexdigest(),
             'plan_hash': plan['plan_hash'], 'source_hash': plan['source_hash'],
             'ui2_worker_sha256': plan['ui2_worker_sha256'], 'baseline_sha256': plan['baseline_sha256'],
             'conditions': C.CONDITIONS, 'instances': instances, 'run_order': order,
             'selected_run_ids': sorted(order), 'planned_rows_in_plan': len(plan['rows']),
             'budgets': {k: {'requests': v[0], 'tokens': v[1]} for k, v in C.BUDGET.items()},
             'cutoff_utc': C.CUTOFF.isoformat(),
             'model_calls_before_registration': 0 if not calls else 'runs exist',
             'registered_at_utc': datetime.now(UTC).isoformat()}
    target.write_text(json.dumps(value, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({k: value[k] for k in ('sha256', 'plan_hash', 'source_hash', 'registered_at_utc')}, indent=2))


if __name__ == '__main__':
    main()
