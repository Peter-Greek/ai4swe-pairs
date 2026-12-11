"""Dec 4 measurement controls: zero-usage 429 pauses, the Claude two-turn relaxation and run ordering.

No model, VM or network is used. Native outputs are copied from the UI-2 pilot evidence.
"""
import json
import time
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from ai4swe import engine, safety, subscriptions, suite, supervisor, vm_clients
from ai4swe.demo import demo_batch
from ai4swe.isolation import memory_canary
from ai4swe.providers import Provider, ProviderError, Reply, UsageLimitReached
from ai4swe.safety import PERMIT_ENV, ProviderPaused, SafetyError
from ai4swe.schema import Batch, canonical, plan, write_json

FIXTURES = Path(__file__).parent / 'fixtures/claude_native'
LIMIT = json.loads((FIXTURES / 'usage-limit-429.json').read_text(encoding='utf-8'))
TWO_TURNS = json.loads((FIXTURES / 'two-native-turns.json').read_text(encoding='utf-8'))
HAIKU, OPUS, HYDROGEN = subscriptions.reasoning_models(('haiku', 'opus', 'hydrogen'), ('low',))


def changed(stdout, **values):
    data = json.loads(stdout)
    data.update(values)
    return json.dumps(data)


@pytest.fixture
def ledger_permit(tmp_path, monkeypatch):
    """A subscription-profile permit whose admission checks are stubbed; only the ledger is real."""
    ledger = tmp_path / 'ledger.json'
    permit = {'profile': subscriptions.REASONING_PROFILE, 'ledger': str(ledger), 'max_requests': 50,
              'max_tokens': 50_000_000, 'native_overhead_tokens': 32768, 'native_max_turns': 3,
              'provider_pause_file': str(tmp_path / 'provider-pauses.json'),
              'not_after': (datetime.now(UTC) + timedelta(hours=1)).isoformat()}
    write_json(tmp_path / 'permit.json', permit)
    write_json(ledger, {'requests': 0, 'tokens': 0, 'unknown_usage': False, 'in_flight': False})
    monkeypatch.setenv(PERMIT_ENV, str(tmp_path / 'permit.json'))
    monkeypatch.setattr(safety, 'require_inference', lambda model, now=None: 3600.0)
    return tmp_path, permit, ledger


def test_usage_limit_signature_matches_only_the_proven_zero_usage_refusal():
    stdout = LIMIT['stdout']
    assert LIMIT['exit_code'] == 1
    assert subscriptions.claude_usage_limit(stdout) == "You've hit your 5-hour limit · resets 9:30am (UTC)"
    usage = json.loads(stdout)['usage']
    for variant in [changed(stdout, api_error_status=500), changed(stdout, api_error='overloaded'),
                    changed(stdout, modelUsage={'claude-haiku-5-5': {}}), changed(stdout, total_cost_usd=0.01),
                    changed(stdout, usage={**usage, 'output_tokens': 3}), changed(stdout, usage={**usage, 'input_tokens': None}),
                    changed(stdout, num_turns=2), changed(stdout, permission_denials=[{'tool_name': 'Bash'}]),
                    changed(stdout, result='Rate limited'), changed(stdout, is_error=False),
                    changed(stdout, api_error_origin='proxy'), stdout + '\n' + stdout, 'not json', '[]']:
        assert subscriptions.claude_usage_limit(variant) is None


