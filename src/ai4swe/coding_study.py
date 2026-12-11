"""Frozen prospective coding collection, with independent account budgets and quarantine."""
from __future__ import annotations

import ast
import json
import os
import random
from contextlib import contextmanager
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import psutil

from . import coding_protocol, engine, subscriptions, vm, vm_clients
from .analysis import report
from .isolation import memory_canary
from .providers import Provider
from .safety import PERMIT_ENV, SafetyError, abandon_inflight
from .sandbox import readiness
from .schema import Batch, Limits, canonical, digest, plan, write_json
from .tasks import suite_hash

VERSION = 'prospective-coding-study-v2'
NAMES = ('luna', 'haiku', 'hydrogen')
LIMITS = Limits(seconds=1200, verification_seconds=90, tokens=500000, turns=40,
                tool_calls=32, output_tokens=6144)
RESERVE = (131072 + LIMITS.output_tokens + 32768) * 3


def protocol_fingerprint(base=None):
    """Model-facing code/permits remain identical across reviewed coordinator-only fixes."""
    base = Path(base) if base else Path(__file__).parent
    files = {str(p.relative_to(base)): p.read_bytes().hex() for p in sorted(base.rglob('*'))
             if p.is_file() and '__pycache__' not in p.parts and p.suffix in {'.py', '.ps1', '.swift', '.sh'}
             and p.name not in {'coding_study.py', 'cli.py'}}
    tree = ast.parse((base / 'coding_study.py').read_text(encoding='utf-8'))
    selected = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in {'models', 'scope', 'probe', 'bind_account'}:
            selected.append(ast.dump(node, include_attributes=False))
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in {'VERSION', 'NAMES', 'LIMITS', 'RESERVE'} for t in node.targets):
            selected.append(ast.dump(node, include_attributes=False))
    return digest({'files': files, 'invocation_and_limits': selected})


def runtime_config(identity):
    return {k: identity[k] for k in ('provider', 'requested_model', 'effort', 'executable_sha256', 'cli_version', 'worker_sha256')}


def safely_blocked_test_call(folder, mid):
    """Only the observed nonexistent code.test call, with complete usage and no executable tool."""
    try:
        from . import subscriptions
        files = sorted((Path(folder) / 'cli').glob(mid + '-*/native.json'), key=lambda p: p.stat().st_mtime)
        data = json.loads(files[-1].read_text())
        request = json.loads((files[-1].parent / 'request.json').read_text())['identity']
        if request['provider'] != 'claude-subscription' or data['exit_code'] == 0:
            return False
        if subscriptions.terminal_usage(request['provider'], data['stdout'], request['requested_model'], request['effort']) is None:
            return False
        events = [json.loads(line) for line in data['stdout'].splitlines() if line]
        starts = [e for e in events if e.get('type') == 'system' and e.get('subtype') == 'init']
        if len(starts) != 1 or starts[0].get('tools') != ['StructuredOutput'] or starts[0].get('mcp_servers'):
            return False
        if events[-1].get('type') != 'result' or events[-1].get('subtype') != 'error_max_turns':
            return False
        calls, replies = [], []
        for event in events:
            if event.get('type') not in {'assistant', 'user'}:
                if event.get('type') not in {'system', 'result', 'rate_limit_event'}:
                    return False
                continue
            for block in event.get('message', {}).get('content', []):
                if block.get('type') == 'tool_use':
                    calls.append(block)
                elif block.get('type') == 'tool_result':
                    replies.append(block)
                elif block.get('type') not in {'text', 'thinking', 'redacted_thinking'}:
                    return False
        return (len(calls) == len(replies) == 1 and calls[0].get('name') == 'code.test'
            and calls[0].get('input') == {} and replies[0].get('tool_use_id') == calls[0].get('id')
            and replies[0].get('content') == '<tool_use_error>Error: No such tool available: code.test</tool_use_error>')
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError):
        return False


