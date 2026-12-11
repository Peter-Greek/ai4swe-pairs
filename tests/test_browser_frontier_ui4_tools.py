"""UI-4 browser frontier tools: band rule, run order, validity and cap split (no model, VM or network)."""
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[1] / 'experiments/browser-frontier-ui4-20261208/tools'
# The UI-3 tools test imports modules with the same names from its own folder; drop them so these bind to UI-4.
for _name in ('tier', 'bands', 'collect', 'register', 'pipeline', 'analyze', 'watch'):
    sys.modules.pop(_name, None)
sys.path.insert(0, str(TOOLS))
import bands  # noqa: E402
import collect  # noqa: E402
import pipeline  # noqa: E402
import register  # noqa: E402
import tier  # noqa: E402


def result(task, condition, success, status='completed', calls=10):
    return {'run_id': f'{task}-{condition}', 'task_id': task, 'condition': condition, 'success': success,
            'status': status, 'model_calls': calls, 'error': None}


def screen(outcomes):
    """outcomes: family -> (fast passes list of 6, opus passes list of 3); returns results and rows."""
    results, rows = {}, {}
    for family, (fast, opus) in outcomes.items():
        for i, seed in enumerate(('cal1', 'cal2', 'cal3')):
            task = f'b4-{family}-{seed}'
            items = [('solo-hydrogen-low', fast[2 * i]), ('solo-haiku-low', fast[2 * i + 1]),
                     ('solo-opus-low', opus[i])]
            for condition, value in items:
                if value is None:
                    continue
                r = result(task, condition, bool(value))
                results[r['run_id']] = r
                rows[r['run_id']] = {'task_id': task, 'condition': condition}
    return results, rows


def test_band_rule_matches_the_registration():
    outcomes = {'expenses': ([0, 0, 0, 0, 0, 0], [1, 0, 0]),       # hard
                'allocation': ([1, 0, 0, 1, 0, 0], [1, 1, 0]),     # medium (s = 2)
                'access': ([1, 1, 1, 0, 0, 0], [1, 1, 1]),         # too easy (s = 3)
                'rota': ([0, 1, 0, 0, 0, 0], [0, 0, 0]),           # Opus never solves it
                'claims': ([0, 0, None, None, 0, 0], [1, 1, 1])}   # 4 of 6 fast valid: incomplete
    families = bands.assign(*screen(outcomes))
    assert {f: v['band'] for f, v in families.items()} == {
        'expenses': 'hard', 'allocation': 'medium', 'access': 'excluded', 'rota': 'excluded', 'claims': 'excluded'}
    assert families['access']['reason'].startswith('too easy') and families['rota']['reason'].startswith('not solved')
    assert families['claims']['reason'].startswith('incomplete')
    medium = bands.assign(*screen({'expenses': ([0, 0, 1, 0, 0, None], [None, 1, 0])}))['expenses']
    assert medium['band'] == 'medium' and medium['fast_valid'] == 5 and medium['opus_valid'] == 2


def test_validity_classification():
    assert tier.classify(result('t', 'c', False)) == 'valid'
    assert tier.classify(result('t', 'c', False, 'turn_limit')) == 'valid'
    assert tier.classify(result('t', 'c', False, 'infrastructure_interrupted')) == 'infrastructure'
    assert tier.classify(result('t', 'c', False, 'error', calls=0)) == 'infrastructure'
    refusal = {**result('t', 'c', False, 'error'), 'error': 'SafetyError: budget'}
    assert tier.classify(refusal) == 'infrastructure'
    transport = {**result('t', 'c', False, 'error'), 'error': 'ProviderError: timeout'}
    assert tier.classify(transport) == 'valid'


def test_run_order_puts_block_a_first_and_is_seeded():
    instances = ['b4-claims-r1', 'b4-rota-r1', 'b4-claims-r2']
    index = {(t, c): f'{t}|{c}' for t in instances for c in tier.BLOCK_A + tier.BLOCK_B}
    order = register.order_for(instances, [tier.BLOCK_A, tier.BLOCK_B], index)
    assert len(order) == len(set(order)) == 27
    first = [x.split('|')[1] for x in order[:12]]
    assert set(first) == set(tier.BLOCK_A)
    assert [x.split('|')[0] for x in order[:4]] == ['b4-claims-r1'] * 4
    assert order == register.order_for(instances, [tier.BLOCK_A, tier.BLOCK_B], index)


