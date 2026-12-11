"""One versioned entry point for coding, browser (semantic or screenshot-only) and visual desktop trials."""
from __future__ import annotations

import json
import math
import os
import secrets
import time
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

from . import engine, subscriptions, vm, vm_clients, vm_ui, vm_ui2
from .analysis import report
from .isolation import memory_canary
from .providers import Provider, ProviderError, UsageLimitReached
from .safety import PERMIT_ENV, ProviderPaused, SafetyError
from .sandbox import readiness
from .schema import Batch, Limits, Model, canonical, digest, plan, write_json
from .tasks import TASKS, suite_hash

VERSION = 'unified-vm-suite-v1'
DOMAINS = ('coding', 'browser', 'desktop')
DEFAULT_TASKS = tuple(t.id for t in TASKS.values() if t.suite in {'reasoning-1', 'ui-1'})
# UI-2 trials are longer multi-page/multi-view workflows; every condition shares these limits.
UI2_LIMITS = Limits(seconds=900, verification_seconds=40, tokens=600000, turns=44, tool_calls=36, output_tokens=8192)
UI1_LIMITS = Limits(seconds=600, verification_seconds=40, tokens=200000, turns=32, tool_calls=28, output_tokens=8192)
# Screenshot-only browser twins need 2-4 coordinate actions per semantic step (the reference solver needs up to
# 55), so they get their own frozen limits; the guest VM window is lengthened to match (vm_ui2.VISUAL_MINUTES).
UI2V_LIMITS = Limits(seconds=1500, verification_seconds=40, tokens=900000, turns=84, tool_calls=72, output_tokens=8192)
# UI-3 browser frontier tier (Dec 7): harder rule-heavy workflows. The reference solvers need at most 27 actions. The
# per-call output allowance is 32,768 tokens so that thinking does not hit it (the coding frontier's lesson), each
# native call may run 600 s, and the context reservation is 262,144 (history bytes plus output must fit).
UI3_LIMITS = Limits(seconds=1800, verification_seconds=40, tokens=1500000, turns=64, tool_calls=52, output_tokens=32768)
UI3_CONTEXT = 262144
UI3_CALL_SECONDS = 600
# UI-4, the second browser frontier design (Dec 8): references take 18-40 actions (UI-3: 12-28), so the
# action, turn, time and token limits grow in proportion; context, output and per-call time stay as UI-3.
UI4_LIMITS = Limits(seconds=3000, verification_seconds=40, tokens=3000000, turns=100, tool_calls=80, output_tokens=32768)
FRONTIER_UI = {'ui-3': UI3_LIMITS, 'ui-4': UI4_LIMITS}


def prepare(output, names=('luna', 'haiku'), efforts=('low',), domains=DOMAINS,
            repeats=1, pairing='cross-model', tasks=None):
    root = Path(output).resolve()
    if root.exists():
        raise ValueError('Use a fresh plan directory; historical plans stay unchanged')
    if not domains or set(domains) - set(DOMAINS):
        raise ValueError('Select coding, browser and/or desktop domains')
    selected = tuple(tasks or [t for t in DEFAULT_TASKS if TASKS[t].domain in domains])
    if not selected or any(t not in TASKS or TASKS[t].domain not in domains for t in selected):
        raise ValueError('Tasks must be nonempty and belong to the selected domains')
    ui2 = {TASKS[t].suite in {'ui-2', 'ui-2-visual'} for t in selected}
    if len(ui2) != 1:
        raise ValueError('Prepare UI-2 tasks in their own plan; they use different frozen limits')
    ui3 = {TASKS[t].suite == 'ui-3' for t in selected}
    if len(ui3) != 1:
        raise ValueError('Prepare UI-3 browser frontier tasks in their own plan')
    ui4 = {TASKS[t].suite == 'ui-4' for t in selected}
    if len(ui4) != 1:
        raise ValueError('Prepare UI-4 browser frontier tasks in their own plan')
    visual = {TASKS[t].suite == 'ui-2-visual' for t in selected}
    if len(visual) != 1:
        raise ValueError('Prepare screenshot-only browser tasks in their own plan')
    if True in visual and set(names) - {'haiku', 'opus'}:
        raise ValueError('Screenshot-only browser trials need native image input: Claude models only')
    models = subscriptions.reasoning_models(tuple(names), tuple(efforts))
    if True in ui3 or True in ui4:
        models = tuple(replace(m, context=UI3_CONTEXT) for m in models)
    batch = Batch('unified-vm-suite', models, selected, repeats=repeats, mode='pilot', backend='vm', pairing=pairing,
                  limits=(UI4_LIMITS if True in ui4 else UI3_LIMITS if True in ui3 else UI2V_LIMITS if True in visual
                          else UI2_LIMITS if True in ui2 else UI1_LIMITS))
    value = {'version': VERSION, 'created_at': engine.now(), 'config': asdict(batch), 'rows': plan(batch),
             'source_hash': engine.source_hash(), 'suite_hash': suite_hash(), 'ui_worker_sha256': vm_ui.worker_hash(),
             'baseline_sha256': json.loads((vm.home() / 'baseline.json').read_text())['sha256'],
             'ui2_worker_sha256': vm_ui2.worker_hash(), 'task_suites': sorted({TASKS[t].suite for t in selected}),
             'native_call_seconds': UI3_CALL_SECONDS if True in ui3 or True in ui4 else 180,
             'armed': False, 'modalities': {'coding': 'WASI Python',
                                          'browser': ('guest Chromium, screenshot pixels and coordinates only'
                                                      if True in visual else 'guest DOM/semantic'),
                                          'desktop': 'guest native GTK, screenshot pixels and coordinates'},
             'provider_limits': {'google-subscription': 'headless stream is text-only; desktop visual unavailable'},
             'limitations': 'pilot aliases, synthetic application fixtures; Google visual requires a separately verified adapter'}
    value['plan_hash'] = digest(value)
    write_json(root / 'plan.json', value)
    return value