def test_usage_limit_keeps_reservation_charged_pauses_provider_and_spares_others(ledger_permit, monkeypatch):
    root, permit, ledger = ledger_permit
    reservation = (HAIKU.context + 100 + 32768) * 3

    def refuse(*args):
        raise UsageLimitReached('limit', provider=HAIKU.provider, detail='resets 9:30am (UTC)')
    monkeypatch.setattr(Provider, '_complete', refuse)
    with pytest.raises(UsageLimitReached):
        Provider(HAIKU).complete([], 100, 1, 42)
    state = json.loads(ledger.read_text())
    assert state['unknown_usage'] is False and state['in_flight'] is False
    assert state['charged_reservation_tokens'] == reservation and state['usage_limit_calls'] == 1
    haiku = state['current_usage_by_model'][HAIKU.id]
    assert haiku == {'requests': 1, 'known_tokens': 0, 'conservative_charge': reservation,
                     'unknown_calls': 0, 'usage_limit_calls': 1}
    pauses = json.loads((root / 'provider-pauses.json').read_text())
    assert pauses['claude-subscription']['detail'] == 'resets 9:30am (UTC)'
    assert safety.paused_providers() == pauses
    # Every later call for the same provider (Haiku or Opus) is refused before delivery and not counted.
    for model in (HAIKU, OPUS):
        with pytest.raises(ProviderPaused, match='paused'):
            Provider(model).complete([], 100, 1, 42)
    assert json.loads(ledger.read_text())['requests'] == 1
    # Another provider continues normally.
    monkeypatch.setattr(Provider, '_complete', lambda *args: Reply('{}', 70, 30))
    Provider(HYDROGEN).complete([], 100, 1, 42)
    state = json.loads(ledger.read_text())
    assert state['requests'] == 2 and state['tokens'] == 100 and not state['unknown_usage']
    assert safety.charged_tokens(state) == 100 + reservation


def test_usage_limit_without_a_pause_file_keeps_the_conservative_unknown_stop(ledger_permit, monkeypatch):
    root, permit, ledger = ledger_permit
    write_json(root / 'permit.json', {k: v for k, v in permit.items() if k != 'provider_pause_file'})

    def refuse(*args):
        raise UsageLimitReached('limit', provider=HAIKU.provider, detail='x')
    monkeypatch.setattr(Provider, '_complete', refuse)
    with pytest.raises(UsageLimitReached):
        Provider(HAIKU).complete([], 100, 1, 42)
    state = json.loads(ledger.read_text())
    assert state['unknown_usage'] is True and state['current_usage_by_model'][HAIKU.id]['unknown_calls'] == 1
    assert not (root / 'provider-pauses.json').exists()


def test_model_outside_the_selected_rows_is_refused_before_delivery(ledger_permit, monkeypatch):
    root, permit, ledger = ledger_permit
    write_json(root / 'permit.json', {**permit, 'callable_models': [HAIKU.id]})
    monkeypatch.setattr(Provider, '_complete', lambda *args: pytest.fail('a non-admitted model was called'))
    with pytest.raises(SafetyError, match='not admitted'):
        Provider(OPUS).complete([], 100, 1, 42)
    assert json.loads(ledger.read_text())['requests'] == 0


def vm_call(tmp_path, monkeypatch, data, **permit_values):
    permit = {'cli_identities': {HAIKU.id: {'executable_sha256': 'pinned'}}, 'cli_runs': str(tmp_path / 'cli'),
              **permit_values}
    write_json(tmp_path / 'vm-permit.json', permit)
    monkeypatch.setenv(PERMIT_ENV, str(tmp_path / 'vm-permit.json'))
    monkeypatch.setattr(vm_clients, 'identity', lambda model: {'executable': '/usr/local/bin/claude',
                                                               'executable_sha256': 'pinned'})
    sent = []
    monkeypatch.setattr(vm_clients, 'remote', lambda packet, timeout=40: sent.append(packet) or data)
    messages = [{'role': 'system', 'content': 'Return one JSON action.'}, {'role': 'user', 'content': '{}'}]
    try:
        return vm_clients.complete(HAIKU, messages, 100, 30)
    finally:
        assert len(sent) == 1
        argv = sent[0]['argv']
        assert argv[argv.index('--tools') + 1] == ''


def test_vm_client_raises_usage_limit_only_for_the_exact_signature_with_opt_in(tmp_path, monkeypatch):
    pause = {'provider_pause_file': str(tmp_path / 'pauses.json')}
    with pytest.raises(UsageLimitReached) as caught:
        vm_call(tmp_path, monkeypatch, {'exit_code': 1, 'stdout': LIMIT['stdout']}, **pause)
    assert caught.value.provider == 'claude-subscription' and 'resets 9:30am' in caught.value.detail
    bad = changed(LIMIT['stdout'], usage={**json.loads(LIMIT['stdout'])['usage'], 'output_tokens': 4})
    for data, values in [({'exit_code': 1, 'stdout': bad}, pause), ({'exit_code': 1, 'stdout': LIMIT['stdout']}, {})]:
        with pytest.raises(ProviderError) as caught:
            vm_call(tmp_path, monkeypatch, data, **values)
        assert not isinstance(caught.value, UsageLimitReached) and caught.value.native_usage is None