def test_caps_split_each_provider_remainder_without_exceeding_it():
    rows = {'a': {'leader': None, 'worker': 'haiku-low'}, 'b': {'leader': 'opus-low', 'worker': 'haiku-low'},
            'c': {'leader': None, 'worker': 'opus-low'}, 'd': {'leader': 'luna-low', 'worker': 'hydrogen-low'}}
    totals = {'claude': {'remaining_requests': 1000, 'remaining_tokens': 20_000_000},
              'google': {'remaining_requests': 500, 'remaining_tokens': 9_000_000},
              'codex': {'remaining_requests': 300, 'remaining_tokens': 5_000_000}}
    requests, tokens = collect.Collector.caps_for(list(rows), rows, totals)
    assert requests['haiku-low'] + requests['opus-low'] == 1000
    assert tokens['haiku-low'] + tokens['opus-low'] == 20_000_000
    assert tokens['haiku-low'] > tokens['opus-low']  # Haiku works in two rows; Opus is solo once and leads once
    assert tokens['hydrogen-low'] == 9_000_000 and tokens['luna-low'] == 5_000_000


@pytest.mark.parametrize('detail, hour', [('resets 9:30am (UTC)', 9), ('resets Dec 9, 4am (UTC)', 4), ('', None)])
def test_reset_time_parsing(detail, hour):
    from datetime import UTC, datetime, timedelta
    paused = datetime(2026, 12, 8, 8, 0, tzinfo=UTC)
    moment = collect.reset_time(detail, paused)
    if hour is None:
        assert moment == paused + timedelta(hours=5)
    else:
        assert moment.hour == hour and moment > paused


def test_ui4_tools_point_at_the_ui4_registration():
    assert tier.DOCUMENT.name == 'browser-frontier-ui4-preregistration.md'
    assert tier.TIER.name == 'browser-frontier-ui4-20261208'
    assert tier.BUDGETS['screen']['claude'] == (2400, 36_000_000)


def test_window_token_caps_fit_the_suite_bound():
    rows = {'a': {'leader': None, 'worker': 'haiku-low'}, 'b': {'leader': 'opus-low', 'worker': 'haiku-low'},
            'c': {'leader': None, 'worker': 'hydrogen-low'}, 'd': {'leader': 'luna-low', 'worker': 'hydrogen-low'}}
    totals = {'claude': {'remaining_requests': 8000, 'remaining_tokens': 90_000_000},
              'google': {'remaining_requests': 5000, 'remaining_tokens': 60_000_000},
              'codex': {'remaining_requests': 1500, 'remaining_tokens': 16_000_000}}
    requests, tokens = collect.Collector.caps_for(list(rows), rows, totals)
    assert sum(tokens.values()) <= 50_000_000 and min(tokens.values()) > tier.RESERVATION
    assert sum(requests.values()) <= 20000
    screen = {'claude': {'remaining_requests': 2400, 'remaining_tokens': 36_000_000},
              'google': {'remaining_requests': 1500, 'remaining_tokens': 30_000_000}}
    solo = {'x': {'leader': None, 'worker': 'haiku-low'}, 'y': {'leader': None, 'worker': 'opus-low'},
            'z': {'leader': None, 'worker': 'hydrogen-low'}}
    _, tokens = collect.Collector.caps_for(list(solo), solo, screen)
    assert sum(tokens.values()) <= 50_000_000


