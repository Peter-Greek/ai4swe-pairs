"""UI-2 task, oracle, grader and isolation tests. Real guest paths run in `suite self-test`."""
import copy
import importlib.util
import json
from dataclasses import replace
from pathlib import Path

import pytest

from ai4swe import suite, ui2_oracle, ui2_tasks, vm_ui, vm_ui2
from ai4swe.demo import demo_batch
from ai4swe.safety import validate_execution
from ai4swe.schema import Batch
from ai4swe.tasks import TASKS, Task

spec = importlib.util.spec_from_file_location('ui2_reference', Path(__file__).parent / 'fixtures/ui2_reference.py')
ref = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ref)

UI2 = sorted(t for t in TASKS if TASKS[t].suite == 'ui-2')


def run(task, policy='reference'):
    policy = ref.WRONG[task.initial['family']] if policy == 'wrong' else policy
    if task.domain == 'browser':
        return ref.run_browser(task, policy)[0]
    return ref.run_desktop(task, policy)


def passed(checks):
    return all(c['passed'] for c in checks.values())


def test_instances_are_versioned_and_balanced():
    assert len(UI2) == 40
    for domain, families in (('browser', ui2_tasks.BROWSER_FAMILIES), ('desktop', ui2_tasks.DESKTOP_FAMILIES)):
        assert len(ui2_tasks.measurement_ids(domain)) == 16 and len(ui2_tasks.calibration_ids(domain)) == 4
        for family in families:
            assert sum(TASKS[t].initial['family'] == family for t in ui2_tasks.measurement_ids(domain)) == 4
    assert all(TASKS[t].suite == 'ui-1' for t in suite.DEFAULT_TASKS if TASKS[t].domain != 'coding')


def test_expected_values_stay_out_of_public_packet_and_guest_spec():
    for name in UI2:
        task = TASKS[name]
        packet = json.dumps(task.public_packet())
        assert 'expected' not in task.initial and 'expected' not in packet
        assert set(task.public_packet()) == {'task_id', 'domain', 'goal', 'suite'}
        guest = json.dumps(task.initial)
        if task.initial['family'] == 'invoices':
            assert task.expected['submission']['invoices'] not in guest + packet
        if task.initial['family'] == 'ledger':
            assert json.dumps(task.expected['values']) not in guest


@pytest.mark.parametrize('name', UI2)
def test_reference_solver_passes_and_wrong_policy_fails(name):
    task = TASKS[name]
    assert passed(ui2_oracle.grade(task, run(task)))
    assert not passed(ui2_oracle.grade(task, run(task, 'wrong')))


def test_doing_nothing_and_malformed_exports_fail_without_errors():
    for name in UI2:
        task = TASKS[name]
        fresh = (ref.OfflineBrowser(task.initial).export() if task.domain == 'browser'
                 else ref.DesktopSim(task.initial).export())
        assert not passed(ui2_oracle.grade(task, fresh))
        for junk in (None, 'text', [], {'state': 'x', 'events': 'y', 'values': 3}, {'success': True}):
            assert not passed(ui2_oracle.grade(task, junk))