def test_two_native_turns_are_a_charged_protocol_violation_only_when_opted_in():
    stdout = TWO_TURNS['stdout']
    args = ('claude-subscription', stdout, 'claude-haiku-5-5', 'low')
    with pytest.raises(ProviderError, match='extra native turns'):
        subscriptions.parse_reply(*args, strict=True)
    reply = subscriptions.parse_reply(*args, strict=True, recoverable_extra_turn=True)
    assert reply.protocol_violation == 'claude-extra-native-turn' and reply.native_turns == 2
    assert (reply.input_tokens, reply.output_tokens) == (13139, 310)
    assert json.loads(reply.text)['name'] == 'browser.click'
    usage = json.loads(stdout)['usage']
    for variant in [changed(stdout, num_turns=3), changed(stdout, permission_denials=[{'tool_name': 'Bash'}]),
                    changed(stdout, is_error=True), changed(stdout, subtype='error_max_turns'),
                    changed(stdout, usage={**usage, 'server_tool_use': {'web_search_requests': 1, 'web_fetch_requests': 0}}),
                    changed(stdout, subagent_stats={'spawned': 1}),
                    changed(stdout, modelUsage={'claude-opus-5-5': {}})]:
        with pytest.raises(ProviderError):
            subscriptions.parse_reply('claude-subscription', variant, 'claude-haiku-5-5', 'low', strict=True,
                                      recoverable_extra_turn=True)
    # Not strict, or a structured schema route: the relaxation never applies.
    with pytest.raises(ProviderError):
        subscriptions.parse_reply(*args, recoverable_extra_turn=True)
    one = subscriptions.parse_reply('claude-subscription', changed(stdout, num_turns=1), 'claude-haiku-5-5', 'low',
                                    strict=True, recoverable_extra_turn=True)
    assert one.protocol_violation == ''


def test_vm_client_relaxes_two_turns_only_with_the_run_opt_in(tmp_path, monkeypatch):
    data = {'exit_code': 0, 'stdout': TWO_TURNS['stdout']}
    reply = vm_call(tmp_path, monkeypatch, data, claude_two_turn_recoverable=True)
    assert reply.protocol_violation == 'claude-extra-native-turn'
    with pytest.raises(ProviderError, match='extra native turns') as caught:
        vm_call(tmp_path, monkeypatch, data)
    assert caught.value.native_usage == (13139, 310)


class Script:
    def __init__(self, replies):
        self.replies = iter(replies)

    def complete(self, *args):
        value = next(self.replies)
        if isinstance(value, BaseException):
            raise value
        return value


def solo(batch):
    return next(r for r in plan(batch) if r['condition'] == 'solo-a')


def test_engine_does_not_execute_a_protocol_violation_and_asks_again(tmp_path):
    batch = demo_batch(1, task_ids=['web-contact'])
    tool = canonical({'type': 'tool', 'name': 'browser.click', 'arguments': {'name': 'Save'}})
    done = canonical({'type': 'done', 'summary': 'finished'})
    replies = [Reply(tool, 100, 10, protocol_violation='claude-extra-native-turn', native_turns=2), Reply(done, 50, 5)]
    result = engine.run_one(batch, solo(batch), tmp_path / 'run', lambda model: Script(list(replies)))
    assert result['status'] == 'completed' and result['tool_calls'] == 0 and result['turns'] == 2
    assert result['tokens'] == 165 and result['token_usage_complete']
    events = [json.loads(x) for x in (tmp_path / 'run/trajectory.jsonl').read_text().splitlines()]
    errors = [e for e in events if e['event'] == 'protocol_error']
    assert len(errors) == 1 and errors[0]['violation'] == 'claude-extra-native-turn'
    assert not any(e['event'] == 'tool_request' for e in events)
    request = [e for e in events if e['event'] == 'model_request'][1]
    assert 'extra native turn' in request['messages'][-1]['content']


@pytest.mark.parametrize('failure', [UsageLimitReached('limit', provider='claude-subscription', detail='x'),
                                     ProviderPaused('paused')])
