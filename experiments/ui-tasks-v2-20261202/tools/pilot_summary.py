"""Aggregate UI-2 pilot runs: per-workflow rows, per-provider ledger totals and remaining pilot budget.

Read-only over run folders; never contacts a VM or model. Usage:
    python pilot_summary.py RUN_DIR [RUN_DIR ...] --out PREFIX
"""
import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

CAP_REQUESTS, CAP_TOKENS = 150, 3_000_000
PROVIDER = {'luna': 'codex', 'haiku': 'claude', 'hydrogen': 'google'}


def classify(result, trajectory):
    if result['success']:
        return 'pass'
    status, error = result['status'], result.get('error') or ''
    if status != 'completed':
        if 'SafetyError' in error or 'budget' in error.lower() or 'cap' in error.lower():
            return 'budget-stop'
        return status  # time_limit, turn_limit, tool_limit, token_limit, input_reservation_limit, error...
    events = [json.loads(line) for line in trajectory.read_text(encoding='utf-8').splitlines() if line.strip()]
    saved = [k for k, v in result['checks'].items() if not v['passed']]
    if any(k.endswith('-recorded') or k.startswith('exactly-one') for k in saved):
        return 'not-saved-or-duplicate'
    if any(e['event'] == 'protocol_error' for e in events) and len(saved) == len(result['checks']):
        return 'protocol'
    return 'wrong-answer'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('runs', nargs='+')
    parser.add_argument('--out', required=True)
    args = parser.parse_args()
    rows, providers = [], defaultdict(lambda: defaultdict(int))
    for run in map(Path, args.runs):
        ledger = json.loads((run / 'ledger.json').read_text())
        for model, usage in ledger.get('current_usage_by_model', {}).items():
            name = model.split('-')[0]
            for key in ('requests', 'known_tokens', 'conservative_charge', 'unknown_calls'):
                providers[name][key] += usage.get(key, 0)
        providers['_all']['unknown_usage_flags'] += int(bool(ledger.get('unknown_usage')))
        for path in sorted((run / 'batch/attempts').glob('*/result.json')):
            r = json.loads(path.read_text())
            setup = path.parent / 'setup.json'
            protocol_errors = sum(json.loads(line)['event'] == 'protocol_error'
                                  for line in (path.parent / 'trajectory.jsonl').read_text(encoding='utf-8').splitlines()
                                  if line.strip())
            c = r.get('counters', {})
            rows.append({'run': run.name, 'run_id': r['run_id'], 'task': r['task_id'], 'domain': r['domain'],
                         'family': r['task_id'].split('-')[1], 'condition': r['condition'],
                         'leader': r['leader'] or '', 'worker': r['worker'], 'success': r['success'],
                         'quality': round(r['quality'], 3), 'status': r['status'],
                         'failure': classify(r, path.parent / 'trajectory.jsonl'),
                         'failed_checks': ';'.join(k for k, v in r['checks'].items() if not v['passed']),
                         'elapsed_s': round(r['elapsed_seconds'], 1), 'agent_s': round(r.get('agent_seconds') or 0, 1),
                         'setup_s': round(json.loads(setup.read_text())['seconds'], 1) if setup.exists() else '',
                         'model_calls': r['model_calls'], 'tool_calls': r['tool_calls'], 'turns': r['turns'],
                         'coordination': r['coordination_messages'], 'protocol_errors': protocol_errors,
                         'input_tokens': c.get('input_tokens', 0), 'output_tokens': c.get('output_tokens', 0),
                         'cache_tokens': c.get('cache_tokens', 0), 'known_tokens': r['known_tokens'],
                         'token_usage_complete': r['token_usage_complete'],
                         'leader_tokens': c.get('leader_tokens', 0), 'worker_tokens': c.get('worker_tokens', 0) + c.get('solo_tokens', 0),
                         'error': (r.get('error') or '')[:160]})
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if rows:
        with open(out.with_suffix('.csv'), 'w', newline='', encoding='utf-8') as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    budget = {name: {**values, 'remaining_requests': CAP_REQUESTS - values['requests'],
                     'remaining_conservative_tokens': CAP_TOKENS - values['conservative_charge']}
              for name, values in providers.items() if name != '_all'}
    summary = {'workflows': len(rows), 'passes': sum(r['success'] for r in rows),
               'unknown_usage_flags': providers['_all']['unknown_usage_flags'], 'providers': budget, 'rows': rows}
    out.with_suffix('.json').write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8')
    for r in rows:
        print(f"{r['task']:16s} {r['condition']:32s} {'PASS' if r['success'] else 'fail':4s} q={r['quality']:.2f} "
              f"{r['status']:12s} {r['failure']:22s} calls={r['model_calls']:2d} tools={r['tool_calls']:2d} "
              f"tok={r['known_tokens']:7d} t={r['elapsed_s']:6.1f}s {r['failed_checks'][:60]}")
    print(json.dumps({'workflows': summary['workflows'], 'passes': summary['passes'], 'providers': budget}, indent=1))


if __name__ == '__main__':
    main()