def test_plausible_wrong_final_states_fail():
    for name in UI2:
        task = TASKS[name]
        good = run(task)
        family = task.initial['family']
        variants = []
        if family == 'shop':
            two = copy.deepcopy(good)
            two['state']['orders'].append(copy.deepcopy(two['state']['orders'][0]))
            express = copy.deepcopy(good)
            express['state']['orders'][0]['shipping'] = 'Express'
            extra = copy.deepcopy(good)
            extra['state']['orders'][0]['items'].append('C-00')
            variants += [two, express, extra]
        elif family == 'calendar':
            two = copy.deepcopy(good)
            two['state']['bookings'].append(copy.deepcopy(two['state']['bookings'][0]))
            fewer = copy.deepcopy(good)
            fewer['state']['bookings'][0]['attendees'].pop()
            variants += [two, fewer]
        elif family == 'tickets':
            status = copy.deepcopy(good)
            ticket = next(iter(status['state']['tickets']))
            status['state']['tickets'][ticket]['status'] = 'Closed' if status['state']['tickets'][ticket]['status'] != 'Closed' else 'Open'
            variants.append(status)
        elif family == 'invoices':
            spaced = copy.deepcopy(good)
            spaced['state']['submissions'][-1]['invoices'] = spaced['state']['submissions'][-1]['invoices'].replace(',', ', ')
            variants.append(spaced)
        else:
            unsaved = copy.deepcopy(good)
            key = next(iter(task.expected['values']))
            unsaved['values'][key] = 'changed after saving' if isinstance(unsaved['values'][key], str) else []
            none = copy.deepcopy(good)
            none['events'] = []
            variants += [unsaved, none]
        forged = copy.deepcopy(good)
        forged['data_sha256'] = '0' * 64
        variants.append(forged)
        for variant in variants:
            assert not passed(ui2_oracle.grade(task, variant)), (name, variant)


def generated(domain, family, seed):
    if domain == 'browser':
        data, goal = ui2_tasks.BROWSER[family](seed)
        initial = {'suite': 'ui-2', 'family': family, 'instance': f'x-{seed}', 'data': data}
    else:
        data, layout, goal = ui2_tasks.DESKTOP[family](seed)
        initial = {'suite': 'ui-2', 'family': family, 'instance': f'x-{seed}', 'data': data, 'layout': layout}
    return Task(f'x-{family}-{seed}', domain, goal, initial=initial, expected=ui2_oracle.expected(initial), suite='ui-2')


@pytest.mark.parametrize('domain,family', [('browser', f) for f in ui2_tasks.BROWSER_FAMILIES]
                         + [('desktop', f) for f in ui2_tasks.DESKTOP_FAMILIES])
def test_oracle_agrees_with_independent_reference_on_extra_seeds(domain, family):
    for seed in range(1000, 1030):
        task = generated(domain, family, seed)
        assert passed(ui2_oracle.grade(task, run(task))), (family, seed)
        assert not passed(ui2_oracle.grade(task, run(task, 'wrong'))), (family, seed)


def test_browser_observations_fit_the_shared_context_budget():
    for name in UI2:
        task = TASKS[name]
        if task.domain != 'browser':
            continue
        browser = ref.OfflineBrowser(task.initial)
        solver = ref.browser_solver(task)
        sizes, action = [], next(solver)
        try:
            while True:
                observation = browser.act(*action)
                sizes.append(len(json.dumps({'tool': 'browser.x', 'result': {**observation, 'observation_id': 'x' * 32}})))
                action = solver.send(observation)
        except StopIteration:
            pass
        assert max(sizes) < 2600 and len(sizes) <= 26, (name, max(sizes), len(sizes))


def test_site_rejects_unknown_forms_and_unbounded_values():
    task = TASKS['b2-invoices-1']
    site = ref.worker_module().Site(task.initial)
    with pytest.raises(ValueError):
        site.post('/elsewhere', {})
    with pytest.raises(ValueError):
        site.post('/reconcile', {'invoices': ['x' * 300], 'total': ['1'], 'count': ['1']})
    with pytest.raises(ValueError):
        site.post('/reconcile', {'invoices': ['a\nb'], 'total': ['1'], 'count': ['1']})
    assert 'Not found' in site.document('/../../etc/passwd')
    shop = ref.worker_module().Site(TASKS['b2-shop-1'].initial)
    blocked = next(m for m in shop.data['monitors'] if m['stock'] != 'In stock')
    shop.post('/cart/add', {'product': [blocked['id']]})
    assert shop.state['cart'] == []
    shop.post('/cart/coupon', {'coupon': ['NOPE']})
    assert shop.state['coupon'] == ''