def test_operator_review_reclassifies_one_attempt_and_acknowledges_its_unknown_usage(tmp_path, monkeypatch):
    import json
    monkeypatch.setattr(tier, 'TIER', tmp_path)
    stage = tier.Stage('screen')
    (stage.root / 'plan').mkdir(parents=True)
    (stage.root / 'plan/plan.json').write_text(json.dumps({'rows': []}), encoding='utf-8')
    (stage.root / 'preregistration.json').write_text(json.dumps({'run_order': ['a', 'b']}), encoding='utf-8')
    for run, run_id in (('w01', 'a'), ('w01', 'b')):
        folder = stage.runs / run / 'batch/attempts' / run_id
        folder.mkdir(parents=True)
        (folder / 'result.json').write_text(json.dumps(
            {**result('t', 'c', False, 'error', calls=1), 'run_id': run_id, 'finished_at': '2026-12-08T13:31:32'}),
            encoding='utf-8')
    usage = {'hydrogen-low': {'requests': 1, 'known_tokens': 10, 'conservative_charge': 1000, 'unknown_calls': 1}}
    (stage.runs / 'w01/ledger.json').write_text(json.dumps({'unknown_usage': True, 'current_usage_by_model': usage}),
                                               encoding='utf-8')
    assert [a['kind'] for a in stage.attempts()['a']] == ['valid'] and stage.usage()[1] == ['w01']
    (stage.root / 'reviewed.json').write_text(json.dumps({
        'infrastructure_attempts': [{'run': 'w01', 'run_id': 'a', 'reason': 'operator stopped the VM'}],
        'acknowledged_unknown_usage': [{'run': 'w01', 'reason': 'the cut-off call'}]}), encoding='utf-8')
    attempts = stage.attempts()
    assert attempts['a'][0]['kind'] == 'infrastructure' and attempts['a'][0]['review'] == 'operator stopped the VM'
    assert attempts['b'][0]['kind'] == 'valid'  # only the named attempt changes
    totals, unknown = stage.usage()
    assert unknown == [] and totals['google']['conservative_charge'] == 1000  # the charge stays
    assert stage.pending() == (['a'], [])


def test_installed_screen_review_names_an_existing_attempt():
    stage = tier.Stage('screen')
    infra, acknowledged = stage.reviewed()
    for run, run_id in infra:
        assert (stage.runs / run / 'batch/attempts' / run_id / 'result.json').exists()
    for run in acknowledged:
        assert (stage.runs / run / 'ledger.json').exists()


def test_operator_provider_block_is_read_with_its_reset_time(tmp_path, monkeypatch):
    import json
    from datetime import UTC, datetime
    monkeypatch.setattr(tier, 'TIER', tmp_path)
    stage = tier.Stage('screen')
    assert stage.operator_blocks() == {}
    stage.root.mkdir(parents=True)
    (stage.root / 'provider-blocks.json').write_text(json.dumps(
        {'google': {'until': '2026-12-13T00:01:31+00:00', 'reason': 'quota'}}), encoding='utf-8')
    assert stage.operator_blocks() == {'google': datetime(2026, 12, 13, 0, 1, 31, tzinfo=UTC)}
    assert stage.operator_blocks()['google'] > tier.CUTOFF  # a block past the cutoff leaves those rows missing


def test_driver_applies_operator_blocks_before_selecting_rows():
    source = (TOOLS / 'collect.py').read_text(encoding='utf-8')
    apply_at = source.index('self.stage.operator_blocks()')
    assert apply_at < source.index('runnable = [r for r in todo if not T.providers_of(rows[r]) & blocked]')


def test_pending_rows_blocked_past_the_cutoff_count_as_lost(tmp_path, monkeypatch):
    import json
    monkeypatch.setattr(tier, 'TIER', tmp_path)
    stage = tier.Stage('screen')
    stage.plan.mkdir(parents=True)
    rows = [{'run_id': 'h', 'leader': None, 'worker': 'hydrogen-low'},
            {'run_id': 'k', 'leader': None, 'worker': 'haiku-low'}]
    (stage.plan / 'plan.json').write_text(json.dumps({'rows': rows}), encoding='utf-8')
    assert not pipeline.lost_to_cutoff(stage, ['h'])  # no operator block
    (stage.root / 'provider-blocks.json').write_text(json.dumps(
        {'google': {'until': '2026-12-13T00:01:31+00:00', 'reason': 'quota'}}), encoding='utf-8')
    assert pipeline.lost_to_cutoff(stage, ['h'])
    assert not pipeline.lost_to_cutoff(stage, ['h', 'k'])  # a Claude row could still run
    assert not pipeline.lost_to_cutoff(stage, [])
    (stage.root / 'provider-blocks.json').write_text(json.dumps(
        {'google': {'until': '2026-12-09T10:00:00+00:00', 'reason': 'resets before the cutoff'}}), encoding='utf-8')
    assert not pipeline.lost_to_cutoff(stage, ['h'])
