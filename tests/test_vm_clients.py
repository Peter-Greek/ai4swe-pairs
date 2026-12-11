"""VM transport admission and native isolation checks; no model inference."""
import hashlib
import json
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace

import pytest

from ai4swe import subscriptions, vm_clients, vm_study
from ai4swe.providers import ProviderError
from ai4swe.safety import SafetyError
from ai4swe.schema import write_json


def account(used=91):
    return {'auth_type': 'chatgpt', 'plan': 'plus', 'quota': {
        'primary': {'usedPercent': 20}, 'secondary': {'usedPercent': used},
        'credits': {'hasCredits': False, 'unlimited': False}, 'spendControlReached': False}}


def test_limited_remaining_allowance_needs_explicit_ceiling():
    with pytest.raises(ProviderError, match='quota ceiling'):
        subscriptions.check_codex_account(account())
    subscriptions.check_codex_account(account(), 95)
    with pytest.raises(ProviderError, match='quota ceiling'):
        subscriptions.check_codex_account(account(95), 95)
    for invalid in [96, 100, True, 95.0]:
        with pytest.raises(ProviderError, match='headroom'):
            subscriptions.check_codex_account(account(), invalid)
    with pytest.raises(ProviderError, match='quota ceiling'):
        subscriptions.check_codex_account(account(True), 95)


def test_relaxed_ceiling_does_not_admit_paid_or_unknown_routes():
    for field, value in [('hasCredits', True), ('hasCredits', None), ('unlimited', True)]:
        data = account()
        data['quota']['credits'][field] = value
        with pytest.raises(ProviderError, match='overflow'):
            subscriptions.check_codex_account(data, 95)


@pytest.mark.parametrize('state', [None, {'running': False},
    {'running': True, 'mode': 'benchmark', 'run': 'wrong'},
    {'running': True, 'mode': 'login', 'run': 'wrong'}])
def test_missing_or_replaced_vm_cannot_fall_back_to_host(monkeypatch, state):
    monkeypatch.setenv(vm_clients.VM_ENV, 'expected')
    monkeypatch.setattr(vm_clients, 'active', lambda _: state)
    with pytest.raises(ProviderError, match='no host fallback'):
        vm_clients.session()


def test_remote_payload_stays_on_stdin(monkeypatch):
    monkeypatch.setattr(vm_clients, 'session', lambda: {})
    calls = []

    def fake_ssh(root, command, **kwargs):
        calls.append((command, kwargs))
        return {'exit_code': 0, 'stdout': '{"exit_code":0}', 'stderr': ''}

    monkeypatch.setattr(vm_clients, 'ssh', fake_ssh)
    packet = {'op': 'turn', 'stdin': 'untrusted `$(content)`; text'}
    assert vm_clients.remote(packet) == {'exit_code': 0}
    assert calls[0][0] == 'sudo -u research -H /usr/bin/python3 ' + vm_clients.WORKER
    assert json.loads(calls[0][1]['data']) == packet
    # 8 MB since Dec 7: a 128K-token Haiku probe call can return about 2.5 MB of stream evidence.
    assert calls[0][1]['output_limit'] == 8_000_000


