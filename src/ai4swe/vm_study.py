"""Small two-phase coding diagnostic using VM clients and the existing WASI grader.

Solo: draft then self-review. Pair: worker drafts, fixed leader reviews.
Both receive two native responses and the same public packet; private feedback
is never returned to models. This is a new cohort, not the iterative study.
"""
from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import json
import os
import time
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

from . import subscriptions, vm_clients
from .engine import now, source_hash
from .environments import Environment
from .isolation import memory_canary
from .providers import Provider, ProviderError
from .safety import PERMIT_ENV, SafetyError
from .sandbox import readiness
from .schema import digest, write_json
from .tasks import TASKS
from .vm import active, home

ROWS = [
    ('reason-portfolio', 'haiku-low', 'haiku-low'),
    ('reason-route', 'terra-low', 'terra-low'),
    ('reason-ledger', 'haiku-low', 'haiku-low'),
    ('reason-packages', 'haiku-low', 'haiku-low'),
    ('reason-portfolio', 'terra-low', 'terra-low'),
    ('reason-portfolio', 'terra-low', 'haiku-low'),
    ('reason-portfolio', 'haiku-low', 'terra-low'),
]
SYSTEM = ('You implement a Python function for an isolated coding diagnostic. No native tools. '
          'Return exactly a JSON object with keys code (complete solution.py source) and summary. '
          'Use only the standard library. No Markdown fences, no other files. Think carefully about all constraints.')


def grade(task, folder, code):
    if not isinstance(code, str) or len(code.encode()) > 100000:
        raise ValueError('Candidate must be source text <=100 KB')
    environment = Environment(task, folder)
    environment.prepare()
    environment.act('files.write', {'path': 'solution.py', 'content': code})
    checks = environment.verify(timeout=75)
    return {'success': bool(checks) and all(v.get('passed') for v in checks.values()), 'checks': checks}


def diagnostic_carry(prior, models):
    """One explicit continuation after a fully saved, known Claude policy failure.

    Never resubmit that task or overwrite its failed ledger. Retain its entire
    conservative charge and existing fresh-session probe evidence. Arbitrary
    transport failures, missing usage, another VM or chained recovery are barred.
    """
    prior = Path(prior).resolve()
    plan = json.loads((prior / 'plan.json').read_text())
    permit = json.loads((prior / 'permit.json').read_text())
    completion = json.loads((prior / 'completion.json').read_text())
    ledger = json.loads((prior / 'ledger.json').read_text())
    if (plan.get('protocol') != 'vm-two-phase-coding-v1' or plan.get('ancestor')
            or permit.get('revoked') is not True or permit.get('armed') is not False
            or completion.get('fatal') != 'ProviderError: Claude attempted extra native turns/tools; calibration stopped'
            or ledger['requests'] != 5 or ledger.get('in_flight')
            or (prior / 'continuation.json').exists()):
        raise SafetyError('This diagnostic cannot be continued')
    if any(plan['models'].get(n) != asdict(m) for n, m in models.items()):
        raise SafetyError('Ancestor model configuration changed')
    if any(i.get('vm_session') != Path(active(home())['run']).name for i in permit['cli_identities'].values()):
        raise SafetyError('Ancestor account VM changed')
    files = sorted((prior / 'cli').glob('*/native.json'))
    if len(files) != 5:
        raise SafetyError('Incomplete native delivery evidence')
    known, counts, policy_failures = 0, {}, 0
    hashes = {}
    for path in files:
        data = json.loads(path.read_text())
        model_id = path.parent.name.rsplit('-', 1)[0]
        model = models[model_id]
        counts[model_id] = counts.get(model_id, 0) + 1
        hashes[str(path.relative_to(prior))] = hashlib.sha256(path.read_bytes()).hexdigest()
        if data['exit_code'] != 0:
            raise SafetyError('Ancestor delivery failed')
        try:
            reply = subscriptions.parse_reply(model.provider, data['stdout'], model.model, model.effort, strict=True)
            tokens = [reply.input_tokens, reply.output_tokens]
        except ProviderError:
            native = json.loads(data['stdout'])
            usage = native.get('usage') or {}
            if (model_id != 'haiku-low' or native.get('num_turns') != 2
                    or native.get('subtype') != 'success' or native.get('is_error') is not False
                    or native.get('permission_denials') != [] or native.get('terminal_reason') != 'completed'
                    or native.get('subagent_stats', {}).get('spawned') != 0
                    or set(native.get('modelUsage', {})) != {model.model}
                    or any((usage.get('server_tool_use') or {}).values())):
                raise SafetyError('Unknown or tool-bearing ancestor response') from None
            tokens = [usage.get(k) for k in ['input_tokens', 'cache_creation_input_tokens',
                                            'cache_read_input_tokens', 'output_tokens']]
            policy_failures += 1
        if any(type(v) is not int or v < 0 for v in tokens):
            raise SafetyError('Ancestor native usage is unknown')
        known += sum(tokens)
    if counts != {'haiku-low': 3, 'terra-low': 2} or policy_failures != 1:
        raise SafetyError('Unexpected ancestor call set')
    for name in models:
        a = json.loads((prior / (name + '-isolation-a.json')).read_text())
        b = json.loads((prior / (name + '-isolation-b.json')).read_text())
        nonce = json.loads(a['text'])
        if (nonce.get('type') != 'done' or not nonce.get('summary', '').startswith('canary-')
                or json.loads(b['text']) != {'type': 'done', 'summary': 'unavailable'}):
            raise SafetyError('Ancestor fresh-session probes did not pass')
    conservative = max(known, ledger['tokens'] + ledger['reserved_tokens'])
    carried = copy.deepcopy(ledger)
    carried.update(unknown_usage=False, in_flight=False, tokens=conservative,
                   inherited_known_tokens=known, inherited_budget_tokens=conservative)
    evidence = {'directory': str(prior), 'known_tokens': known, 'conservative_charge': conservative,
                'requests': 5, 'native_sha256': hashes, 'memory_probes_reused': True,
                'recovery': 'full native usage recovered offline; two-turn response remains disqualified; no replay'}
    return carried, evidence, datetime.fromisoformat(permit['not_after'])


