"""Browser frontier tier tools: band rule, run order, validity and cap split (no model, VM or network)."""
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[1] / 'experiments/browser-frontier-tier-20261207/tools'
# The UI-4 tools test imports modules with the same names from its own folder; drop them so these bind to UI-3.
for _name in ('tier', 'bands', 'collect', 'register', 'pipeline', 'analyze', 'watch'):
    sys.modules.pop(_name, None)
sys.path.insert(0, str(TOOLS))
import bands  # noqa: E402
import collect  # noqa: E402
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
            task = f'b3-{family}-{seed}'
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
    instances = ['b3-claims-r1', 'b3-rota-r1', 'b3-claims-r2']
    index = {(t, c): f'{t}|{c}' for t in instances for c in tier.BLOCK_A + tier.BLOCK_B}
    order = register.order_for(instances, [tier.BLOCK_A, tier.BLOCK_B], index)
    assert len(order) == len(set(order)) == 27
    first = [x.split('|')[1] for x in order[:12]]
    assert set(first) == set(tier.BLOCK_A)
    assert [x.split('|')[0] for x in order[:4]] == ['b3-claims-r1'] * 4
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