def read_plan(path):
    path = Path(path).resolve()
    value = json.loads((path / 'plan.json' if path.is_dir() else path).read_text())
    if value.get('version') != VERSION or value.get('plan_hash') != digest({k: v for k, v in value.items() if k != 'plan_hash'}):
        raise SafetyError('Unified plan integrity/version mismatch')
    if (value['source_hash'] != engine.source_hash() or value['suite_hash'] != suite_hash()
            or value['ui_worker_sha256'] != vm_ui.worker_hash()
            or value.get('ui2_worker_sha256', vm_ui2.worker_hash()) != vm_ui2.worker_hash()):
        raise SafetyError('Source/tasks changed after preparation; create a fresh plan')
    if value['baseline_sha256'] != json.loads((vm.home() / 'baseline.json').read_text())['sha256']:
        raise SafetyError('Clean UI baseline changed')
    batch = Batch.from_dict(value['config'])
    if value['rows'] != plan(batch) or batch.backend != 'vm':
        raise SafetyError('Unified rows/backend changed')
    return value, batch


def doctor(names=('luna', 'haiku', 'hydrogen'), efforts=('low',)):
    state = vm.active(vm.home())
    result = {'version': VERSION, 'source_hash': engine.source_hash(), 'armed': False,
              'task_counts': {d: sum(TASKS[t].domain == d for t in DEFAULT_TASKS) for d in DOMAINS},
              'account_vm_running': bool(state and state.get('running')), 'routes': {},
              'host_ui_fallback': False, 'google_login': 'checked when a Google model is selected', 'geometry': vm_ui.GEOMETRY}
    for model in subscriptions.reasoning_models(tuple(names), tuple(efforts)):
        try:
            if not state or not state.get('running') or state['mode'] != 'login':
                raise ProviderError('Start the account VM; doctor never boots VMs or invokes models')
            os.environ[vm_clients.VM_ENV] = Path(state['run']).name
            identity = vm_clients.identity(model)
            result['routes'][model.id] = {'account_verified': True, 'cli_version': identity['cli_version'],
                'model_alias': model.model, 'coding': 'requires live nonce probe',
                'browser': 'requires live nonce probe', 'desktop': 'requires native image probe'}
        except (ProviderError, ValueError, OSError) as exc:
            result['routes'][model.id] = {'account_verified': False, 'reason': str(exc)}
        if model.provider == 'google-subscription':
            result['routes'][model.id]['desktop'] = 'unsupported by current text-only headless stream'
    return result