def run(output, continue_after=None):
    root = Path(output).resolve()
    if root.exists():
        raise ValueError('Use a fresh cohort; no resumed or silently retried model delivery')
    root.mkdir(parents=True)
    os.environ[vm_clients.VM_ENV] = Path(active(home())['run']).name
    os.environ[vm_clients.QUOTA_ENV] = '95'  # User authorized remaining included usage; retain 5%.
    vm_clients.deploy()
    models = {m.id: m for m in subscriptions.reasoning_models(names=('terra', 'haiku'), efforts=('low',))}
    identities, blocked = {}, {}
    for name, model in models.items():
        try:
            identities[name] = vm_clients.identity(model)
        except (ProviderError, ValueError, OSError) as exc:
            blocked[name] = str(exc)
    started = datetime.now(UTC)
    deadline = min(started + timedelta(minutes=45), datetime.fromtimestamp(active(home())['deadline_epoch'] - 120, UTC))
    ledger = {'requests': 0, 'tokens': 0, 'unknown_usage': False, 'in_flight': False}
    ancestor = None
    rows = ROWS
    if continue_after:
        ledger, ancestor, old_deadline = diagnostic_carry(continue_after, models)
        deadline = min(deadline, old_deadline)
        rows = ROWS[1:]  # Never repeat the already delivered first draft.
        with (Path(continue_after) / 'continuation.json').open('x', encoding='utf-8') as handle:
            json.dump({'output': str(root), 'created_at': now()}, handle)
    permit = {'profile': subscriptions.REASONING_PROFILE, 'isolation_profile': 'stateless-cli-v1',
              'billing': 'subscription-only', 'armed': True, 'revoked': False,
              'not_before': started.isoformat(), 'not_after': deadline.isoformat(),
              'allowed_models': [digest(asdict(m)) for m in models.values()], 'cli_identities': identities,
              'source_hash': source_hash(), 'sandbox_hash': digest(readiness(full=False)),
              'max_requests': 18, 'max_tokens': 250000, 'codex_quota_ceiling': 95,
              'max_requests_by_model': {'terra-low': 8, 'haiku-low': 10},
              'ledger': str(root / 'ledger.json'), 'cli_runs': str(root / 'cli'), 'stop_file': str(root / 'STOP')}
    plan = {'created_at': now(), 'protocol': 'vm-two-phase-coding-v1', 'rows': rows, 'ancestor': ancestor,
            'models': {n: asdict(m) for n, m in models.items()}, 'permit': permit,
            'public_tasks': {t: {'goal': TASKS[t].goal, 'public_cases': TASKS[t].public_cases} for t, _, _ in ROWS},
            'limitations': 'n=1 sparse sample, solo self-review versus worker-draft/leader-review; not the iterative study'}
    write_json(root / 'plan.json', plan)
    write_json(root / 'ledger.json', ledger)
    write_json(root / 'permit.json', permit)
    os.environ[PERMIT_ENV] = str(root / 'permit.json')
    results = []
    fatal = None
    try:
        for name in ('haiku-low', 'terra-low'):
            if name in blocked or ancestor:
                continue
            memory_canary(models[name], Provider(models[name]), root)
            print(json.dumps({'event': 'memory_probe_passed', 'model': name}), flush=True)
        for index, (task_id, leader, worker) in enumerate(rows):
            if datetime.now(UTC) >= deadline or (root / 'STOP').exists():
                break
            if leader in blocked or worker in blocked:
                results.append({'index': index, 'task': task_id, 'leader': leader, 'worker': worker,
                                'status': 'blocked', 'success': False, 'reason': blocked})
                continue
            trial = root / 'trials' / f'{index:02d}-{task_id}-{leader}-{worker}'
            trial.mkdir(parents=True)
            task = TASKS[task_id]
            packet = json.dumps({'goal': task.goal, 'starter': task.files['solution.py'], 'public_cases': task.public_cases})
            clock = time.monotonic()
            replies, grades = [], []
            try:
                for phase, actor in [('draft', worker), ('review', leader)]:
                    # Native metadata admission occurs before the inference ledger is charged.
                    vm_clients.identity(models[actor])
                    content = packet + ('\nReview this draft against the full contract; correct it and return full JSON.\n'
                                        + replies[0]['text'] if phase == 'review' else '\nImplement the exact contract.')
                    remaining = min(180, (deadline - datetime.now(UTC)).total_seconds())
                    if remaining <= 0:
                        raise SafetyError('Fixed deadline reached')
                    reply = Provider(models[actor]).complete([{'role': 'system', 'content': SYSTEM},
                                                             {'role': 'user', 'content': content}], 8192, remaining, 680)
                    replies.append(asdict(reply))
                    write_json(trial / (phase + '-reply.json'), asdict(reply))
                    candidate = json.loads(reply.text)
                    outcome = grade(task, trial / phase, candidate['code'])
                    grades.append(outcome)
                    write_json(trial / (phase + '-checks.json'), outcome)
                record = {'index': index, 'task': task_id, 'leader': leader, 'worker': worker,
                          'status': 'complete', 'success': grades[-1]['success'],
                          'draft_success': grades[0]['success'], 'seconds': time.monotonic() - clock,
                          'input_tokens': sum(r['input_tokens'] or 0 for r in replies),
                          'output_tokens': sum(r['output_tokens'] or 0 for r in replies),
                          'cache_tokens': sum(r['cache_tokens'] or 0 for r in replies)}
            except (ProviderError, SafetyError, ValueError, KeyError, OSError) as exc:
                record = {'index': index, 'task': task_id, 'leader': leader, 'worker': worker,
                          'status': 'failed', 'success': False, 'reason': str(exc), 'seconds': time.monotonic() - clock,
                          'completed_responses': len(replies),
                          'input_tokens': sum(r['input_tokens'] or 0 for r in replies),
                          'output_tokens': sum(r['output_tokens'] or 0 for r in replies),
                          'cache_tokens': sum(r['cache_tokens'] or 0 for r in replies)}
                ledger = json.loads((root / 'ledger.json').read_text())
                if ledger['unknown_usage'] or ledger.get('in_flight'):
                    results.append(record)
                    write_json(trial / 'result.json', record)
                    raise
            results.append(record)
            write_json(trial / 'result.json', record)
            write_json(root / 'results.json', results)
            print(json.dumps({'event': 'trial', **record}), flush=True)
    except BaseException as exc:
        fatal = f'{type(exc).__name__}: {exc}'
    finally:
        write_json(root / 'permit.json', {**permit, 'armed': False, 'revoked': True})
        ledger = json.loads((root / 'ledger.json').read_text())
        write_json(root / 'results.json', results)
        write_json(root / 'completion.json', {'finished_at': now(), 'results': len(results),
                                             'successes': sum(r['success'] for r in results), 'blocked': blocked,
                                             'fatal': fatal, 'ledger': ledger, 'permits_revoked': True,
                                             'actual_billed_usd': None, 'billing': 'included subscription; no API route'})
        if results:
            fields = sorted(set().union(*(r.keys() for r in results)))
            with (root / 'results.csv').open('w', newline='', encoding='utf-8') as handle:
                writer = csv.DictWriter(handle, fieldnames=fields)
                writer.writeheader()
                writer.writerows(results)
        os.environ.pop(PERMIT_ENV, None)
    print((root / 'completion.json').read_text(), flush=True)
    if fatal:
        raise SystemExit(1)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    parser.add_argument('--continue-after', help='One saved, offline-accounted Claude diagnostic; never retries its cell')
    args = parser.parse_args()
    run(args.output, args.continue_after)
