"""Deferred collection can consume only an unused, known original allocation."""
import importlib.util
from copy import deepcopy
from pathlib import Path

import pytest

from ai4swe.safety import SafetyError

spec = importlib.util.spec_from_file_location('coding_followup', Path(__file__).parents[1] / 'tools/coding_followup.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def budgets():
    main = {'max_tokens': 6000000, 'max_requests': 720,
            'model_token_allocations': {'luna-medium': 2000000}}
    state = {'usage_by_model': {
        'luna-medium': {'conservative_charge': 0, 'requests': 0, 'unknown_calls': 0},
        'haiku-medium': {'conservative_charge': 1500000, 'requests': 150, 'unknown_calls': 0},
        'hydrogen-medium': {'conservative_charge': 1500000, 'requests': 150, 'unknown_calls': 0}}}
    follow = {'max_tokens': 1500000, 'max_requests': 80,
        'rows': [{'leader': None, 'worker': 'luna-medium'}],
        'model_token_allocations': {'luna-medium': 1500000, 'haiku-medium': 0, 'hydrogen-medium': 0}}
    return main, state, follow


def test_known_unused_allocation_can_fund_a_separate_luna_only_cohort():
    values = budgets()
    original = deepcopy(values)
    module.carryover(*values)
    assert values == original


@pytest.mark.parametrize('fault', ['unknown_luna', 'spent_luna', 'global_tokens', 'global_requests', 'pair', 'redistribution'])
def test_deferred_collection_cannot_clear_unknown_usage_or_expand_the_original_budget(fault):
    main, state, follow = budgets()
    if fault == 'unknown_luna':
        state['usage_by_model']['luna-medium']['unknown_calls'] = 1
    elif fault == 'spent_luna':
        state['usage_by_model']['luna-medium']['conservative_charge'] = 600000
    elif fault == 'global_tokens':
        main['max_tokens'] = 4000000
    elif fault == 'global_requests':
        state['usage_by_model']['haiku-medium']['requests'] = 700
    elif fault == 'pair':
        follow['rows'][0]['leader'] = 'haiku-medium'
    else:
        follow['model_token_allocations']['haiku-medium'] = 1
    with pytest.raises(SafetyError):
        module.carryover(main, state, follow)