def image_fixture(root):
    code = ''.join(str(secrets.randbelow(10)) for _ in range(6))
    base = TASKS['gui-memo']
    task = replace(base, initial={**base.initial, 'title': 'Visual-input admission',
                                  'source': 'The six-digit verification code is: ' + code})
    environment = vm_ui.VMEnvironment(task, root / 'image-probe-vm')
    try:
        environment.prepare()
        path = Path(environment.initial_observation['screenshot_path'])
        image = root / 'image-probe.png'
        image.write_bytes(path.read_bytes())
    finally:
        environment.close()
    return code, image


def run(plan_path, output, deadline, max_trials, max_requests, max_tokens, quota_ceiling=80, progress=None,
        select=None, max_requests_by_model=None, max_tokens_by_model=None):
    document, batch = read_plan(plan_path)
    if os.environ.get(vm_ui2.CONTROLLER_VIEW):
        raise ValueError('The controller-only self-test view must not be set for model trials')
    if select is not None:
        select = list(select)
        if not select or len(set(select)) != len(select) or set(select) - {r['run_id'] for r in document['rows']}:
            raise ValueError('Selected rows must be unique run IDs from this plan')
    caps = {}
    for name, value, low, high in (('max_requests_by_model', max_requests_by_model, 1, 20000),
                                   ('max_tokens_by_model', max_tokens_by_model, 1000, 50_000_000)):
        if value is not None:
            if set(value) - {m.id for m in batch.models} or any(type(v) is not int or not low <= v <= high
                                                                 for v in value.values()):
                raise ValueError('Per-model caps must name plan models with finite integer limits')
            caps[name] = dict(value)
    end = datetime.fromisoformat(deadline)
    clock = datetime.now(UTC)
    if end.tzinfo is None or not clock < end <= clock + timedelta(hours=8):
        raise ValueError('Use a timezone-aware deadline within the next eight hours')
    if (type(max_trials) is not int or not 1 <= max_trials <= len(document['rows'])
            or type(max_requests) is not int or not 1 <= max_requests <= 20000
            or type(max_tokens) is not int or not 1000 <= max_tokens <= 50_000_000
            or quota_ceiling not in {80, 95}):
        raise ValueError('Explicit finite trial/request/token caps and an 80/95 quota ceiling are required')
    pixels = any(TASKS[t].domain == 'desktop' or TASKS[t].suite == 'ui-2-visual' for t in batch.task_ids)
    if any(m.provider == 'google-subscription' for m in batch.models) and pixels:
        raise SafetyError('Google headless transport is text-only; visual desktop cells are unsupported, with no fallback')
    # Only models that appear in the selected rows are probed and callable in this run.
    rows = [r for r in document['rows'] if select is None or r['run_id'] in select]
    used = {m for r in rows for m in (r['leader'], r['worker']) if m}
    callable_models = [m for m in batch.models if m.id in used]
    root = Path(output).resolve()
    root.mkdir(parents=True, exist_ok=False)
    created = False
    permit = None
    failure = None
    results = []
    try:
        account = vm.active(vm.home())
        if not account or not account.get('running'):
            account = vm.start(vm.home(), 'login', minutes=min(240, math.ceil((end - clock).total_seconds() / 60) + 2),
                               visible=False)
            created = True
        os.environ[vm_clients.VM_ENV] = Path(account['run']).name
        os.environ[vm_clients.QUOTA_ENV] = str(quota_ceiling)
        # Wait for guest SSH only; no model or action delivery is retried.
        until = time.monotonic() + 90
        while time.monotonic() < until:
            try:
                if vm.ssh(vm.home(), 'true', timeout=10)['exit_code'] == 0:
                    break
            except (TimeoutError, OSError):
                pass
            time.sleep(.5)
        else:
            raise RuntimeError('Account VM SSH did not become ready')
        vm_clients.deploy()
        while True:
            try:
                identities = {m.id: vm_clients.identity(m) for m in batch.models}
                break
            except (TimeoutError, OSError):
                if time.monotonic() >= until:
                    raise
                time.sleep(.5)
        write_json(root / 'admission.json', identities)
        end = min(end, datetime.fromtimestamp(account['deadline_epoch'] - 60, UTC))
        permit = {'profile': subscriptions.REASONING_PROFILE, 'isolation_profile': 'stateless-cli-v1',
                  'billing': 'subscription-only', 'armed': True, 'revoked': False,
                  'not_before': datetime.now(UTC).isoformat(), 'not_after': end.isoformat(),
                  'source_hash': engine.source_hash(), 'sandbox_hash': digest(readiness(full=False)),
                  'allowed_models': [digest(asdict(m)) for m in batch.models], 'cli_identities': identities,
                  'ledger': str(root / 'ledger.json'), 'cli_runs': str(root / 'cli'), 'stop_file': str(root / 'STOP'),
                  'image_roots': [str(root)], 'max_requests': max_requests, 'max_tokens': max_tokens,
                  'codex_quota_ceiling': quota_ceiling, 'ui_worker_sha256': vm_ui.worker_hash(),
                  'native_call_seconds': document.get('native_call_seconds', 180),
                  # Same conservative per-call reservation as coding_study/compact: a native CLI turn may
                  # issue several internal model requests (observed with Codex on UI-2, Dec 3).
                  'native_overhead_tokens': 32768, 'native_max_turns': 3,
                  'max_requests_by_model': {m.id: max_requests for m in batch.models},
                  'callable_models': [m.id for m in callable_models],
                  # A proven zero-usage usage-limit refusal pauses that provider for the rest of this run.
                  'provider_pause_file': str(root / 'provider-pauses.json'),
                  # A tool-disabled Claude reply with 2 native turns is a charged protocol error (Dec 4 decision).
                  'claude_two_turn_recoverable': True}
        permit['max_requests_by_model'].update(caps.get('max_requests_by_model', {}))
        if 'max_tokens_by_model' in caps:
            permit['max_tokens_by_model'] = caps['max_tokens_by_model']
        write_json(root / 'ledger.json', {'requests': 0, 'tokens': 0, 'unknown_usage': False, 'in_flight': False})
        write_json(root / 'permit.json', permit)
        write_json(root / 'selection.json', {'plan_hash': document['plan_hash'], 'max_trials': max_trials,
                                            'deadline': end.isoformat(), 'full_planned_rows': len(document['rows']),
                                            'selected_run_ids': select, 'per_model_caps': caps})
        os.environ[PERMIT_ENV] = str(root / 'permit.json')
        for model in callable_models:
            try:
                outcome = memory_canary(model, Provider(model), root)
            except (UsageLimitReached, ProviderPaused) as exc:
                # The provider is paused for this run; its rows are skipped and other providers continue.
                outcome = {'passed': False, 'provider_paused': model.provider, 'reason': f'{type(exc).__name__}: {exc}'}
            write_json(root / (model.id + '-memory-probe.json'), outcome)
        if pixels:
            code, image = image_fixture(root)
            for model in callable_models:
                reply = Provider(model).complete([
                    {'role': 'system', 'content': 'Image-input verification. No native tools. Return only the requested JSON.'},
                    {'role': 'user', 'content': 'Read the six-digit verification code in the screenshot. Return {"code":"digits"}.',
                     'images': [str(image)]}], 2048, 120, batch.seed)
                outcome = {'passed': not reply.protocol_violation and json.loads(reply.text) == {'code': code},
                           'reply': asdict(reply),
                           'image_sha256': __import__('hashlib').sha256(image.read_bytes()).hexdigest()}
                write_json(root / (model.id + '-image-probe.json'), outcome)
                if not outcome['passed']:
                    raise ProviderError('Native image delivery failed admission; no visual trial sent')
        results = engine.run_batch(batch, root / 'batch', progress=progress, max_trials=max_trials,
                                   selected_run_ids=select)
        report(root / 'batch')
    except BaseException as exc:
        failure = f'{type(exc).__name__}: {exc}'
        if (root / 'batch/manifest.json').exists():
            results = [json.loads(p.read_text()) for p in sorted((root / 'batch/attempts').glob('*/result.json'))]
            report(root / 'batch')
    finally:
        if permit:
            write_json(root / 'permit.json', {**permit, 'armed': False, 'revoked': True})
        os.environ.pop(PERMIT_ENV, None)
        for metadata in root.rglob('vm.json'):
            vm_ui.stop_owned(json.loads(metadata.read_text())['run'])
        if created:
            current = vm.active(vm.home())
            if current and current.get('running') and current['run'] == account['run']:
                vm.request(vm.home(), 'stop')
        ledger = json.loads((root / 'ledger.json').read_text()) if (root / 'ledger.json').exists() else None

        def saved(name):
            path = root / name
            return json.loads(path.read_text()) if path.exists() else None
        completion = {'finished_at': engine.now(), 'protocol': VERSION, 'fatal': failure,
                      'completed': len(results), 'successes': sum(r['success'] for r in results), 'ledger': ledger,
                      'provider_pauses': saved('provider-pauses.json') or {},
                      'skipped_paused': saved('batch/skipped-paused.json') or [],
                      'window_stop': saved('batch/window-stop.json'),
                      'permits_revoked': True, 'model_switching': False, 'actual_billed_usd': None}
        write_json(root / 'completion.json', completion)
    return completion