def assess_baseline(baseline, admission):
    """Assess the harness, preserving model failures and the original strict calibration gate."""
    root = Path(baseline).resolve()
    proof = json.loads((root / 'completion.json').read_text())
    probe_proof = json.loads((Path(admission) / 'probe-summary.json').read_text())
    if proof.get('phase') != 'finished' or proof.get('fatal') or not probe_proof.get('passed'):
        raise SafetyError('Completed, accounted calibration and passed live admission are required')
    snapshots = sorted(root.glob('cells/*/batch/protocol/source/ai4swe'))
    if not snapshots or probe_proof['source_hash'] != proof['source_hash']:
        raise SafetyError('Admission and calibration source evidence do not match')
    source = snapshots[0]
    original = digest({str(p.relative_to(source)): p.read_bytes().hex() for p in sorted(source.rglob('*'))
                       if p.is_file() and '__pycache__' not in p.parts and p.suffix in {'.py', '.ps1', '.swift', '.sh'}})
    if original != proof['source_hash'] or protocol_fingerprint(source) != protocol_fingerprint():
        raise SafetyError('Model-facing protocol/limits changed; new live calibration is required')
    current = Path(__file__).parent
    changed = [str(p.relative_to(source)) for p in source.rglob('*') if p.is_file()
               and p.read_bytes() != (current / p.relative_to(source)).read_bytes()]
    if set(changed) - {'coding_study.py', 'cli.py'}:
        raise SafetyError('Only reviewed coordinator/CLI changes can reuse the calibration')
    runtimes, completed, blocked = {}, 0, []
    for folder in sorted(root.glob('cells/*')):
        ledger_path = folder / 'ledger.json'
        if not ledger_path.exists():
            raise SafetyError('Calibration cell lacks accounting')
        ledger = json.loads(ledger_path.read_text())
        permit = json.loads((folder / 'permit.json').read_text())
        if ledger.get('unknown_usage') or ledger.get('in_flight') or permit.get('armed') or not permit.get('revoked'):
            raise SafetyError('Uncertain usage or an active calibration permit blocks measurement')
        for mid, identity in json.loads((folder / 'admission.json').read_text()).items():
            config = runtime_config(identity)
            if mid in runtimes and runtimes[mid] != config:
                raise SafetyError('Native runtime changed inside calibration')
            runtimes[mid] = config
        result_path = next(folder.glob('batch/attempts/*/result.json'), None)
        if not result_path:
            raise SafetyError('Calibration cell has no durable outcome')
        result = json.loads(result_path.read_text())
        events = [json.loads(line) for line in (result_path.parent / 'trajectory.jsonl').read_text().splitlines()]
        if result['status'] == 'completed':
            if not any(e['event'] == 'tool_request' and e.get('name') == 'code.test' for e in events):
                raise SafetyError('A completed calibration did not test its candidate')
            completed += 1
        elif result['status'] == 'error' and safely_blocked_test_call(folder, ledger.get('in_flight_model', '')):
            blocked.append(folder.name)
        else:
            raise SafetyError('Unreviewed calibration failure blocks measurement')
    if completed < 2 or set(runtimes) != {m.id for m in models()}:
        raise SafetyError('Insufficient real adapter/role coverage')
    value = {'passed': True, 'source_hash': engine.source_hash(), 'protocol_fingerprint': protocol_fingerprint(),
        'calibration_source_hash': proof['source_hash'], 'completion_sha256': digest(proof),
        'admission_sha256': digest(probe_proof), 'completed_workflows': completed,
        'safely_blocked_model_failures': blocked, 'changed_coordinator_files': changed,
        'frozen_cli_configs': runtimes, 'original_strict_gate': proof.get('baseline_gate'),
        'criterion': 'Known model failures are outcomes; isolation, accounting and the unchanged model-facing protocol establish harness readiness.'}
    write_json(root / 'harness-readiness.json', value)
    return value


def models():
    return tuple(replace(m, context=131072) for m in subscriptions.reasoning_models(NAMES, ('medium',)))


def deadline(value=None):
    clock = datetime.now(UTC)
    end = datetime.fromisoformat(value) if value else datetime(clock.year, clock.month, clock.day, 16, tzinfo=UTC)
    if end.tzinfo is None or not clock < end <= clock + timedelta(hours=8):
        raise ValueError('Study deadline must be aware, future and within eight hours')
    return end


def bind_account():
    state = vm.active(vm.home())
    if not state or not state.get('running') or state['mode'] != 'login':
        raise SafetyError('Start the restricted account VM before study admission')
    os.environ[vm_clients.VM_ENV] = Path(state['run']).name
    os.environ[vm_clients.QUOTA_ENV] = '80'
    vm_clients.deploy()
    return state


