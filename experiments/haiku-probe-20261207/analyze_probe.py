"""Per-call summary of the exploratory Haiku output-budget probe (README.md). Read-only, stdlib only.

    analyze_probe.py CAMPAIGN [CAMPAIGN ...]  ->  prints a table and writes <CAMPAIGN>-summary.json beside each folder

For every workflow: plan and code calls with status, seconds, output tokens (terminal usage, or the CLI's
own result usage when the harness recorded none), responses per call, how many of them hit the output
ceiling ("Output token limit hit" continuations), the CLI's largest per-response thinking-token estimate, whether any
thinking block was returned, pass/fail and partial credit (mean fraction of private cases passed).
"""
import csv
import json
import sqlite3
import sys
from pathlib import Path


def native_details(folder):
    files = sorted(Path(folder).glob('cli/*/native.json'), key=lambda p: p.stat().st_mtime)
    if not files:
        return {}
    native = json.loads(files[-1].read_text(encoding='utf-8'))
    out = {'responses': 0, 'ceiling_hits': 0, 'thinking_estimate': 0, 'thinking_blocks': 0,
           'cli_output_tokens': None, 'cli_seconds': None, 'cli_error': None, 'stdout_bytes': len(native['stdout'])}
    for line in native['stdout'].splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        kind = event.get('type')
        if kind == 'assistant':
            out['responses'] += 1
            out['thinking_blocks'] += sum(c.get('type') == 'thinking' for c in event['message'].get('content', []))
        elif kind == 'user':
            text = json.dumps(event.get('message', {}))
            out['ceiling_hits'] += 'Output token limit hit' in text
        elif kind == 'system' and event.get('subtype') == 'thinking_tokens':
            out['thinking_estimate'] = max(out['thinking_estimate'], event.get('estimated_tokens') or 0)
        elif kind == 'result':
            out['cli_output_tokens'] = (event.get('usage') or {}).get('output_tokens')
            out['cli_seconds'] = (event.get('duration_ms') or 0) / 1000
            if event.get('is_error'):
                out['cli_error'] = str(event.get('result') or event.get('subtype'))[:160]
    return out


def summarize(campaign):
    campaign = Path(campaign)
    plan = json.loads((campaign / 'plan.json').read_text(encoding='utf-8'))
    with open(campaign / 'trials.csv', newline='', encoding='utf-8') as handle:
        trials = {t['id']: t for t in csv.DictReader(handle)}
    db = sqlite3.connect(f"file:{Path(plan['database']).as_posix()}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    try:
        attempts = [dict(r) for r in db.execute('SELECT * FROM attempts ORDER BY started')]
        jobs = {r['id']: json.loads(r['result'] or '{}') for r in db.execute('SELECT id, result FROM jobs')}
    finally:
        db.close()
    calls = {}
    if (campaign / 'calls.csv').exists():
        with open(campaign / 'calls.csv', newline='', encoding='utf-8') as handle:
            calls = {c['id']: c for c in csv.DictReader(handle)}
    rows = []
    for job_id, trial in sorted(trials.items()):
        checks = {g: v for g, v in (jobs.get(job_id, {}).get('checks') or {}).items() if g != 'public'}
        fractions = [v['passed_cases'] / v['cases'] for v in checks.values() if v.get('cases')]
        row = {'job': job_id, 'task': trial['task'], 'thinking': plan.get('thinking', 'default'),
               'state': trial['state'], 'success': trial['success'], 'status': trial['status'],
               'failure_kind': trial['failure_kind'], 'partial_credit': (sum(fractions) / len(fractions)
                                                                         if fractions else None),
               'groups_graded': len(fractions), 'calls': []}
        for attempt in (a for a in attempts if a['job'] == job_id):
            call = calls.get(attempt['id'], {})
            result = json.loads(attempt['result'] or '{}')
            reply = result.get('reply') or {}
            row['calls'].append({'stage': attempt['stage'], 'status': result.get('status'),
                                 'error_kind': result.get('error_kind'), 'seconds': call.get('seconds'),
                                 'known_tokens': call.get('known_tokens'),
                                 'output_tokens': reply.get('output_tokens'),
                                 'input_tokens': reply.get('input_tokens'), **native_details(attempt['folder'])})
        rows.append(row)
    return {'campaign': campaign.name, 'plan_hash': plan['plan_hash'], 'source_hash': plan['source_hash'],
            'output': plan['output'], 'thinking': plan.get('thinking', 'default'), 'workflows': rows}


def main():
    for folder in sys.argv[1:]:
        summary = summarize(folder)
        target = Path(folder).parent / f"{Path(folder).name}-summary.json"
        target.write_text(json.dumps(summary, indent=2), encoding='utf-8')
        print(f"== {summary['campaign']} (thinking {summary['thinking']}, output {summary['output']})")
        for row in summary['workflows']:
            print(f"{row['task']}: success={row['success']} status={row['status']} failure={row['failure_kind']} "
                  f"partial={row['partial_credit']}")
            for c in row['calls']:
                print(f"   {c['stage']}: {c['status']}/{c['error_kind']} {c['seconds']}s out={c['output_tokens']} "
                      f"cli_out={c.get('cli_output_tokens')} known={c['known_tokens']} responses={c.get('responses')} "
                      f"ceiling_hits={c.get('ceiling_hits')} thinking_est={c.get('thinking_estimate')} "
                      f"thinking_blocks={c.get('thinking_blocks')}")
        print('wrote', target)


if __name__ == '__main__':
    main()
