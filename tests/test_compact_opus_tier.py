"""Opus-planner coding tier (compact-implement-2): versioned tasks, oracle validation and the plan design.

No model or VM is used. Reference fixtures run in the real WASI grader; mutants and plain enumeration
must fail; oracles agree with independent references on extra seeds.
"""
import copy
import importlib.util
import json
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from ai4swe import compact_campaign as campaign
from ai4swe import compact_tasks
from ai4swe import reasoning_cases as cases
from ai4swe.compact_store import Store
from ai4swe.environments import Environment
from ai4swe.schema import canonical, digest
from ai4swe.tasks import TASKS

FIXTURES = Path(__file__).parent / 'fixtures/reasoning'
MUTANTS = {'portfolio': ('requires[i] & mask != requires[i]', 'False'),
           'route': ('first = (start, initial_fuel, coupon)', 'first = (start, initial_fuel, False)'),
           'ledger': ('if key in records:', 'if False:'),
           'packages': ('key = (len(chosen),', 'key = (0,')}
INSTANCES = [(name, repeat, False) for name in compact_tasks.NAMES for repeat in range(1, 5)]
CALIBRATION = [(name, 1, True) for name in compact_tasks.NAMES]


def verify(task, source, tmp_path):
    env = Environment(task, tmp_path)
    env.prepare()
    env.act('files.write', {'path': 'solution.py', 'content': source})
    return env.verify(300)


def test_opus_tier_tasks_are_versioned_new_and_state_the_budget():
    tasks = [compact_tasks.build_opus(*key) for key in INSTANCES + CALIBRATION]
    assert len({t.id for t in tasks}) == 20 and {t.suite for t in tasks} == {compact_tasks.OPUS_VERSION}
    assert all(t.goal.endswith(compact_tasks.BUDGET_NOTE) and '10 billion' in t.goal for t in tasks)
    assert compact_tasks.public_packet(tasks[0])['mode'] == 'implement'
    hard = [compact_tasks.build_hard(name, r, c) for name in compact_tasks.NAMES for r, c in ((1, False), (2, False), (1, True))]
    seen = {canonical(c['args']) for t in hard for group in t.private_cases.values() for c in group}
    fresh = [canonical(c['args']) for t in tasks for c in t.private_cases['holdout-scale']]
    assert not set(fresh) & seen and len(set(fresh)) == 20


def test_frozen_implementation_tier_tasks_are_byte_identical():
    # In this repository the November campaigns live under data/ (the working copy kept them in experiments/).
    root = Path(__file__).resolve().parents[1]
    folder = 'compact-implement-measurement-20261128-v2/plan.json'
    path = root / 'experiments' / folder if (root / 'experiments' / folder).is_file() else root / 'data' / folder
    plan = json.loads(path.read_text(encoding='utf-8'))
    for identifier, frozen in plan['task_hashes'].items():
        _, name, repeat = identifier.split('-')
        calibration = repeat.startswith('cal')
        task = compact_tasks.build_hard(name, int(repeat[3:] if calibration else repeat[1:]), calibration)
        assert digest(task.frozen()) == frozen, identifier


@pytest.mark.parametrize('name,repeat,calibration', INSTANCES + CALIBRATION)
def test_reference_passes_every_group_within_the_stated_budget(name, repeat, calibration, tmp_path):
    task = compact_tasks.build_opus(name, repeat, calibration)
    source = (FIXTURES / (name + '.py')).read_text()
    checks = verify(task, source, tmp_path)
    assert all(c['passed'] for c in checks.values()), checks
    assert max(c['fuel_used'] for c in checks.values()) < 5_000_000_000


@pytest.mark.parametrize('name,repeat', [(n, r) for n in compact_tasks.NAMES for r in range(1, 5)])
def test_realistic_mutants_fail_every_measurement_instance(name, repeat, tmp_path):
    old, new = MUTANTS[name]
    source = (FIXTURES / (name + '.py')).read_text()
    assert old in source
    checks = verify(compact_tasks.build_opus(name, repeat), source.replace(old, new), tmp_path)
    assert not all(c['passed'] for c in checks.values())


def test_plain_subset_enumeration_exceeds_the_stated_budget(tmp_path):
    naive = (
        'def choose_projects(projects, budget):\n'
        '    best = None\n'
        '    for mask in range(1 << len(projects)):\n'
        '        chosen = [p for i, p in enumerate(projects) if mask >> i & 1]\n'
        '        ids = {p["id"] for p in chosen}\n'
        '        if any(r not in ids for p in chosen for r in p["requires"]):\n'
        '            continue\n'
        '        if any(c in ids for p in chosen for c in p["conflicts"]):\n'
        '            continue\n'
        '        cost = sum(p["cost"] for p in chosen)\n'
        '        if cost > budget:\n'
        '            continue\n'
        '        value = sum(p["value"] for p in chosen)\n'
        '        key = (-value, cost, tuple(sorted(ids)))\n'
        '        if best is None or key < best[0]:\n'
        '            best = (key, {"ids": sorted(ids), "cost": cost, "value": value})\n'
        '    return best[1]\n')
    checks = verify(compact_tasks.build_opus('portfolio', 2), naive, tmp_path)
    assert checks['seeded-exact-oracle']['passed'] and not checks['holdout-scale']['passed']
    assert checks['holdout-scale']['fuel_used'] == 10_000_000_000