class ScriptedUIProvider:
    """Controller-owned fixture solver. Synthetic smoke only, never a model score."""
    def __init__(self, model):
        self.spec, self.position = model, 0

    def complete(self, messages, max_output, timeout, seed):
        from .demo import ScriptedProvider
        from .providers import Reply
        task = TASKS[json.loads(messages[1]['content'])['task_id']]
        if task.domain == 'coding':
            if task.suite == 'reasoning-1':
                source = (Path(__file__).resolve().parents[2] / 'tests/fixtures/reasoning'
                          / (task.id.removeprefix('reason-') + '.py')).read_text()
                actions = [{'type': 'tool', 'name': 'files.write', 'arguments': {'path': 'solution.py', 'content': source}},
                           {'type': 'tool', 'name': 'code.test', 'arguments': {}},
                           {'type': 'done', 'summary': 'Synthetic reference fixture checked in WASI.'}]
                action = actions[min(self.position, len(actions) - 1)]
                self.position += 1
                return Reply(canonical(action), 0, 0, model='scripted-reference')
            delegate = getattr(self, 'coding', None)
            if delegate is None:
                self.coding = delegate = ScriptedProvider(self.spec)
            return delegate.complete(messages, max_output, timeout, seed)
        role = messages[0]['content']
        end = 'report' if 'You are the worker.' in role else 'done'
        if 'You are the leader.' in role:
            action = ({'type': 'done', 'summary': 'Synthetic evidence reviewed.'} if any('"type":"report"' in m['content'] for m in messages[2:])
                      else {'type': 'delegate', 'instruction': task.goal})
        else:
            observations = [json.loads(m['content']) for m in messages[2:] if m['role'] == 'user' and m['content'].startswith('{')]
            latest = next((v['result']['observation_id'] for v in reversed(observations)
                           if isinstance(v.get('result'), dict) and 'observation_id' in v['result']), '')
            actions = [('observe', {})]
            if task.domain == 'browser':
                actions += [('click', {'target': 'Form'})]
                actions += [('fill', {'field': k, 'value': v}) for k, v in task.expected.items()]
                actions += [('click', {'target': 'Save'})]
            else:
                for i, value in enumerate(task.expected.values()):
                    actions += [('click', {'x': 500, 'y': 450 + 70 * i}), ('type', {'text': value})]
                actions += [('click', {'x': 120, 'y': 722})]
            if self.position < len(actions):
                name, args = actions[self.position]
                action = {'type': 'tool', 'name': ('browser.' if task.domain == 'browser' else 'desktop.') + name,
                          'arguments': ({'observation_id': latest, **args} if name != 'observe' else {})}
            else:
                action = {'type': end, 'summary': 'Synthetic fixture completed.'}
            self.position += 1
        return Reply(canonical(action), 0, 0, model='scripted-fixture')


