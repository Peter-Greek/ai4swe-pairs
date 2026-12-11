import json
from pathlib import Path

import pytest

from ai4swe import coding_protocol as protocol
from ai4swe.environments import Environment
from ai4swe.schema import canonical
from ai4swe.tasks import TASKS


@pytest.mark.parametrize('role,action', [('leader', 'files.write'), ('worker', 'done'), ('solo', 'delegate')])
def test_role_escape_is_rejected(role, action):
    with pytest.raises(ValueError, match='not allowed'):
        protocol.decode(canonical({'action': action, 'path': '', 'text': 'x'}), role)


def test_one_flat_action_maps_to_existing_sandbox_tool_contract():
    source = 'def f():\n    return "quoted\\value"\n'
    wire = canonical({'action': 'files.write', 'path': 'solution.py', 'text': source})
    assert protocol.decode(wire, 'worker') == {'type': 'tool', 'name': 'files.write',
                                              'arguments': {'path': 'solution.py', 'content': source}}
    with pytest.raises(ValueError):
        protocol.decode(wire + wire, 'worker')
    with pytest.raises(ValueError, match='Unused'):
        protocol.decode(canonical({'action': 'code.test', 'path': '/secret', 'text': ''}), 'solo')


@pytest.mark.parametrize('name', ['portfolio', 'route', 'ledger', 'packages'])
def test_new_measurement_instances_are_separate_and_reference_solvable(name, tmp_path):
    task = TASKS['measure-' + name]
    development = TASKS['reason-' + name]
    assert task.suite == 'coding-measurement-1'
    assert set(task.private_cases) == {'holdout-seeded', 'holdout-scale'}
    old_inputs = {canonical(v['args']) for group in development.private_cases.values() for v in group}
    assert all(canonical(v['args']) not in old_inputs for v in task.private_cases['holdout-seeded'])
    env = Environment(task, tmp_path)
    env.prepare()
    source = (Path(__file__).parent / 'fixtures/reasoning' / (name + '.py')).read_text()
    env.act('files.write', {'path': 'solution.py', 'content': source})
    checks = env.verify(90)
    assert all(v['passed'] for v in checks.values()), checks
    assert 'expected' not in json.dumps(task.public_packet())