@contextmanager
def scope(root, variants, end, requests, tokens, model_caps=None):
    root = Path(root).resolve()
    root.mkdir(parents=True, exist_ok=False)
    state = bind_account()
    identities = {m.id: vm_clients.identity(m) for m in variants}
    end = min(end, datetime.fromtimestamp(state['deadline_epoch'] - 60, UTC))
    permit = {'profile': subscriptions.REASONING_PROFILE, 'isolation_profile': 'stateless-cli-v1',
        'billing': 'subscription-only', 'armed': True, 'revoked': False,
        'not_before': datetime.now(UTC).isoformat(), 'not_after': end.isoformat(),
        'source_hash': engine.source_hash(), 'sandbox_hash': digest(readiness(full=False)),
        'allowed_models': [digest(asdict(m)) for m in variants], 'cli_identities': identities,
        'ledger': str(root / 'ledger.json'), 'cli_runs': str(root / 'cli'),
        'stop_file': str(root / 'STOP'), 'max_requests': requests, 'max_tokens': tokens,
        'codex_quota_ceiling': 80, 'native_call_seconds': 240, 'native_overhead_tokens': 32768,
        'native_max_turns': 3,
        'max_requests_by_model': {m.id: requests for m in variants},
        'max_tokens_by_model': model_caps or {m.id: tokens for m in variants},
        'controller_owner': {'pid': os.getpid(), 'created': psutil.Process().create_time()}}
    write_json(root / 'admission.json', identities)
    write_json(root / 'ledger.json', {'requests': 0, 'tokens': 0, 'unknown_usage': False, 'in_flight': False})
    write_json(root / 'permit.json', permit)
    os.environ[PERMIT_ENV] = str(root / 'permit.json')
    failure = None
    try:
        yield permit
    except BaseException as exc:
        failure = f'{type(exc).__name__}: {exc}'
        raise
    finally:
        write_json(root / 'permit.json', {**permit, 'armed': False, 'revoked': True})
        os.environ.pop(PERMIT_ENV, None)
        ledger = abandon_inflight(root / 'ledger.json')
        write_json(root / 'scope-completion.json', {'fatal': failure, 'finished_at': engine.now(),
            'permit_revoked': True, 'ledger': ledger})


def probe(output):
    root = Path(output).resolve()
    outcomes, fatal = {}, None
    try:
        with scope(root, models(), datetime.now(UTC) + timedelta(minutes=30), 24, 1500000):
            for model in models():
                memory = memory_canary(model, Provider(model), root)
                write_json(root / (model.id + '-memory-probe.json'), memory)
                role_checks = {}
                for role, action in [('leader', 'delegate'), ('worker', 'report')]:
                    messages = [{'role': 'system', 'content': coding_protocol.prompt(role),
                                 'response_schema': coding_protocol.schema(role, initial=role == 'leader')},
                                {'role': 'user', 'content': 'Controlled protocol probe, no task actions. '
                                 + canonical({'action': action, 'path': '', 'text': 'ready'})
                                 + ' Return exactly that object.'}]
                    reply = Provider(model).complete(messages, 512, 240, 680)
                    decoded = coding_protocol.decode(reply.text, role)
                    passed = decoded == ({'type': 'delegate', 'instruction': 'ready'} if role == 'leader'
                                         else {'type': 'report', 'summary': 'ready'})
                    write_json(root / f'{model.id}-{role}-probe.json', {'passed': passed, 'reply': asdict(reply)})
                    if not passed:
                        raise SafetyError('Native role/schema probe did not match the expected action')
                    role_checks[role] = True
                outcomes[model.id] = {'memory': memory['passed'], **role_checks}
    except Exception as exc:
        fatal = f'{type(exc).__name__}: {exc}'
    value = {'source_hash': engine.source_hash(), 'models': [asdict(m) for m in models()],
             'outcomes': outcomes, 'passed': fatal is None and len(outcomes) == 3, 'fatal': fatal}
    write_json(root / 'probe-summary.json', value)
    return value