def test_per_model_cap_and_frozen_worker_checked_before_call(tmp_path, monkeypatch):
    import shutil

    import psutil
    model = subscriptions.reasoning_models(names=('terra',), efforts=('low',))[0]
    monkeypatch.setenv(vm_clients.QUOTA_ENV, '95')
    monkeypatch.setattr(vm_clients, 'session', lambda: {'run': 'expected'})
    monkeypatch.setattr(psutil, 'virtual_memory', lambda: SimpleNamespace(available=16 * 1024**3))
    monkeypatch.setattr(shutil, 'disk_usage', lambda _: SimpleNamespace(free=100 * 1024**3))
    ledger = tmp_path / 'ledger.json'
    write_json(ledger, {'current_usage_by_model': {model.id: {'requests': 8}}})
    permit = {'ledger': str(ledger), 'max_requests': 18, 'max_requests_by_model': {model.id: 8},
              'codex_quota_ceiling': 95, 'cli_identities': {model.id: {
                  'transport': 'vm', 'vm_session': 'expected',
                  'worker_sha256': hashlib.sha256(vm_clients.worker_source().encode()).hexdigest()}}}
    with pytest.raises(SafetyError, match='Per-model request cap'):
        vm_clients.validate(model, permit)
    write_json(ledger, {'current_usage_by_model': {}})
    vm_clients.validate(model, permit)
    permit['cli_identities'][model.id]['worker_sha256'] = 'changed'
    with pytest.raises(SafetyError, match='bridge changed'):
        vm_clients.validate(model, permit)
    monkeypatch.setenv(vm_clients.QUOTA_ENV, '80')
    with pytest.raises(SafetyError, match='quota ceiling changed'):
        vm_clients.validate(model, permit)


@pytest.mark.parametrize('provider', ['claude-subscription', 'codex-subscription'])
def test_guest_rejects_missing_isolation_before_starting_process(monkeypatch, provider):
    import io
    import runpy
    import sys
    bridge = runpy.run_path(str(Path(vm_clients.__file__).parent / 'assets/vm-study-client.py'))
    monkeypatch.setattr('shutil.which', lambda _: '/trusted/client')
    monkeypatch.setattr(sys, 'stdin', io.StringIO(json.dumps({
        'op': 'turn', 'provider': provider, 'argv': ['/trusted/client'], 'stdin': 'no submission'})))
    with pytest.raises(ValueError, match='isolation flags missing'):
        bridge['main']()


def test_public_trial_plan_covers_four_types_and_both_pair_directions():
    assert {row[0] for row in vm_study.ROWS} == {
        'reason-portfolio', 'reason-route', 'reason-ledger', 'reason-packages'}
    assert ('reason-portfolio', 'terra-low', 'haiku-low') in vm_study.ROWS
    assert ('reason-portfolio', 'haiku-low', 'terra-low') in vm_study.ROWS
    for model in subscriptions.reasoning_models(names=('terra', 'haiku'), efforts=('low',)):
        assert asdict(model)['key_env'] == ''


def test_diagnostic_carry_preserves_charges_and_never_admits_unknown_delivery(tmp_path, monkeypatch):
    from ai4swe import vm
    models = {m.id: m for m in subscriptions.reasoning_models(names=('terra', 'haiku'), efforts=('low',))}
    monkeypatch.setattr(vm_study, 'active', lambda _: {'run': 'same-vm'})
    monkeypatch.setattr(vm, 'active', lambda _: {'run': 'same-vm'})
    write_json(tmp_path / 'plan.json', {'protocol': 'vm-two-phase-coding-v1',
                                      'models': {n: asdict(m) for n, m in models.items()}})
    write_json(tmp_path / 'permit.json', {'armed': False, 'revoked': True,
        'not_after': '2026-11-17T10:00:00+00:00',
        'cli_identities': {n: {'vm_session': 'same-vm'} for n in models}})
    write_json(tmp_path / 'completion.json', {
        'fatal': 'ProviderError: Claude attempted extra native turns/tools; calibration stopped'})
    original = {'requests': 5, 'tokens': 100, 'reserved_tokens': 69632,
                'unknown_usage': True, 'in_flight': False}
    write_json(tmp_path / 'ledger.json', original)
    for name, model in models.items():
        for number in range(3 if name == 'haiku-low' else 2):
            if name == 'terra-low':
                raw = json.dumps({'type': 'turn.completed', 'usage': {'input_tokens': 10, 'output_tokens': 2}})
            else:
                native = {'subtype': 'success', 'is_error': False, 'num_turns': 2 if number == 2 else 1,
                          'permission_denials': [], 'terminal_reason': 'completed',
                          'subagent_stats': {'spawned': 0}, 'modelUsage': {model.model: {}},
                          'usage': {'input_tokens': 10, 'output_tokens': 2,
                                    'cache_creation_input_tokens': 0, 'cache_read_input_tokens': 0}}
                raw = json.dumps(native)
            write_json(tmp_path / 'cli' / (name + '-' + str(number)) / 'native.json',
                       {'exit_code': 0, 'stdout': raw})
        for suffix, summary in [('a', 'canary-test'), ('b', 'unavailable')]:
            write_json(tmp_path / (name + '-isolation-' + suffix + '.json'),
                       {'text': json.dumps({'type': 'done', 'summary': summary})})
    carried, evidence, _ = vm_study.diagnostic_carry(tmp_path, models)
    assert carried['requests'] == 5 and carried['tokens'] == 69732
    assert evidence['known_tokens'] == 60 and evidence['conservative_charge'] == 69732
    assert json.loads((tmp_path / 'ledger.json').read_text()) == original
    bad = tmp_path / 'cli/haiku-low-2/native.json'
    envelope = json.loads(bad.read_text())
    native = json.loads(envelope['stdout'])
    del native['usage']['output_tokens']
    write_json(bad, {**envelope, 'stdout': json.dumps(native)})
    with pytest.raises(SafetyError, match='usage is unknown'):
        vm_study.diagnostic_carry(tmp_path, models)


