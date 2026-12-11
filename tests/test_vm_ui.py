"""Safety and protocol tests. Native VM smokes are explicit `suite self-test`."""
import json
from dataclasses import replace

import pytest

from ai4swe import suite, vm, vm_ui
from ai4swe.demo import demo_batch
from ai4swe.safety import SafetyError, validate_execution
from ai4swe.schema import Batch
from ai4swe.tasks import TASKS


def test_action_vm_has_only_loopback_inbound_ssh_no_egress_proxy(tmp_path):
    args = vm.qemu_args(tmp_path, tmp_path / 'disk', tmp_path / 'runs/id', 'trial',
                       ssh_port=22345, accelerator='whpx')
    network = args[args.index('-netdev') + 1]
    assert network == 'user,id=setup,restrict=on,ipv6=off,hostfwd=tcp:127.0.0.1:22345-:22'
    assert '-chardev' not in args and '-nic' not in args
    assert not any('guestfwd' in value or 'smb=' in value or 'virtfs' in value for value in args)


def test_action_slot_cannot_point_at_account_vm_or_arbitrary_file(tmp_path):
    assert vm.active_path(tmp_path, 'main') == tmp_path / 'active.json'
    assert vm.active_path(tmp_path, 'ui') == tmp_path / 'ui-active.json'
    with pytest.raises(ValueError):
        vm.active_path(tmp_path, '../outside')
    with pytest.raises(ValueError, match='clean disposable'):
        vm.start(tmp_path, 'login', slot='ui')
    with pytest.raises(ValueError, match='clean disposable'):
        vm.start(tmp_path, 'trial', slot='main')


def test_vm_backend_does_not_unlock_existing_host_ui(tmp_path):
    for backend in ['native', 'wasi']:
        with pytest.raises(SafetyError, match='Host browser'):
            validate_execution(replace(demo_batch(1, task_ids=['web-contact']), backend=backend))
    with pytest.raises(SafetyError, match='versioned synthetic'):
        validate_execution(replace(demo_batch(1, task_ids=['web-contact']), backend='vm'))
    validate_execution(replace(demo_batch(1, task_ids=['web-invoices']), backend='vm'))


def test_stale_and_extra_action_arguments_rejected_before_rpc(tmp_path, monkeypatch):
    environment = vm_ui.VMEnvironment(TASKS['gui-memo'], tmp_path)
    environment.latest = 'latest'
    monkeypatch.setattr(environment, 'rpc', lambda _: pytest.fail('Invalid action reached the guest'))
    with pytest.raises(ValueError, match='Stale'):
        environment.act('desktop.click', {'observation_id': 'old', 'x': 10, 'y': 20})
    with pytest.raises(ValueError, match='schema'):
        environment.act('desktop.type', {'observation_id': 'latest', 'text': 'x', 'command': 'shell'})
    with pytest.raises(ValueError, match='schema'):
        environment.act('desktop.shell', {})


def test_guest_cannot_be_rebound_to_another_vm(tmp_path, monkeypatch):
    environment = vm_ui.VMEnvironment(TASKS['gui-memo'], tmp_path)
    environment.run = 'expected'
    monkeypatch.setattr(vm, 'active', lambda *args: {'running': True, 'mode': 'login', 'run': 'another'})
    monkeypatch.setattr(vm, 'ssh', lambda *args, **kw: pytest.fail('Must not send to account/host surfaces'))
    with pytest.raises(RuntimeError, match='fallback is forbidden'):
        environment.rpc({'kind': 'observe'})


def test_visual_observations_attach_pixels_semantic_observations_stay_text():
    observation = {'result': {'image_input': True, 'screenshot_path': '/owned/task.png'}}
    message = vm_ui.observation_message(observation)
    assert message['images'] == ['/owned/task.png']
    assert vm_ui.observation_message({'worker_observation': observation})['images'] == message['images']
    assert 'images' not in vm_ui.observation_message({'result': {'image_input': False}})
    assert 'images' not in vm_ui.observation_message({'result': 'source code text'})
    assert 'images' not in vm_ui.observation_message({'result': ['solution.py']})


def test_grader_ignores_guest_success_boolean(tmp_path, monkeypatch):
    task = TASKS['gui-versions']
    environment = vm_ui.VMEnvironment(task, tmp_path)
    state = {'success': True, 'saved': True, 'values': {}, 'last_saved': {}, 'source_sha256': 'forged', 'artifacts': {}}
    monkeypatch.setattr(environment, 'rpc', lambda _: state)
    assert not any(v['passed'] for v in environment.verify().values())


def test_all_ui_expected_values_stay_out_of_public_packet():
    assert {d: sum(TASKS[t].domain == d for t in suite.DEFAULT_TASKS) for d in suite.DOMAINS} == {
        'coding': 4, 'browser': 4, 'desktop': 4}
    for task in TASKS.values():
        if task.suite == 'ui-1':
            assert 'expected' not in task.initial and 'expected' not in task.public_packet()
            assert len(task.fields) == 3 and set(task.fields) == set(task.expected)