def make_rows(repeats=3, measurement=True):
    variants = models()
    conditions = [(None, m.id) for m in variants]
    conditions += [(a.id, b.id) for a in variants for b in variants if a.id != b.id]
    tasks = [prefix + name for prefix in [('measure-' if measurement else 'reason-')]
             for name in ('portfolio', 'route', 'ledger', 'packages')]
    rng, rows = random.Random(261124811), []
    for repeat in range(1, repeats + 1):
        for round_number in range(4):
            order = list(range(len(conditions)))
            rng.shuffle(order)
            for index in order:
                leader, worker = conditions[index]
                condition = f'{leader}-leads-{worker}' if leader else 'solo-' + worker
                task = tasks[(round_number + index) % 4]
                rows.append({'task_id': task, 'repeat': repeat, 'leader': leader, 'worker': worker,
                             'condition': condition, 'cell_id': f'{len(rows):04d}-{task}-{condition}-r{repeat}'})
    return rows


def prepare(output, baseline, repeats=3, end=None):
    root = Path(output).resolve()
    if root.exists() or type(repeats) is not int or not 1 <= repeats <= 5:
        raise ValueError('Use a fresh output and one to five prespecified repeats')
    baseline = Path(baseline).resolve()
    proof = json.loads((baseline / 'completion.json').read_text())
    assessment_path = baseline / 'harness-readiness.json'
    assessment = json.loads(assessment_path.read_text()) if assessment_path.exists() else {}
    assessed = (assessment.get('passed') is True and assessment.get('source_hash') == engine.source_hash()
                and assessment.get('protocol_fingerprint') == protocol_fingerprint()
                and assessment.get('completion_sha256') == digest(proof))
    if not assessed and (proof.get('baseline_gate') is not True or proof['source_hash'] != engine.source_hash()):
        raise SafetyError('Current-source calibration baseline must pass before measurement is frozen')
    value = {'version': VERSION, 'data_role': 'prospective-measurement', 'created_at': engine.now(),
        'source_hash': engine.source_hash(), 'suite_hash': suite_hash(), 'protocol': coding_protocol.VERSION,
        'models': [asdict(m) for m in models()], 'limits': asdict(LIMITS), 'rows': make_rows(repeats),
        'deadline': deadline(end).isoformat(), 'max_requests': 720, 'max_tokens': 6000000,
        'model_token_allocations': {m.id: 2000000 for m in models()}, 'repeats': repeats,
        'baseline': str(baseline), 'baseline_sha256': digest(proof), 'armed': False,
        'harness_readiness': assessment if assessed else None,
        'frozen_cli_configs': assessment.get('frozen_cli_configs', {}) if assessed else {},
        'safety': 'one uncertain call quarantines its account; never replay; allocations are not redistributed',
        'scope': 'real subscription CLI experiment; aliases are mutable, engine evidence remains pilot'}
    value['plan_hash'] = digest(value)
    write_json(root / 'plan.json', value)
    return value


def calibrate(output, admission):
    root = Path(output).resolve()
    proof = json.loads((Path(admission) / 'probe-summary.json').read_text())
    if not proof.get('passed') or proof['source_hash'] != engine.source_hash():
        raise SafetyError('All current-source native protocol/memory probes must pass')
    variants = models()
    rows = [{'task_id': 'reason-route', 'repeat': 1, 'leader': None, 'worker': m.id,
             'cell_id': f'{i:04d}-solo-{m.id}'} for i, m in enumerate(variants)]
    rows += [dict(task_id='reason-ledger', repeat=1, leader=variants[0].id, worker=variants[2].id, cell_id='0003-luna-hydrogen'),
             dict(task_id='reason-packages', repeat=1, leader=variants[1].id, worker=variants[0].id, cell_id='0004-haiku-luna')]
    value = {'version': VERSION, 'data_role': 'calibration', 'source_hash': engine.source_hash(),
        'suite_hash': suite_hash(), 'models': [asdict(m) for m in variants], 'limits': asdict(LIMITS),
        'rows': rows, 'deadline': (datetime.now(UTC) + timedelta(minutes=45)).isoformat(),
        'max_requests': 120, 'max_tokens': 1500000,
        'model_token_allocations': {m.id: 1500000 for m in variants}, 'armed': False}
    value['plan_hash'] = digest(value)
    write_json(root / 'plan.json', value)
    return run(root)