def load_reference(name):
    spec = importlib.util.spec_from_file_location('reference_' + name, FIXTURES / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return getattr(module, TASKS['reason-' + name].entrypoint)


@pytest.mark.parametrize('name', compact_tasks.NAMES)
def test_oracles_agree_with_independent_references_on_extra_seeds(name):
    solve = load_reference(name)
    factory = getattr(cases, {'packages': 'package_cases'}.get(name, name + '_cases'))
    checked = 0
    for k in range(30):
        public, private = factory(compact_tasks.OPUS_SEED + 500000 + 7919 * k)
        for case in [*public, *(c for group in private.values() for c in group)]:
            args = copy.deepcopy(case['args'])
            try:
                actual = {'value': solve(*args)}
            except Exception as exc:  # noqa: BLE001 - the contract names the exception type
                actual = {'exception': type(exc).__name__}
            expected = {'exception': case['exception']} if case.get('exception') else {'value': case['expected']}
            assert canonical(actual) == canonical(expected), (name, k, case['id'])
            checked += 1
    assert checked >= 30 * 10


def test_opus_plan_conditions_caps_and_calibration(tmp_path, monkeypatch):
    deadline = (datetime.now(UTC) + timedelta(days=2)).isoformat()
    with monkeypatch.context() as m:
        m.setattr(Path, 'home', lambda: tmp_path / 'local-profile')
        campaign.prepare(tmp_path / 'opus', repeats=4, initial_minutes=480, deadline=deadline, tier='opus')
        campaign.prepare(tmp_path / 'opus-cal', repeats=1, calibration=True, initial_minutes=60, deadline=deadline,
                         tier='opus')
    _, plan = campaign.load(tmp_path / 'opus')
    ids = [c['id'] for c in plan['conditions']]
    assert len(ids) == 16 and len(plan['rows']) == 256 and len(plan['task_hashes']) == 16
    assert {m['id'] for m in plan['models']} == {'luna-low', 'haiku-low', 'hydrogen-low', 'opus-low'}
    assert [c['coder'] for c in plan['conditions'] if c['planner'] == 'opus-low'] == [
        'luna-low', 'haiku-low', 'hydrogen-low', 'opus-low']
    assert sum(i.startswith('direct-') for i in ids) == 3 and sum('-plans-' in i for i in ids) == 9
    counts = Counter((r['task'].rsplit('-r', 1)[0], r['condition']) for r in plan['rows'])
    assert set(counts.values()) == {4} and len(counts) == 64
    assert plan['task_suite'] == compact_tasks.OPUS_VERSION and plan['tier'] == 'opus'
    assert plan['campaign_tokens_by_provider'] == {'codex-subscription': 5000000, 'google-subscription': 5000000,
                                                   'claude-subscription': 4000000}
    assert set(plan['campaign_requests_by_provider'].values()) == {300}
    calls = Counter()
    for row in plan['rows']:
        for stage in ('plan', 'code') if row['planner'] != 'none' else ('code',):
            calls[row['planner'] if stage == 'plan' else row['coder']] += 1
    assert calls['opus-low'] == 16 * 5 and calls['haiku-low'] == calls['luna-low'] == 16 * 8
    _, cal = campaign.load(tmp_path / 'opus-cal')
    assert len(cal['conditions']) == 7 and len(cal['rows']) == 14
    assert {r['task'] for r in cal['rows']} == {'implement2-portfolio-cal1', 'implement2-route-cal1'}
    store = Store(plan['database'])
    try:
        assert len(store.rows('SELECT * FROM jobs')) == 256
    finally:
        store.close()


def test_per_provider_caps_and_operator_pause(tmp_path, monkeypatch):
    deadline = (datetime.now(UTC) + timedelta(days=2)).isoformat()
    with monkeypatch.context() as m:
        m.setattr(Path, 'home', lambda: tmp_path / 'local-profile')
        campaign.prepare(tmp_path / 'opus', repeats=1, initial_minutes=60, deadline=deadline, tier='opus')
    runner = campaign.Runner(tmp_path / 'opus', minutes=5)
    try:
        deferred = []
        monkeypatch.setattr(runner.store, 'usage', lambda provider, day=None: {'charged': 3_700_000, 'requests': 10})
        monkeypatch.setattr(runner.store, 'defer', lambda *args, **kwargs: deferred.append(args[0]))
        assert not runner.budget_available(runner.variants['opus-low'], 'plan')  # Claude cap 4M
        assert runner.budget_available(runner.variants['luna-low'], 'plan')  # Codex cap 5M
        assert deferred == ['claude-subscription']
    finally:
        runner.store.close()
    assert not campaign.operator_paused(tmp_path / 'opus', 'claude-subscription')
    (tmp_path / 'opus' / 'PAUSE-claude-subscription').write_text('gauge')
    assert campaign.operator_paused(tmp_path / 'opus', 'claude-subscription')
    assert not campaign.operator_paused(tmp_path / 'opus', 'google-subscription')