def test_engine_marks_usage_limit_stops_as_infrastructure_interrupted(tmp_path, failure):
    batch = demo_batch(1, task_ids=['web-contact'])
    result = engine.run_one(batch, solo(batch), tmp_path / 'run', lambda model: Script([failure]))
    assert result['status'] == 'infrastructure_interrupted' and not result['success']
    assert type(failure).__name__ in result['error']


def ui2_batch():
    return Batch('ui2-controls', (HAIKU, HYDROGEN), ('b2-invoices-1',), repeats=1, mode='pilot', backend='vm',
                 pairing='cross-model', limits=suite.UI2_LIMITS)


@pytest.fixture
def fake_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(safety, 'validate_execution', lambda batch: None)
    monkeypatch.setattr(Provider, 'identity', lambda self: {'test': True})
    ran = []

    def fake(batch, row, root, factory, cancel):
        ran.append(row['run_id'])
        result = {**row, 'success': True, 'status': 'completed'}
        write_json(Path(root) / 'result.json', result)
        return result
    monkeypatch.setattr(supervisor, 'supervised_run', fake)
    return ran


def test_run_batch_follows_selection_order_and_skips_paused_provider_rows(tmp_path, monkeypatch, fake_rows):
    batch = ui2_batch()
    ids = {r['condition']: r['run_id'] for r in plan(batch)}
    order = [ids['solo-hydrogen-low'], ids['haiku-low-leads-hydrogen-low'], ids['solo-haiku-low'],
             ids['hydrogen-low-leads-haiku-low']]
    write_json(tmp_path / 'pauses.json', {'claude-subscription': {'detail': 'resets 9:30am (UTC)'}})
    write_json(tmp_path / 'permit.json', {'provider_pause_file': str(tmp_path / 'pauses.json'),
                                          'not_after': (datetime.now(UTC) + timedelta(hours=2)).isoformat()})
    monkeypatch.setenv(PERMIT_ENV, str(tmp_path / 'permit.json'))
    results = engine.run_batch(batch, tmp_path / 'batch', selected_run_ids=list(reversed(order)))
    assert fake_rows == [ids['solo-hydrogen-low']] and len(results) == 1
    skipped = json.loads((tmp_path / 'batch/skipped-paused.json').read_text())
    assert [s['run_id'] for s in skipped] == [order[3], order[2], order[1]]
    assert all(not (tmp_path / 'batch/attempts' / s['run_id']).exists() for s in skipped)
    # Without a pause, the given order is followed exactly.
    write_json(tmp_path / 'pauses.json', {})
    fake_rows.clear()
    engine.run_batch(batch, tmp_path / 'batch2', selected_run_ids=order)
    assert fake_rows == order


def test_run_batch_does_not_start_a_row_the_permit_window_could_cut_short(tmp_path, monkeypatch, fake_rows):
    batch = ui2_batch()
    write_json(tmp_path / 'permit.json', {'not_after': (datetime.now(UTC) + timedelta(minutes=16)).isoformat()})
    monkeypatch.setenv(PERMIT_ENV, str(tmp_path / 'permit.json'))
    assert engine.run_batch(batch, tmp_path / 'batch') == [] and fake_rows == []
    stop = json.loads((tmp_path / 'batch/window-stop.json').read_text())
    assert stop['needed'] == 900 + engine.WINDOW_START_MARGIN_SECONDS
    write_json(tmp_path / 'permit.json', {'not_after': (datetime.now(UTC) + timedelta(minutes=18)).isoformat()})
    engine.run_batch(batch, tmp_path / 'batch2', max_trials=1)
    assert len(fake_rows) == 1