def test_vm2_environment_rejects_invalid_actions_before_guest_delivery(tmp_path, monkeypatch):
    environment = vm_ui2.VM2Environment(TASKS['b2-tickets-1'], tmp_path / 'b')
    environment.latest, environment.elements = 'latest', {'nav-home': {'id': 'nav-home', 'link': 'Home'}}
    monkeypatch.setattr(environment, 'rpc', lambda _: pytest.fail('Invalid action reached the guest'))
    for name, arguments, message in [
            ('browser.click', {'observation_id': 'old', 'target': 'nav-home'}, 'Stale'),
            ('browser.click', {'observation_id': 'latest', 'target': 'javascript:alert(1)'}, 'Unknown element'),
            ('browser.click', {'observation_id': 'latest', 'target': 'nav-missing'}, 'Unknown element'),
            ('browser.fill', {'observation_id': 'latest', 'field': 'nav-home', 'value': 'x' * 300}, 'at most'),
            ('browser.click', {'observation_id': 'latest', 'target': 'nav-home', 'url': 'http://x'}, 'schema'),
            ('browser.navigate', {'url': 'http://example.com'}, 'schema')]:
        with pytest.raises(ValueError, match=message):
            environment.act(name, arguments)
    desktop = vm_ui2.VM2Environment(TASKS['d2-memo-1'], tmp_path / 'd')
    desktop.latest = 'latest'
    monkeypatch.setattr(desktop, 'rpc', lambda _: pytest.fail('Invalid action reached the guest'))
    with pytest.raises(ValueError, match='outside'):
        desktop.act('desktop.click', {'observation_id': 'latest', 'x': 1920, 'y': 5})
    with pytest.raises(ValueError, match='schema'):
        desktop.act('desktop.key', {'observation_id': 'latest', 'key': 'ctrl+alt+t', 'shell': 'x'})
    with pytest.raises(ValueError, match='UI-2'):
        vm_ui2.VM2Environment(TASKS['gui-memo'], tmp_path / 'x')


def test_evidence_is_stripped_from_model_messages_and_only_desktop_attaches_pixels():
    browser = {'tool': 'browser.click', 'result': {'observation_id': 'a', 'text': 'x', 'elements': [],
               '_evidence': {'screenshot_path': '/owned/1.png', 'screenshot_sha256': 'f' * 64, 'image_input': False}}}
    message = vm_ui.observation_message(browser)
    assert '_evidence' not in message['content'] and 'owned' not in message['content'] and 'images' not in message
    desktop = {'tool': 'desktop.click', 'result': {'observation_id': 'b', 'width': 1920, 'height': 1080,
               '_evidence': {'screenshot_path': '/owned/2.png', 'screenshot_sha256': 'e' * 64, 'image_input': True}}}
    message = vm_ui.observation_message(desktop)
    assert message['images'] == ['/owned/2.png'] and 'owned' not in message['content']
    assert vm_ui.observation_message({'worker_observation': desktop})['images'] == ['/owned/2.png']
    legacy = {'result': {'image_input': True, 'screenshot_path': '/owned/task.png'}}
    assert json.loads(vm_ui.observation_message(legacy)['content']) == legacy


def test_ui2_runs_only_in_disposable_vm_backend():
    batch = demo_batch(1, task_ids=['b2-invoices-1'])
    validate_execution(replace(batch, backend='vm'))
    for backend in ('native', 'wasi'):
        with pytest.raises(Exception, match='Host browser'):
            validate_execution(replace(batch, backend=backend))
    with pytest.raises(ValueError, match='disposable VM'):
        Batch.from_dict({'name': 'x', 'models': [{'id': 'f', 'provider': 'scripted', 'model': 'f', 'family': 's'}],
                         'task_ids': ['d2-ledger-1'], 'backend': 'simulated', 'mode': 'synthetic'})


