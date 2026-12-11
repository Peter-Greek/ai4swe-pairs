"""Export a frozen coding collection without publishing prompts or native envelopes."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import statistics
from collections import defaultdict
from pathlib import Path

from ai4swe.schema import digest, write_json


def read(path, default=None):
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else default


def csv_file(path, rows):
    columns = list(dict.fromkeys(k for row in rows for k in row))
    with path.open('w', newline='', encoding='utf-8') as handle:
        writer = csv.DictWriter(handle, columns)
        writer.writeheader()
        writer.writerows(rows)


def export(root, snapshot=False):
    root = Path(root).resolve()
    document = read(root / 'plan.json')
    if document['plan_hash'] != digest({k: v for k, v in document.items() if k != 'plan_hash'}):
        raise ValueError('Frozen plan digest mismatch')
    state = read(root / 'state.json', {})
    if not snapshot and state.get('phase') != 'finished':
        raise ValueError('Collection still running; use --snapshot for explicitly provisional data')
    skipped = {v['cell']['cell_id']: v['reason'] for v in state.get('skipped', [])}
    trials, calls, verified, native_failures = [], [], [], 0
    account_usage = {m['id']: dict(requests=0, known_tokens=0, conservative_charge=0, unknown_calls=0)
                     for m in document['models']}
    accounting_uncertain = False
    grouped = defaultdict(list)
    for cell in document['rows']:
        folder = root / 'cells' / cell['cell_id']
        ledger = read(folder / 'ledger.json', {})
        accounting_uncertain |= bool(ledger.get('unknown_usage') or ledger.get('in_flight'))
        for mid, usage in ledger.get('current_usage_by_model', {}).items():
            for key in account_usage[mid]:
                account_usage[mid][key] += usage.get(key, 0)
        if ledger.get('in_flight'):
            mid = ledger.get('in_flight_model')
            if mid in account_usage:
                account_usage[mid]['conservative_charge'] += ledger.get('reserved_tokens', 0)
                account_usage[mid]['unknown_calls'] += 1
        selection = read(folder / 'batch/selection.json', {})
        selected = selection.get('selected_run_ids', [])
        if len(selected) > 1:
            raise ValueError('A collection cell must select exactly one condition')
        attempt = folder / 'batch/attempts' / selected[0] if selected else folder / 'missing'
        result = read(attempt / 'result.json')
        row = {**cell, 'delivery': 'result-available' if result else
               'skipped' if cell['cell_id'] in skipped else 'started-no-result' if folder.exists() else 'unattempted',
               'skip_reason': skipped.get(cell['cell_id'], '')}
        if result:
            if any(result.get(k) != cell[k] for k in ('task_id', 'repeat', 'leader', 'worker')):
                raise ValueError('Result does not match the prespecified cell')
            checks = result['checks']
            row.update({k: result.get(k) for k in ('run_id', 'condition', 'status', 'success', 'quality',
                'elapsed_seconds', 'agent_seconds', 'verification_seconds', 'model_calls', 'tool_calls',
                'coordination_messages', 'tokens', 'known_tokens', 'token_usage_complete', 'actual_usd',
                'peak_harness_and_child_rss_bytes', 'error')})
            row.update(all_final_checks_passed=bool(checks) and all(v.get('passed') for v in checks.values()),
                final_cases=sum(v.get('cases', 0) for v in checks.values()),
                final_passed_cases=sum(v.get('passed_cases', 0) for v in checks.values()))
            row.update(result.get('counters', {}))
            verified.append(result)
            grouped[result['condition']].append(row)
        events_path = attempt / 'trajectory.jsonl'
        if events_path.exists():
            events = [json.loads(line) for line in events_path.read_text(encoding='utf-8').splitlines() if line]
            row['protocol_errors'] = sum(e['event'] == 'protocol_error' for e in events)
            for i, event in enumerate(events):
                if event['event'] not in {'model_response', 'native_failure_accounting'}:
                    continue
                usage = event.get('usage') or event
                request = next((e for e in reversed(events[:i]) if e['event'] == 'model_request'), {})
                calls.append({'cell_id': cell['cell_id'], 'task_id': cell['task_id'], 'event': event['event'],
                    'role': event.get('role'), 'model_id': event.get('model_id'),
                    'transcript_utf8_bytes': sum(len(m['content'].encode()) for m in request.get('messages', [])),
                    **{k: usage.get(k) for k in ('input_tokens', 'output_tokens', 'cache_tokens', 'seconds',
                        'native_turns', 'native_input_tokens', 'native_service_seconds', 'native_turn_seconds',
                        'transport', 'requested_model', 'effort')}})
                native_failures += event['event'] == 'native_failure_accounting'
        trials.append(row)
    if not snapshot and len(verified) != state.get('attempted', 0):
        raise ValueError('Final state/result count mismatch')
    usage_rows = [{'model_id': mid, **usage} for mid, usage in account_usage.items()]
    totals = {k: sum(v.get(k, 0) for v in account_usage.values())
              for k in ('requests', 'known_tokens', 'conservative_charge', 'unknown_calls')}
    conditions = []
    for name, rows in sorted(grouped.items()):
        conditions.append({'condition': name, 'observed': len(rows),
            'successful_workflows': sum(bool(r['success']) for r in rows),
            'correct_saved_candidates': sum(r['all_final_checks_passed'] for r in rows),
            'median_elapsed_seconds': statistics.median(r['elapsed_seconds'] for r in rows),
            'known_tokens': sum(r.get('known_tokens') or 0 for r in rows),
            'protocol_errors': sum(r.get('protocol_errors', 0) for r in rows)})
    repetitions = []
    for repeat in sorted({t['repeat'] for t in trials}):
        planned = [t for t in trials if t['repeat'] == repeat]
        observed = [t for t in planned if t['delivery'] == 'result-available']
        repetitions.append({'repeat': repeat, 'planned': len(planned), 'observed': len(observed),
            'coverage_complete': len(planned) == len(observed),
            'workflow_passes': sum(bool(t.get('success')) for t in observed),
            'correct_saved_candidates': sum(bool(t.get('all_final_checks_passed')) for t in observed)})
    summary = {'data_role': document['data_role'], 'provisional': snapshot, 'source_hash': document['source_hash'],
        'suite_hash': document['suite_hash'], 'plan_hash': document['plan_hash'],
        'planned': len(trials), 'result_available': len(verified), 'skipped': len(skipped),
        'unattempted': sum(t['delivery'] == 'unattempted' for t in trials),
        'started_without_result': sum(t['delivery'] == 'started-no-result' for t in trials),
        'successful_workflows': sum(bool(r['success']) for r in verified),
        'correct_saved_candidates': sum(bool(r['checks']) and all(v.get('passed') for v in r['checks'].values()) for r in verified),
        'final_cases': sum(t.get('final_cases', 0) for t in trials),
        'final_passed_cases': sum(t.get('final_passed_cases', 0) for t in trials),
        'native_failure_records_with_known_usage': native_failures, 'usage_totals': totals,
        'actual_total_usage_known': not accounting_uncertain and totals['unknown_calls'] == 0,
        'actual_token_cap_compliance': totals['conservative_charge'] <= document['max_tokens']
            if not accounting_uncertain and totals['unknown_calls'] == 0 else None,
        'state_accounting_matches_ledgers': account_usage == state.get('usage_by_model'),
        'retired_models': state.get('retired_models', {}), 'conditions': conditions,
        'guarded_model_failures': state.get('guarded_model_failures', []),
        'harness_readiness': document.get('harness_readiness'),
        'repeat_coverage': repetitions,
        'dollar_cost': None, 'dollar_cost_note': 'Subscription usage only; API list prices are not actual subscription spend.',
        'started_at': state.get('started_at'), 'finished_at': state.get('finished_at'),
        'fatal': state.get('fatal'), 'baseline_gate': state.get('baseline_gate'),
        'limits': document['limits'], 'models': document['models'],
        'interpretation': 'Mutable-alias native-CLI pilot. Per-call input can aggregate internal formatting turns; not peak single-turn context.'}
    csv_file(root / 'per-trial.csv', trials)
    csv_file(root / 'per-model.csv', usage_rows)
    csv_file(root / 'calls.csv', calls)
    write_json(root / 'summary.json', summary)
    lines = ['# Coding collection results', '',
        f"Role: **{document['data_role']}**. Provisional: **{snapshot}**.", '',
        f"{len(verified)}/{len(trials)} workflows have results; {summary['successful_workflows']} completed successfully; "
        f"{summary['correct_saved_candidates']} saved candidates passed every final check.", '',
        f"Final case checks: {summary['final_passed_cases']}/{summary['final_cases']}. "
        f"Skipped: {len(skipped)}; unattempted: {summary['unattempted']}; started without result: {summary['started_without_result']}.", '',
        f"Known tokens: {totals['known_tokens']:,}; conservative charge: {totals['conservative_charge']:,}; "
        f"uncounted calls: {totals['unknown_calls']}; external requests: {totals['requests']}.", '',
        '| Condition | Observed | Workflow passes | Correct candidates | Median seconds | Protocol errors |',
        '| --- | ---: | ---: | ---: | ---: | ---: |']
    lines += [f"| {v['condition']} | {v['observed']} | {v['successful_workflows']} | {v['correct_saved_candidates']} | "
              f"{v['median_elapsed_seconds']:.1f} | {v['protocol_errors']} |" for v in conditions]
    lines += ['', 'A workflow pass requires completion and all final checks; a correct saved candidate can still have a capped/interrupted workflow.', '',
        'These finite, partially covered, mutable-alias native-CLI experiments do not establish model rankings. '
        'Native formatting overhead is counted. Per-call input totals can cover multiple internal turns. '
        'Unknown delivery remains unknown, with its reservation retained; no automatic replay occurs. '
        'Subscription cost is not attributable in dollars, and API list prices are not reported as actual spend.', '',
        'Repeat coverage: ' + '; '.join(f"r{r['repeat']}: {r['observed']}/{r['planned']}" for r in repetitions) + '. '
        'Only a fully delivered repeat provides balanced task/condition coverage; later partial repeats remain descriptive.', '',
        '[Trial data](per-trial.csv) · [Account usage](per-model.csv) · [Call/context data](calls.csv) · '
        '[Machine-readable summary](summary.json) · [Frozen plan](plan.json)', '']
    (root / 'review.md').write_text('\n'.join(lines), encoding='utf-8')
    public = [root / n for n in ['plan.json', 'state.json', 'completion.json', 'results.json',
                                'summary.json', 'per-trial.csv', 'per-model.csv', 'calls.csv', 'review.md']]
    public += list(root.glob('cells/*/batch/attempts/*/result.json'))
    write_json(root / 'public-artifacts.json', {str(p.relative_to(root)).replace('\\', '/'):
        hashlib.sha256(p.read_bytes()).hexdigest() for p in public if p.exists()})
    return summary


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('root')
    parser.add_argument('--snapshot', action='store_true')
    args = parser.parse_args()
    print(json.dumps(export(args.root, args.snapshot), indent=2))
