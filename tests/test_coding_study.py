"""Prospective ordering, accounting quarantine and admission without any real calls."""
import json
from collections import Counter
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

import pytest

from ai4swe import coding_study as study
from ai4swe import vm_clients
from ai4swe.providers import ProviderError
from ai4swe.schema import digest, write_json


def test_prospective_order_balances_all_tasks_and_directed_conditions():
    rows = study.make_rows(3)
    assert len(rows) == 108 and rows == study.make_rows(3)
    assert len({r['cell_id'] for r in rows}) == len(rows)
    counts = Counter((r['task_id'], r['condition']) for r in rows)
    assert len(counts) == 36 and set(counts.values()) == {3}
    assert {r['task_id'] for r in rows} == {'measure-' + n for n in ('portfolio', 'route', 'ledger', 'packages')}
    for i in range(0, len(rows), 9):
        assert len({r['condition'] for r in rows[i:i + 9]}) == 9


@pytest.fixture
def collection(tmp_path, monkeypatch):
    monkeypatch.setattr(study.engine, 'source_hash', lambda: 'frozen')
    monkeypatch.setattr(study, 'suite_hash', lambda: 'suite')
    variants = study.models()
    mids = [m.id for m in variants]
    rows = [dict(task_id='measure-route', repeat=1, leader=a, worker=b, cell_id=str(i))
            for i, (a, b) in enumerate([(None, mids[0]), (mids[1], mids[0]),
                                       (None, mids[1]), (None, mids[2])])]
    plan = dict(version=study.VERSION, data_role='prospective-measurement', rows=rows,
        source_hash='frozen', suite_hash='suite', max_tokens=6000000, max_requests=100,
        model_token_allocations={m: 2000000 for m in mids},
        deadline=(datetime.now(UTC) + timedelta(hours=1)).isoformat())
    plan['plan_hash'] = digest(plan)
    write_json(tmp_path / 'plan.json', plan)
    account = {'run': 'existing-user-session', 'running': True, 'mode': 'login',
               'deadline_epoch': (datetime.now(UTC) + timedelta(hours=2)).timestamp()}
    monkeypatch.setattr(study.vm, 'active', lambda _: account)
    monkeypatch.setattr(study, 'bind_account', lambda: account)
    monkeypatch.setattr(study.vm_clients, 'identity', lambda model: {'model': model.id})
    monkeypatch.setattr(study.vm, 'home', lambda: tmp_path)
    monkeypatch.setattr(study.vm, 'start', lambda *a, **k: pytest.fail('must not replace live account VM'))
    monkeypatch.setattr(study.vm, 'request', lambda *a, **k: pytest.fail('must not stop user account VM'))
    monkeypatch.setattr(study, 'report', lambda *a: None)
    delivered = []

    @contextmanager
    def scope(folder, selected, *args):
        folder.mkdir(parents=True)
        unknown = selected[0].id == mids[0]
        usage = {selected[0].id: {'requests': 1, 'known_tokens': 0 if unknown else 20,
                  'conservative_charge': study.RESERVE if unknown else 20, 'unknown_calls': int(unknown)}}
        write_json(folder / 'ledger.json', {'current_usage_by_model': usage, 'unknown_usage': unknown})
        write_json(folder / 'permit.json', {'armed': False, 'revoked': True})
        yield

    def run_batch(batch, folder, selected_run_ids):
        assert len(selected_run_ids) == 1
        row = next(r for r in study.plan(batch) if r['run_id'] == selected_run_ids[0])
        delivered.append(row['worker'])
        assert batch.protocol == study.coding_protocol.VERSION and batch.backend == 'vm'
        return [{**row, 'status': 'error' if row['worker'] == mids[0] else 'completed',
                 'success': row['worker'] != mids[0], 'checks': {'public': {'passed': True}}}]

    monkeypatch.setattr(study, 'scope', scope)
    monkeypatch.setattr(study.engine, 'run_batch', run_batch)
    return tmp_path, mids, delivered


def test_unknown_account_is_quarantined_without_replay_or_stopping_healthy_accounts(collection):
    folder, mids, delivered = collection
    result = study.run(folder)
    assert delivered == mids
    assert set(result['retired_models']) == {mids[0]}
    assert result['usage_by_model'][mids[0]]['conservative_charge'] == study.RESERVE
    assert result['usage_by_model'][mids[0]]['unknown_calls'] == 1
    assert result['attempted'] == 3 and len(result['skipped']) == 1
    assert result['baseline_gate'] is None and result['remaining'] == 0
    with pytest.raises(study.SafetyError, match='replayed'):
        study.run(folder)


