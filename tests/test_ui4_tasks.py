"""UI-4 (second browser frontier design): tasks, oracle, grader, site engine and suite wiring. Guest paths run in
`suite self-test`."""
import copy
import importlib.util
import json
import re
from pathlib import Path

import pytest

from ai4swe import suite, ui3_tasks, ui4_oracle, ui4_tasks, vm_ui2
from ai4swe.schema import digest
from ai4swe.tasks import TASKS

spec = importlib.util.spec_from_file_location('ui4_reference', Path(__file__).parent / 'fixtures/ui4_reference.py')
ref = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ref)

UI4 = sorted(t for t in TASKS if TASKS[t].suite == 'ui-4')
ELEMENT_ID = re.compile(r'[a-z0-9][a-z0-9-]{0,63}')


def passed(checks):
    return all(c['passed'] for c in checks.values())


def test_instances_are_versioned_balanced_and_disjoint():
    assert len(UI4) == 35
    assert len(ui4_tasks.screen_ids()) == 15 and len(ui4_tasks.measurement_ids()) == 20
    for family in ui4_tasks.FAMILIES:
        ids = ui4_tasks.screen_ids(family) + ui4_tasks.measurement_ids(family)
        assert len(ids) == 7 and all(TASKS[t].domain == 'browser' and TASKS[t].initial['family'] == family for t in ids)
        # Disjoint seeds: no two instances of a family share their site data.
        assert len({digest(TASKS[t].initial['data']) for t in ids}) == 7


def test_build_is_deterministic():
    again = ui4_tasks.build()
    assert {k: v.frozen() for k, v in again.items()} == {k: TASKS[k].frozen() for k in again}


def test_expected_values_and_raw_data_stay_out_of_public_packet_and_guest_spec():
    for name in UI4:
        task = TASKS[name]
        assert set(task.public_packet()) == {'task_id', 'domain', 'goal', 'suite'}
        assert set(task.initial) == {'suite', 'family', 'instance', 'data'}
        guest = json.dumps(task.initial) + json.dumps(task.public_packet())
        assert 'expected' not in guest
        for key, fields in task.expected['forms'].items():
            assert key in task.initial['data']['forms']
            if task.initial['family'] in {'expenses', 'claims'}:
                # Computed amounts never appear in the guest view (Approved claims keep their own saved values).
                for field, value in fields.items():
                    if field != 'decision' and value != '0.00':
                        assert f'"{value}"' not in json.dumps(task.initial['data']['forms'][key]), (name, field)


@pytest.mark.parametrize('name', UI4)
def test_reference_solver_passes_and_wrong_policy_fails(name):
    task = TASKS[name]
    state, steps = ref.run_browser(task)
    assert passed(ui4_oracle.grade(task, state))
    assert steps + 1 <= suite.UI4_LIMITS.tool_calls  # the scripted solver also observes once at the start
    wrong, _ = ref.run_browser(task, ref.WRONG[task.initial['family']])
    assert not passed(ui4_oracle.grade(task, wrong))


@pytest.mark.parametrize('name', UI4)
def test_every_trap_changes_the_answer(name):
    family = TASKS[name].initial['family']
    answer = TASKS[name].expected['forms']
    for variant in ui4_oracle.all_variants(family):
        assert ui4_oracle.forms(family, ui4_tasks.RAW[name], variant) != answer, variant


def test_pages_stay_inside_observation_bounds():
    for name in UI4:
        browser = ref.OfflineBrowser4(TASKS[name].initial)
        site = TASKS[name].initial['data']
        paths = ['/'] + [p for p, _ in site['nav']] + [f'/item/{i}' for i in site['items']]
        paths += [p + '?page=2' for p in site['collections']]
        for path in paths:
            browser.go(path)
            observation = browser.observe()
            assert 'not exist' not in observation['text'], (name, path)
            assert len(observation['text']) <= 6000 and len(observation['elements']) <= 120
            ids = [e['id'] for e in observation['elements']]
            assert len(ids) == len(set(ids)) and all(ELEMENT_ID.fullmatch(i) for i in ids), (name, path)