def test_full_effort_matrix_preparation_never_invokes_models(tmp_path, monkeypatch):
    monkeypatch.setattr(suite.Provider, 'complete', lambda *a, **k: pytest.fail('Preparation invoked a model'))
    monkeypatch.setattr(suite.vm, 'home', lambda: tmp_path)
    (tmp_path / 'baseline.json').write_text('{"sha256":"clean"}')
    document = suite.prepare(tmp_path / 'plan', subscriptions_names(), ('low', 'medium', 'high'))
    assert len(document['config']['models']) == 18
    assert len(document['rows']) == 3456
    assert document['armed'] is False
    restored, batch = suite.read_plan(tmp_path / 'plan')
    assert len(batch.task_ids) == 12 and restored['plan_hash'] == document['plan_hash']


def subscriptions_names():
    return ('terra', 'sol', 'haiku', 'opus', 'hydrogen', 'argon')


def test_google_visual_is_blocked_before_vm_launch_or_model_delivery(tmp_path, monkeypatch):
    monkeypatch.setattr(suite.vm, 'home', lambda: tmp_path)
    (tmp_path / 'baseline.json').write_text('{"sha256":"clean"}')
    suite.prepare(tmp_path / 'plan', ('hydrogen',), ('low',), pairing='solo')
    monkeypatch.setattr(suite.vm, 'start', lambda *a, **k: pytest.fail('Unsupported transport booted'))
    from datetime import UTC, datetime, timedelta
    with pytest.raises(SafetyError, match='text-only'):
        suite.run(tmp_path / 'plan', tmp_path / 'run', (datetime.now(UTC) + timedelta(minutes=5)).isoformat(), 1, 4, 100000)


def test_one_shared_row_plan_can_include_all_three_domains():
    batch = Batch.from_dict({'name': 'all-types', 'models': [
        {'id': 'fixture', 'provider': 'scripted', 'model': 'fixture', 'family': 'synthetic'}],
        'task_ids': ['code-clamp', 'web-invoices', 'gui-versions'], 'backend': 'vm', 'mode': 'synthetic'})
    assert {TASKS[t].domain for t in batch.task_ids} == {'coding', 'browser', 'desktop'}


def test_claude_image_stream_keeps_one_turn_usage_and_rejects_native_tools():
    from ai4swe import subscriptions
    from ai4swe.providers import ProviderError
    events = [{'type': 'system', 'subtype': 'init', 'tools': [], 'mcp_servers': []},
              {'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': '{"code":"123456"}'}]}},
              {'type': 'result', 'subtype': 'success', 'is_error': False, 'num_turns': 1,
               'permission_denials': [], 'modelUsage': {'claude-haiku-5-5': {}},
               'result': '{"code":"123456"}', 'usage': {'input_tokens': 100, 'output_tokens': 10}}]
    ui_event = {'type': 'system', 'subtype': 'ui_invalidate', 'event': 'ui.render', 'uuid': 'synthetic', 'session_id': 'synthetic'}
    def raw():
        return '\n'.join(json.dumps(e) for e in events)
    reply = subscriptions.parse_reply('claude-subscription', raw(), 'claude-haiku-5-5', 'low', strict=True)
    assert reply.input_tokens == 100 and reply.output_tokens == 10
    events.insert(0, ui_event)
    assert subscriptions.parse_reply('claude-subscription', raw(), 'claude-haiku-5-5', 'low', strict=True).output_tokens == 10
    events.pop(0)
    events.insert(1, ui_event)
    with pytest.raises(ProviderError, match='tool/event'):
        subscriptions.parse_reply('claude-subscription', raw(), 'claude-haiku-5-5', 'low', strict=True)
    events.pop(1)
    progress = {'type': 'system', 'subtype': 'thinking_tokens', 'estimated_tokens': 10, 'estimated_tokens_delta': 5,
                'session_id': 'synthetic', 'uuid': 'synthetic'}
    events.insert(1, progress)
    assert subscriptions.parse_reply('claude-subscription', raw(), 'claude-haiku-5-5', 'low', strict=True).output_tokens == 10
    progress['estimated_tokens'] = True
    with pytest.raises(ProviderError, match='tool/event'):
        subscriptions.parse_reply('claude-subscription', raw(), 'claude-haiku-5-5', 'low', strict=True)
    events.pop(1)
    events[1]['message']['content'] = [{'type': 'tool_use', 'name': 'Bash'}]
    with pytest.raises(ProviderError, match='tool/event'):
        subscriptions.parse_reply('claude-subscription', raw(), 'claude-haiku-5-5', 'low', strict=True)
    events[1]['message']['content'] = [{'type': 'text', 'text': '{}'}]
    events[-1]['num_turns'] = 2
    with pytest.raises(ProviderError, match='extra native turns'):
        subscriptions.parse_reply('claude-subscription', raw(), 'claude-haiku-5-5', 'low', strict=True)