@pytest.mark.parametrize('thinking', [None, 'off'])
def test_guest_thinking_off_changes_only_claude_thinking_switches(monkeypatch, thinking):
    import io
    import os
    import runpy
    import subprocess
    import sys
    bridge = runpy.run_path(str(Path(vm_clients.__file__).parent / 'assets/vm-study-client.py'))
    model = subscriptions.reasoning_models(names=('haiku',), efforts=('low',))[0]
    schema = {'type': 'object', 'properties': {'source': {'type': 'string'}}, 'required': ['source'],
              'additionalProperties': False}
    argv, stdin = subscriptions.command(model, '/trusted/client', 'prompt', None, 128000, response_schema=schema)
    seen = []

    class Started(Exception):
        pass

    def fake_popen(args, **_):
        seen.append(args)
        raise Started

    monkeypatch.setattr('shutil.which', lambda _: '/trusted/client')
    monkeypatch.setattr(os, 'getuid', lambda: 1000, raising=False)
    monkeypatch.setattr(subprocess, 'Popen', fake_popen)
    monkeypatch.setattr(subprocess, 'run', lambda *a, **k: None)
    packet = {'op': 'turn', 'provider': 'claude-subscription', 'argv': argv, 'stdin': stdin, 'timeout': 2700,
              'max_output': 128000, 'unit': 'ai4swe-call-' + '0' * 32, 'response_schema': schema}
    if thinking:
        packet['thinking'] = thinking
    monkeypatch.setattr(sys, 'stdin', io.StringIO(json.dumps(packet)))
    with pytest.raises(Started):
        bridge['main']()
    args = seen[0]
    start = args.index('-i') + 1
    end = args.index('/trusted/client')
    env = dict(item.split('=', 1) for item in args[start:end])
    native = args[end:]
    settings = json.loads(native[native.index('--settings') + 1])
    assert 'RuntimeMaxSec=2700' in args and env['CLAUDE_CODE_MAX_OUTPUT_TOKENS'] == '128000'
    assert native[:native.index('--settings')] == argv[:argv.index('--settings')]
    if thinking == 'off':
        assert env['MAX_THINKING_TOKENS'] == '0' and env['CLAUDE_CODE_DISABLE_THINKING'] == '1'
        assert settings == {'autoMemoryEnabled': False, 'alwaysThinkingEnabled': False}
    else:
        assert 'MAX_THINKING_TOKENS' not in env and 'CLAUDE_CODE_DISABLE_THINKING' not in env
        assert native == argv and settings == {'autoMemoryEnabled': False}