def test_ui2_plan_uses_its_own_frozen_limits_and_cannot_mix_suites(tmp_path, monkeypatch):
    monkeypatch.setattr(suite.Provider, 'complete', lambda *a, **k: pytest.fail('Preparation invoked a model'))
    monkeypatch.setattr(suite.vm, 'home', lambda: tmp_path)
    (tmp_path / 'baseline.json').write_text('{"sha256":"clean"}')
    document = suite.prepare(tmp_path / 'plan', ('luna', 'haiku', 'hydrogen'), ('low',), ('browser',),
                             pairing='cross-model', tasks=list(ui2_tasks.measurement_ids('browser')))
    assert document['config']['limits'] == {'seconds': 900, 'verification_seconds': 40, 'tokens': 600000,
                                            'turns': 44, 'tool_calls': 36, 'output_tokens': 8192}
    assert len(document['rows']) == 16 * 9 and document['armed'] is False
    assert document['task_suites'] == ['ui-2']
    suite.read_plan(tmp_path / 'plan')
    with pytest.raises(ValueError, match='own plan'):
        suite.prepare(tmp_path / 'mixed', ('haiku',), ('low',), ('browser',), tasks=['web-invoices', 'b2-invoices-1'])


def test_google_visual_block_still_applies_to_ui2_desktop(tmp_path, monkeypatch):
    from datetime import UTC, datetime, timedelta

    from ai4swe.safety import SafetyError
    monkeypatch.setattr(suite.vm, 'home', lambda: tmp_path)
    (tmp_path / 'baseline.json').write_text('{"sha256":"clean"}')
    suite.prepare(tmp_path / 'plan', ('hydrogen',), ('low',), ('desktop',), pairing='solo', tasks=['d2-memo-1'])
    monkeypatch.setattr(suite.vm, 'start', lambda *a, **k: pytest.fail('Unsupported transport booted'))
    with pytest.raises(SafetyError, match='text-only'):
        suite.run(tmp_path / 'plan', tmp_path / 'run', (datetime.now(UTC) + timedelta(minutes=5)).isoformat(), 1, 4, 100000)


def test_run_selection_and_per_model_caps_are_validated_before_any_vm(tmp_path, monkeypatch):
    from datetime import UTC, datetime, timedelta
    monkeypatch.setattr(suite.vm, 'home', lambda: tmp_path)
    (tmp_path / 'baseline.json').write_text('{"sha256":"clean"}')
    suite.prepare(tmp_path / 'plan', ('haiku',), ('low',), ('browser',), pairing='solo', tasks=['b2-invoices-cal'])
    monkeypatch.setattr(suite.vm, 'start', lambda *a, **k: pytest.fail('Invalid selection booted a VM'))
    deadline = (datetime.now(UTC) + timedelta(minutes=5)).isoformat()
    with pytest.raises(ValueError, match='Selected rows'):
        suite.run(tmp_path / 'plan', tmp_path / 'r1', deadline, 1, 4, 100000, select=['missing'])
    with pytest.raises(ValueError, match='Per-model'):
        suite.run(tmp_path / 'plan', tmp_path / 'r2', deadline, 1, 4, 100000, max_requests_by_model={'luna-low': 3})