def test_suite_run_probes_only_selected_models_and_continues_after_a_paused_probe(tmp_path, monkeypatch):
    monkeypatch.setattr(suite.vm, 'home', lambda: tmp_path)
    (tmp_path / 'baseline.json').write_text('{"sha256":"clean"}')
    document = suite.prepare(tmp_path / 'plan', ('luna', 'haiku', 'hydrogen', 'opus'), ('low',), ('browser',),
                             pairing='cross-model', tasks=['b2-invoices-1'])
    ids = {r['condition']: r['run_id'] for r in document['rows']}
    select = [ids['solo-hydrogen-low'], ids['solo-haiku-low'], ids['luna-low-leads-hydrogen-low']]
    account = {'running': True, 'mode': 'login', 'run': str(tmp_path / 'run-x'), 'deadline_epoch': time.time() + 3600}
    monkeypatch.setattr(suite.vm, 'active', lambda *a, **k: account)
    monkeypatch.setattr(suite.vm, 'ssh', lambda *a, **k: {'exit_code': 0})
    monkeypatch.setattr(suite.vm_clients, 'deploy', lambda: 'hash')
    monkeypatch.setattr(suite.vm_clients, 'identity', lambda m: {'synthetic': True})
    monkeypatch.setattr(suite, 'readiness', lambda full=False: {})
    probed = []

    def canary(model, provider, root):
        probed.append(model.id)
        if model.id == 'haiku-low':
            raise UsageLimitReached('limit', provider=model.provider, detail='resets 9:30am (UTC)')
        return {'passed': True}
    monkeypatch.setattr(suite, 'memory_canary', canary)
    seen = {}

    def capture(batch, root, **kwargs):
        import os
        seen['permit'] = json.loads(Path(os.environ[PERMIT_ENV]).read_text())
        seen['select'] = kwargs['selected_run_ids']
        return []
    monkeypatch.setattr(suite.engine, 'run_batch', capture)
    monkeypatch.setattr(suite, 'report', lambda root: None)
    result = suite.run(tmp_path / 'plan', tmp_path / 'out', (datetime.now(UTC) + timedelta(minutes=30)).isoformat(),
                       3, 50, 5_000_000, select=select)
    assert result['fatal'] is None and probed == ['luna-low', 'haiku-low', 'hydrogen-low']
    permit = seen['permit']
    assert permit['callable_models'] == ['luna-low', 'haiku-low', 'hydrogen-low']
    assert permit['claude_two_turn_recoverable'] is True
    assert permit['provider_pause_file'] == str((tmp_path / 'out/provider-pauses.json').resolve())
    assert seen['select'] == select
    haiku = json.loads((tmp_path / 'out/haiku-low-memory-probe.json').read_text())
    assert haiku['passed'] is False and haiku['provider_paused'] == 'claude-subscription'


def test_memory_probe_rejects_a_protocol_violation(tmp_path):
    class Violating:
        def complete(self, messages, *args):
            nonce = messages[1]['content'].split('nonce ')[1].split('.')[0]
            return Reply(canonical({'type': 'done', 'summary': nonce}), 10, 5, protocol_violation='claude-extra-native-turn')
    with pytest.raises(ProviderError, match='extra native turns'):
        memory_canary(HAIKU, Violating(), tmp_path)
    assert asdict(Reply('x', 1, 1))['protocol_violation'] == ''


def test_soft_pause_lets_running_calls_finish_skips_new_rows_and_a_429_hardens_it(ledger_permit, monkeypatch, fake_rows):
    root, permit, ledger = ledger_permit
    write_json(root / 'provider-pauses.json', {'claude-subscription': {'detail': 'gauge pause', 'soft': True}})
    monkeypatch.setattr(Provider, '_complete', lambda *args: Reply('{}', 70, 30))
    Provider(HAIKU).complete([], 100, 1, 42)  # an in-progress workflow may still finish its calls
    batch = ui2_batch()
    ids = {r['condition']: r['run_id'] for r in plan(batch)}
    engine.run_batch(batch, root / 'batch', selected_run_ids=[ids['solo-haiku-low'], ids['solo-hydrogen-low']])
    assert fake_rows == [ids['solo-hydrogen-low']]

    def refuse(*args):
        raise UsageLimitReached('limit', provider=HAIKU.provider, detail='resets 9:30am (UTC)')
    monkeypatch.setattr(Provider, '_complete', refuse)
    with pytest.raises(UsageLimitReached):
        Provider(HAIKU).complete([], 100, 1, 42)
    pause = json.loads((root / 'provider-pauses.json').read_text())['claude-subscription']
    assert 'soft' not in pause and pause['detail'] == 'resets 9:30am (UTC)'
    with pytest.raises(ProviderPaused):
        Provider(OPUS).complete([], 100, 1, 42)