def test_grader_checks_targets_others_and_data():
    task = TASKS['b4-expenses-cal1']
    state, _ = ref.run_browser(task)
    assert passed(ui4_oracle.grade(task, state))
    target = next(iter(task.expected['forms']))
    other = next(k for k in task.initial['data']['forms'] if k not in task.expected['forms'])
    loose = copy.deepcopy(state)
    amount = loose['state']['forms'][target]['amount']
    loose['state']['forms'][target]['amount'] = '$' + f'{float(amount):,.2f}' + '0'
    assert passed(ui4_oracle.grade(task, loose))  # $, thousands separators and trailing zeros are accepted
    off = copy.deepcopy(state)
    off['state']['forms'][target]['amount'] = '0.001' if amount != '0.00' else '1.00'
    assert not ui4_oracle.grade(task, off)[target]['passed']
    touched = copy.deepcopy(state)
    touched['state']['forms'][other]['decision'] = 'Reject'
    assert not ui4_oracle.grade(task, touched)['others-unchanged']['passed']
    tampered = copy.deepcopy(state)
    tampered['data_sha256'] = '0' * 64
    assert not ui4_oracle.grade(task, tampered)['data-unchanged']['passed']
    assert not passed(ui4_oracle.grade(task, {'state': 'nonsense'}))
    sheet = TASKS['b4-claims-cal1']
    checks = ui4_oracle.grade(sheet, ref.run_browser(sheet)[0])
    assert len(checks) == 2 + len(sheet.expected['forms']['sheet'])  # one check per sheet field: partial credit


def test_site_rejects_invalid_values_and_unknown_forms():
    task = TASKS['b4-rota-cal1']
    site = ref.ui2.worker_module().make_site(task.initial)
    field = task.initial['data']['forms']['sheet']['fields'][0]
    values = {f['name']: [f['initial']] for f in task.initial['data']['forms']['sheet']['fields']}
    site.post('/assign', {**values, field['name']: ['Nobody']})
    assert site.state['saves'] == [] and 'Rejected' in site.message
    with pytest.raises(ValueError):
        site.post('/staff', values)
    site.post('/assign', {**values, field['name']: ['Agency']})
    assert site.state['forms']['sheet'][field['name']] == 'Agency' and site.state['saves'] == ['sheet']
    access = TASKS['b4-access-cal1']
    user = next(iter(access.initial['data']['items']))
    site = ref.ui2.worker_module().make_site(access.initial)
    site.post(f'/item/{user}', {'groups': ['not-a-group']})
    assert site.state['saves'] == []
    site.post(f'/item/{user}', {})
    assert site.state['forms']['user-' + user]['groups'] == []


def test_suite_prepares_ui4_with_its_own_limits(tmp_path, monkeypatch):
    monkeypatch.setattr(suite.vm, 'home', lambda: tmp_path)
    (tmp_path / 'baseline.json').write_text(json.dumps({'sha256': 'x'}))
    plan = suite.prepare(tmp_path / 'plan', names=('hydrogen', 'haiku', 'opus'), domains=('browser',),
                         pairing='solo', tasks=ui4_tasks.screen_ids())
    assert plan['config']['limits'] == {**suite.UI4_LIMITS.__dict__}
    assert {m['context'] for m in plan['config']['models']} == {suite.UI3_CONTEXT}
    assert plan['native_call_seconds'] == suite.UI3_CALL_SECONDS == 600
    assert plan['task_suites'] == ['ui-4']
    with pytest.raises(ValueError, match='own plan'):
        suite.prepare(tmp_path / 'mixed', names=('haiku',), domains=('browser',),
                      tasks=ui4_tasks.screen_ids()[:1] + ('b2-shop-1',))
    with pytest.raises(ValueError, match='browser frontier tasks in their own plan'):
        suite.prepare(tmp_path / 'mixed3', names=('haiku',), domains=('browser',),
                      tasks=ui4_tasks.screen_ids()[:1] + ui3_tasks.screen_ids()[:1])


def test_vm_environment_admits_only_semantic_ui4_browser_tasks(tmp_path):
    task = TASKS['b4-claims-cal1']
    environment = vm_ui2.VM2Environment(task, tmp_path / 'a')
    assert environment.modality == 'browser-semantic' and set(environment.tools) == {
        'browser.observe', 'browser.click', 'browser.fill'}
    from dataclasses import replace
    with pytest.raises(ValueError):
        vm_ui2.VM2Environment(replace(task, initial={**task.initial, 'modality': 'browser-visual'}), tmp_path / 'b')


def test_ui4_seeds_and_sites_differ_from_ui3():
    for family in ui4_tasks.FAMILIES:
        for seed in ui4_tasks.SCREEN_SEEDS + ui4_tasks.MEASURE_SEEDS:
            assert TASKS[f'b4-{family}-{seed}'].initial['data'] != TASKS[f'b3-{family}-{seed}'].initial['data']


def test_rules_that_live_only_on_site_pages_are_on_those_pages():
    for name in UI4:
        task, family = TASKS[name], TASKS[name].initial['family']
        pages = json.dumps(task.initial['data']['pages'])
        marker = {'expenses': 'Amendment 1', 'allocation': 'Reserve:', 'access': 'Break-glass',
                  'rota': 'Approved time-off', 'claims': 'family deductible minus'}[family]
        assert marker in pages and marker not in task.goal, (name, marker)