def test_stop_file_prevents_delivery_before_any_cell(collection):
    folder, _, delivered = collection
    (folder / 'STOP').write_text('stop')
    result = study.run(folder)
    assert delivered == [] and result['attempted'] == 0 and result['remaining'] == 4


def test_failed_or_stale_baseline_cannot_freeze_measurement_plan(tmp_path, monkeypatch):
    baseline = tmp_path / 'baseline'
    monkeypatch.setattr(study.engine, 'source_hash', lambda: 'current')
    for proof in [{'baseline_gate': False, 'source_hash': 'current'},
                  {'baseline_gate': True, 'source_hash': 'old'}]:
        write_json(baseline / 'completion.json', proof)
        with pytest.raises(study.SafetyError, match='baseline'):
            study.prepare(tmp_path / 'unarmed', baseline)
    assert not (tmp_path / 'unarmed').exists()


def test_reused_controller_pid_blocks_before_native_delivery(monkeypatch):
    import os

    import psutil
    monkeypatch.setenv(vm_clients.QUOTA_ENV, '80')
    permit = {'controller_owner': {'pid': os.getpid(), 'created': psutil.Process().create_time() - 50}}
    with pytest.raises(ProviderError, match='ownership changed'):
        vm_clients.validate(study.models()[0], permit)


def test_source_tampering_stops_collection_before_any_admission(collection):
    folder, _, delivered = collection
    value = json.loads((folder / 'plan.json').read_text())
    value['max_tokens'] *= 2
    write_json(folder / 'plan.json', value)
    with pytest.raises(study.SafetyError, match='integrity'):
        study.run(folder)
    assert delivered == []


def test_account_specific_admission_failure_does_not_retire_its_healthy_partner(collection, monkeypatch):
    folder, mids, delivered = collection

    def identity(model):
        if model.id == mids[0]:
            raise ProviderError('quota ceiling reached')
        return {}

    monkeypatch.setattr(study.vm_clients, 'identity', identity)
    value = study.run(folder)
    assert delivered == mids[1:]
    assert set(value['retired_models']) == {mids[0]}
    assert len(value['skipped']) == 2


def test_only_exact_blocked_nonexistent_test_with_terminal_accounting_is_a_safe_model_failure(tmp_path):
    from test_native_coding_protocol import stream

    folder = tmp_path / 'cell'
    native = folder / 'cli/haiku-medium-one'
    native.mkdir(parents=True)
    identity = {'provider': 'claude-subscription', 'requested_model': 'claude-haiku-5-5', 'effort': 'medium'}
    write_json(native / 'request.json', {'identity': identity})
    for violation in [None, 'Bash', 'different_error', 'missing_usage', 'mcp']:
        events = stream()
        events[1]['message']['content'] = [{'type': 'tool_use', 'id': 'format-1', 'name': 'code.test', 'input': {}}]
        events[2]['message']['content'][0]['content'] = '<tool_use_error>Error: No such tool available: code.test</tool_use_error>'
        events[-1].update(subtype='error_max_turns', is_error=True, num_turns=3)
        if violation == 'Bash':
            events[1]['message']['content'][0]['name'] = 'Bash'
        elif violation == 'different_error':
            events[2]['message']['content'][0]['content'] = 'Command completed successfully'
        elif violation == 'missing_usage':
            del events[-1]['usage']
        elif violation == 'mcp':
            events[0]['mcp_servers'] = ['unexpected']
        write_json(native / 'native.json', {'exit_code': 1, 'stdout': '\n'.join(map(json.dumps, events))})
        assert study.safely_blocked_test_call(folder, 'haiku-medium') is (violation is None)


def test_protocol_fingerprint_protects_prompts_permits_and_budgets_but_separates_coordinator(tmp_path):
    import shutil
    from pathlib import Path

    base = tmp_path / 'source'
    shutil.copytree(Path(study.__file__).parent, base, ignore=shutil.ignore_patterns('__pycache__'))
    initial = study.protocol_fingerprint(base)
    file = base / 'coding_study.py'
    original = file.read_text(encoding='utf-8')
    file.write_text(original + '\n\ndef new_reporting_helper():\n    return None\n', encoding='utf-8')
    assert study.protocol_fingerprint(base) == initial
    file.write_text(original.replace("'native_call_seconds': 240", "'native_call_seconds': 241"), encoding='utf-8')
    assert study.protocol_fingerprint(base) != initial
    file.write_text(original, encoding='utf-8')
    prompt = base / 'coding_protocol.py'
    prompt.write_text(prompt.read_text(encoding='utf-8') + '\n# protocol version change\n', encoding='utf-8')
    assert study.protocol_fingerprint(base) != initial