def test_suite_permit_reserves_multi_request_native_turns(tmp_path, monkeypatch):
    import time
    from datetime import UTC, datetime, timedelta

    from ai4swe import safety
    monkeypatch.setattr(suite.vm, 'home', lambda: tmp_path)
    (tmp_path / 'baseline.json').write_text('{"sha256":"clean"}')
    suite.prepare(tmp_path / 'plan', ('haiku',), ('low',), ('browser',), pairing='solo', tasks=['b2-invoices-cal'])
    account = {'running': True, 'mode': 'login', 'run': str(tmp_path / 'run-x'), 'deadline_epoch': time.time() + 3600}
    monkeypatch.setattr(suite.vm, 'active', lambda *a, **k: account)
    monkeypatch.setattr(suite.vm, 'start', lambda *a, **k: pytest.fail('Existing account VM must be reused'))
    monkeypatch.setattr(suite.vm, 'ssh', lambda *a, **k: {'exit_code': 0})
    monkeypatch.setattr(suite.vm_clients, 'deploy', lambda: 'hash')
    monkeypatch.setattr(suite.vm_clients, 'identity', lambda m: {'synthetic': True})
    monkeypatch.setattr(suite, 'readiness', lambda full=False: {})
    monkeypatch.setattr(suite, 'memory_canary', lambda *a: {'passed': True})
    seen = {}

    def capture(batch, root, **kwargs):
        import os
        seen.update(json.loads(Path(os.environ[safety.PERMIT_ENV]).read_text()))
        return []
    monkeypatch.setattr(suite.engine, 'run_batch', capture)
    monkeypatch.setattr(suite, 'report', lambda root: None)
    result = suite.run(tmp_path / 'plan', tmp_path / 'out', (datetime.now(UTC) + timedelta(minutes=30)).isoformat(),
                       1, 10, 2_000_000, max_requests_by_model={'haiku-low': 5})
    assert result['fatal'] is None and seen['armed'] is True
    assert seen['native_overhead_tokens'] == 32768 and seen['native_max_turns'] == 3
    assert seen['max_requests_by_model'] == {'haiku-low': 5}
    assert json.loads((tmp_path / 'out/permit.json').read_text())['revoked'] is True


def test_vm_claude_route_requires_the_team_plan_profile_without_paid_overflow(monkeypatch):
    from ai4swe import subscriptions, vm_clients
    from ai4swe.providers import ProviderError
    model = subscriptions.reasoning_models(('haiku',), ('low',))[0]
    team = {'loggedIn': True, 'authMethod': 'claude.ai', 'apiProvider': 'firstParty', 'subscriptionType': 'team',
            'hasExtraUsageEnabled': False, 'billingType': 'stripe_subscription', 'profile': '.claude2'}
    monkeypatch.setattr(vm_clients, 'session', lambda: {'run': '/x/run-1'})
    for account, ok in [(team, True), ({**team, 'subscriptionType': 'pro', 'profile': None}, False),
                        ({**team, 'profile': None}, False), ({**team, 'hasExtraUsageEnabled': True}, False),
                        ({**team, 'loggedIn': False}, False)]:
        monkeypatch.setattr(vm_clients, 'remote', lambda packet, account=account: {
            'executable': '/usr/local/bin/claude', 'runtime_hashes': {}, 'cli_version': '2.1.326', 'account': account})
        if ok:
            assert vm_clients.identity(model)['account']['profile'] == '.claude2'
        else:
            with pytest.raises(ProviderError, match='team-plan'):
                vm_clients.identity(model)
    source = vm_clients.worker_source()
    assert "CLAUDE_PROFILE = '.claude2'" in source and "else CLAUDE_PROFILE))" in source


def test_desktop_note_is_a_local_scratchpad_and_goals_explain_json_actions(tmp_path, monkeypatch):
    environment = vm_ui2.VM2Environment(TASKS['d2-ledger-1'], tmp_path)
    environment.latest = 'latest'
    monkeypatch.setattr(environment, 'rpc', lambda _: pytest.fail('A note must never reach the guest'))
    assert environment.act('desktop.note', {'text': 'Ash 85, Birch 40'}) == {'noted': True, 'observation_id': 'latest'}
    for bad in ('', 'x' * 1001, 7):
        with pytest.raises(ValueError):
            environment.act('desktop.note', {'text': bad})
    with pytest.raises(ValueError, match='schema'):
        environment.act('desktop.note', {'text': 'x', 'observation_id': 'latest'})
    assert 'browser.note' not in vm_ui2.VM2Environment(TASKS['b2-shop-1'], tmp_path / 'b').tools
    for name in UI2:
        goal = TASKS[name].goal
        assert 'not native functions' in goal
        assert ('desktop.note' in goal) == (TASKS[name].domain == 'desktop')