def ui2_reference():
    import importlib.util
    path = Path(__file__).resolve().parents[2] / 'tests/fixtures/ui2_reference.py'
    spec = importlib.util.spec_from_file_location('ai4swe_ui2_reference', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def ui3_reference():
    import importlib.util
    path = Path(__file__).resolve().parents[2] / 'tests/fixtures/ui3_reference.py'
    spec = importlib.util.spec_from_file_location('ai4swe_ui3_reference', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def ui4_reference():
    import importlib.util
    path = Path(__file__).resolve().parents[2] / 'tests/fixtures/ui4_reference.py'
    spec = importlib.util.spec_from_file_location('ai4swe_ui4_reference', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ScriptedUI2Provider:
    """Controller-owned UI-2 fixture solver from tests/fixtures. Synthetic smoke only, never a model score."""
    policy = 'reference'

    def __init__(self, model):
        self.spec, self.solver = model, None

    def complete(self, messages, max_output, timeout, seed):
        from .providers import Reply
        task = TASKS[json.loads(messages[1]['content'])['task_id']]
        if task.suite not in {'ui-2', 'ui-2-visual', 'ui-3', 'ui-4'}:
            return ScriptedUIProvider(self.spec).complete(messages, max_output, timeout, seed)
        if self.solver is None:
            module = (ui3_reference() if task.suite == 'ui-3' else ui4_reference() if task.suite == 'ui-4'
                      else ui2_reference())
            policy = module.WRONG[task.initial['family']] if self.policy == 'wrong' else self.policy
            self.solver = module.ScriptedSolver(task, policy)
            first = 'desktop.observe' if task.suite == 'ui-2-visual' else task.domain + '.observe'
            return Reply(canonical({'type': 'tool', 'name': first, 'arguments': {}}), 0, 0,
                         model='scripted-ui2')
        latest = {}
        for message in reversed(messages):
            if message['role'] == 'user' and message['content'].startswith('{'):
                value = json.loads(message['content']).get('result')
                if isinstance(value, dict) and 'observation_id' in value:
                    latest = value
                    break
        step = self.solver.next(latest)
        if step is None:
            action = {'type': 'done', 'summary': 'Synthetic UI-2 fixture solver finished.'}
        else:
            name, arguments = step
            action = {'type': 'tool', 'name': name,
                      'arguments': {'observation_id': latest.get('observation_id', ''), **arguments}}
        return Reply(canonical(action), 0, 0, model='scripted-ui2')


class ScriptedUI2WrongProvider(ScriptedUI2Provider):
    """Applies each family's deliberately wrong policy; every such trial must fail grading."""
    policy = 'wrong'


def self_test(output, tasks=None, solver='reference'):
    root = Path(output).resolve()
    names = tuple(tasks or DEFAULT_TASKS)
    ui2 = any(TASKS[t].suite in {'ui-2', 'ui-2-visual', 'ui-3', 'ui-4'} for t in names)
    if solver not in {'reference', 'wrong'} or (solver == 'wrong' and not all(TASKS[t].suite in {'ui-2', 'ui-2-visual', 'ui-3', 'ui-4'} for t in names)):
        raise ValueError('Wrong-policy self-tests are defined for UI-2 tasks only')
    visual_only = any(TASKS[t].suite == 'ui-2-visual' for t in names)
    ui3_only = all(TASKS[t].suite in {'ui-3', 'ui-4'} for t in names)
    limits = (Limits(seconds=900, tokens=200000, turns=110, tool_calls=100, output_tokens=2048, verification_seconds=30)
              if visual_only else
              Limits(seconds=420, tokens=200000, turns=70, tool_calls=60, output_tokens=2048, verification_seconds=30)
              if ui2 else Limits(seconds=180, tokens=200000, turns=32, tool_calls=28, output_tokens=2048,
                                 verification_seconds=25))
    # The visual self-test's controller-only element text accumulates in the fixture's history (model runs keep
    # only the newest screenshot and never see it), so its synthetic context is larger.
    batch = Batch('unified-vm-self-test', (Model('fixture', 'scripted', 'fixture', 'synthetic',
                                                 context=400000 if visual_only else UI3_CONTEXT if ui3_only else 65536),),
                  names, repeats=1, mode='synthetic', backend='vm', pairing='solo', limits=limits)
    factory = ScriptedUIProvider if not ui2 else ScriptedUI2WrongProvider if solver == 'wrong' else ScriptedUI2Provider
    visual = any(TASKS[t].suite == 'ui-2-visual' for t in names)
    if visual:
        # The scripted solver needs element boxes; only this zero-inference self-test may request them.
        os.environ[vm_ui2.CONTROLLER_VIEW] = '1'
    try:
        results = engine.run_batch(batch, root, provider_factory=factory,
                                  progress=lambda r, n, total: print(json.dumps({'synthetic': True, 'count': n,
                                      'total': total, 'task': r['task_id'], 'success': r['success'],
                                      'error': r['error']}), flush=True))
    finally:
        if visual:
            os.environ.pop(vm_ui2.CONTROLLER_VIEW, None)
    report(root)
    expected_success = solver == 'reference'
    return {'synthetic': True, 'solver': solver, 'passed': all(r['success'] == expected_success for r in results),
            'completed': len(results), 'successes': sum(r['success'] for r in results), 'model_calls': 0,
            'path': str(root)}