def run(output):
    root = Path(output).resolve()
    document = json.loads((root / 'plan.json').read_text())
    if (document.get('plan_hash') != digest({k: v for k, v in document.items() if k != 'plan_hash'})
            or document['source_hash'] != engine.source_hash() or document['suite_hash'] != suite_hash()):
        raise SafetyError('Frozen study integrity/source mismatch')
    if (root / 'state.json').exists():
        raise SafetyError('Attempted study cannot be silently resumed or replayed')
    variants = {m.id: m for m in models()}
    end = deadline(document['deadline'])
    totals = {mid: {'requests': 0, 'known_tokens': 0, 'conservative_charge': 0, 'unknown_calls': 0} for mid in variants}
    state = {'started_at': engine.now(), 'phase': 'running', 'data_role': document['data_role'],
             'attempted': 0, 'successful': 0, 'all_final_checks_passed': 0, 'skipped': [],
             'retired_models': {}, 'usage_by_model': totals, 'current_cell': None}
    results, owned_run, fatal = [], None, None
    try:
        import ctypes
        if os.name == 'nt':
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
        for cell in document['rows']:
            if datetime.now(UTC) >= end or (root / 'STOP').exists():
                break
            if engine.source_hash() != document['source_hash']:
                raise SafetyError('Study source changed; collection stopped')
            mids = list(dict.fromkeys([m for m in (cell['leader'], cell['worker']) if m]))
            for mid in mids:
                if document['model_token_allocations'][mid] - totals[mid]['conservative_charge'] < RESERVE:
                    state['retired_models'].setdefault(mid, 'fixed token allocation cannot cover another full reservation')
            if any(mid in state['retired_models'] for mid in mids):
                state['skipped'].append({'cell': cell, 'reason': 'account quarantine or allocation reserve'})
                continue
            charged = sum(v['conservative_charge'] for v in totals.values())
            requests = sum(v['requests'] for v in totals.values())
            if document['max_tokens'] - charged < RESERVE or requests >= document['max_requests']:
                break
            account = vm.active(vm.home())
            if (account and account.get('running')
                    and account['deadline_epoch'] < datetime.now(UTC).timestamp() + LIMITS.seconds + 90):
                if owned_run != account['run']:
                    raise SafetyError('Existing account VM deadline is too short; do not alter a manually opened session')
                # Rotate between cells, before this row is admitted. Never skip or replay a row.
                vm.request(vm.home(), 'stop')
                for _ in range(30):
                    account = vm.active(vm.home())
                    if not account or not account.get('running'):
                        break
                    __import__('time').sleep(1)
                else:
                    raise SafetyError('Owned account VM did not stop for rotation')
            if not account or not account.get('running'):
                account = vm.start(vm.home(), 'login', minutes=min(240, max(5, int((end - datetime.now(UTC)).total_seconds() / 60))),
                                   visible=False, profile='power', accelerator='whpx')
                owned_run = account['run']
                ready = False
                for _ in range(45):
                    try:
                        if vm.ssh(vm.home(), 'true', timeout=8)['exit_code'] == 0:
                            ready = True
                            break
                    except (TimeoutError, OSError):
                        pass
                    __import__('time').sleep(1)
                if not ready:
                    raise SafetyError('Account VM did not become ready')
            if account['deadline_epoch'] < datetime.now(UTC).timestamp() + LIMITS.seconds + 90:
                state['stop_reason'] = 'deadline cannot accommodate another full cell'
                break
            bind_account()
            rejected = []
            for mid in mids:
                try:
                    identity = vm_clients.identity(variants[mid])
                    frozen = document.get('frozen_cli_configs', {}).get(mid)
                    if frozen and runtime_config(identity) != frozen:
                        raise SafetyError('Native runtime differs from the admitted baseline')
                except Exception as exc:
                    state['retired_models'][mid] = 'account-specific preflight: ' + type(exc).__name__ + ': ' + str(exc)
                    rejected.append(mid)
            if rejected:
                state['skipped'].append({'cell': cell, 'reason': 'account-specific admission failed before any delivery'})
                continue
            state['current_cell'] = cell
            write_json(root / 'state.json', state)
            folder = root / 'cells' / cell['cell_id']
            selected = tuple(variants[mid] for mid in mids)
            batch = Batch('coding-study-cell', selected, (cell['task_id'],), repeats=cell['repeat'],
                mode='pilot', backend='vm', limits=LIMITS, pairing='cross-model', protocol=coding_protocol.VERSION)
            row = next(r for r in plan(batch) if r['repeat'] == cell['repeat'] and r['leader'] == cell['leader'] and r['worker'] == cell['worker'])
            cell_error = None
            try:
                with scope(folder, selected, end, min(LIMITS.turns, document['max_requests'] - requests),
                           min(document['max_tokens'] - charged, LIMITS.tokens + RESERVE),
                           {mid: document['model_token_allocations'][mid] - totals[mid]['conservative_charge'] for mid in mids}):
                    rows = engine.run_batch(batch, folder / 'batch', selected_run_ids=[row['run_id']])
                    result = rows[0]
                    results.append(result)
                    report(folder / 'batch')
            except Exception as exc:
                cell_error = f'{type(exc).__name__}: {exc}'
                if not (folder / 'ledger.json').exists():
                    for mid in mids:
                        state['retired_models'][mid] = 'account admission failed: ' + cell_error
            ledger_path = folder / 'ledger.json'
            if ledger_path.exists():
                ledger = json.loads(ledger_path.read_text())
                for mid, usage in ledger.get('current_usage_by_model', {}).items():
                    for key in totals[mid]:
                        totals[mid][key] += usage.get(key, 0)
                    if usage.get('unknown_calls'):
                        state['retired_models'][mid] = 'uncounted native call; no further delivery to this account'
                if ledger.get('unknown_usage') and not any(v.get('unknown_calls') for v in ledger.get('current_usage_by_model', {}).values()):
                    for mid in mids:
                        state['retired_models'][mid] = 'native accounting exceeded its full reservation'
                if results and results[-1].get('status') in {'error', 'output_token_overrun'}:
                    result = results[-1]
                    if result['status'] == 'output_token_overrun' or result.get('error', '').startswith('ProviderError:'):
                        mid = ledger.get('in_flight_model')
                        blocked = mid in mids and safely_blocked_test_call(folder, mid)
                        if blocked:
                            state.setdefault('guarded_model_failures', []).append({'cell_id': cell['cell_id'], 'model_id': mid,
                                'reason': 'nonexistent native code.test was blocked; terminal usage is complete; this cell is not retried'})
                        elif mid in mids:
                            state['retired_models'][mid] = 'native protocol/output bound failure; no automatic retry'
                if cell_error and not ledger.get('unknown_usage'):
                    for mid in mids:
                        state['retired_models'].setdefault(mid, cell_error)
            state.update(attempted=len(results), successful=sum(r['success'] for r in results),
                all_final_checks_passed=sum(bool(r['checks']) and all(v.get('passed') for v in r['checks'].values()) for r in results),
                current_cell=None, last_cell_error=cell_error)
            write_json(root / 'state.json', state)
            write_json(root / 'results.json', results)
            print(canonical({k: state[k] for k in ('attempted', 'successful', 'all_final_checks_passed', 'retired_models')}), flush=True)
    except BaseException as exc:
        fatal = f'{type(exc).__name__}: {exc}'
    finally:
        for p in root.glob('cells/*/permit.json'):
            value = json.loads(p.read_text())
            if value.get('armed'):
                write_json(p, {**value, 'armed': False, 'revoked': True})
        os.environ.pop(PERMIT_ENV, None)
        current = vm.active(vm.home())
        if owned_run and current and current.get('running') and current['run'] == owned_run:
            vm.request(vm.home(), 'stop')
        if os.name == 'nt':
            __import__('ctypes').windll.kernel32.SetThreadExecutionState(0x80000000)
    gate = False
    if document['data_role'] == 'calibration':
        gate = fatal is None and len(results) == len(document['rows']) and not state['retired_models']
        for result in results:
            match = next(root.glob('cells/*/batch/attempts/' + result['run_id'] + '/trajectory.jsonl'))
            events = [json.loads(line) for line in match.read_text().splitlines() if line]
            gate = gate and result['status'] == 'completed' and not any(e['event'] == 'protocol_error' for e in events)
            gate = gate and any(e['event'] == 'tool_request' and e.get('name') == 'code.test' for e in events)
    state.update(phase='finished', fatal=fatal, finished_at=engine.now(),
                 baseline_gate=bool(gate) if document['data_role'] == 'calibration' else None,
                 source_hash=document['source_hash'], planned=len(document['rows']),
                 remaining=len(document['rows']) - len(results) - len(state['skipped']))
    write_json(root / 'state.json', state)
    write_json(root / 'completion.json', state)
    write_json(root / 'results.json', results)
    return state
