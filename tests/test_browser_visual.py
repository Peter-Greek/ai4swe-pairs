"""Screenshot-only browser modality (``ui-2-visual``, Dec 2026 pilot). Zero inference, no VM.

The real guest path (Chromium on Xvfb, xdotool, scrot) runs in ``suite self-test``; these tests cover the
task twins, the host environment contract, the worker's visual observe/act paths with fakes, and the
coordinate-driving reference solver on an offline fake screen.
"""
import base64
import importlib.util
import json
import uuid
from dataclasses import asdict
from pathlib import Path

import pytest

from ai4swe import suite, ui2_oracle, ui2_tasks, vm_ui, vm_ui2
from ai4swe.tasks import TASKS

spec = importlib.util.spec_from_file_location('ui2_reference_visual', Path(__file__).parent / 'fixtures/ui2_reference.py')
ref = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ref)

VISUAL = sorted(t for t in TASKS if TASKS[t].suite == 'ui-2-visual')
PNG = b'\x89PNG\r\n\x1a\n' + b'0' * 32


def passed(checks):
    return all(c['passed'] for c in checks.values())


def test_visual_twins_share_sites_data_and_grading_with_the_semantic_tasks():
    assert len(VISUAL) == 20 and len(ui2_tasks.visual_ids()) == 16 and len(ui2_tasks.visual_ids(True)) == 4
    assert len(ui2_tasks.measurement_ids('browser')) == 16 and len(ui2_tasks.calibration_ids('browser')) == 4
    for name in VISUAL:
        twin, base = TASKS[name], TASKS['b2-' + name.removeprefix('b2v-')]
        assert twin.domain == 'browser' and twin.initial['modality'] == 'browser-visual'
        assert {k: v for k, v in twin.initial.items() if k not in {'instance', 'modality'}} == \
               {k: v for k, v in base.initial.items() if k != 'instance'}
        assert twin.expected == base.expected and twin.goal.startswith(base.goal)
        assert 'screenshot-only' in twin.goal and 'desktop.click' in twin.goal
        assert 'modality' not in base.initial and base.suite == 'ui-2'


def test_environment_contract_tools_and_controller_view_switch(tmp_path, monkeypatch):
    monkeypatch.delenv(vm_ui2.CONTROLLER_VIEW, raising=False)
    env = vm_ui2.VM2Environment(TASKS['b2v-shop-1'], tmp_path / 'v')
    assert env.modality == 'browser-visual' and env.controller_view is False
    assert set(env.tools) == {'desktop.observe', 'desktop.click', 'desktop.type', 'desktop.key', 'desktop.scroll',
                              'desktop.note'}
    semantic = vm_ui2.VM2Environment(TASKS['b2-shop-1'], tmp_path / 's')
    assert semantic.modality == 'browser-semantic' and set(semantic.tools) == {'browser.observe', 'browser.click',
                                                                              'browser.fill'}
    monkeypatch.setenv(vm_ui2.CONTROLLER_VIEW, '1')
    assert vm_ui2.VM2Environment(TASKS['b2v-shop-1'], tmp_path / 'v2').controller_view is True
    assert vm_ui2.VM2Environment(TASKS['b2-shop-1'], tmp_path / 's2').controller_view is False
    task = TASKS['b2v-shop-1']
    from dataclasses import replace
    with pytest.raises(ValueError):
        vm_ui2.VM2Environment(replace(task, initial={**task.initial, 'modality': 'browser-semantic'}), tmp_path / 'x')


def test_visual_actions_are_coordinates_only_and_bound_to_the_latest_screenshot(tmp_path, monkeypatch):
    monkeypatch.delenv(vm_ui2.CONTROLLER_VIEW, raising=False)
    env = vm_ui2.VM2Environment(TASKS['b2v-invoices-1'], tmp_path)
    sent = []
    monkeypatch.setattr(env, 'rpc', lambda action: sent.append(action) or {'observation_id': 'o2'})
    env.latest = 'o1'
    with pytest.raises(ValueError):
        env.act('browser.click', {'observation_id': 'o1', 'target': 'btn-apply'})
    with pytest.raises(ValueError, match='Stale'):
        env.act('desktop.click', {'observation_id': 'old', 'x': 5, 'y': 5})
    with pytest.raises(ValueError, match='outside'):
        env.act('desktop.click', {'observation_id': 'o1', 'x': 1920, 'y': 5})
    env.act('desktop.click', {'observation_id': 'o1', 'x': 100, 'y': 200})
    env.act('desktop.type', {'observation_id': 'o1', 'text': 'Acme Tools'})
    assert sent == [{'kind': 'click', 'observation_id': 'o1', 'x': 100, 'y': 200},
                    {'kind': 'type', 'observation_id': 'o1', 'text': 'Acme Tools'}]


def fake_guest(monkeypatch, env, value):
    monkeypatch.setattr(vm_ui2.vm, 'active', lambda home, slot: {'running': True, 'run': env.run, 'mode': 'trial'})
    monkeypatch.setattr(vm_ui2.vm, 'home', lambda: Path('.'))

    def ssh(home, command, data, timeout, output_limit, slot):
        packet = json.loads(data)
        return {'exit_code': 0, 'stdout': json.dumps({'ok': True, 'seq': packet['seq'], 'value': dict(value)})}
    monkeypatch.setattr(vm_ui2.vm, 'ssh', ssh)


def test_screenshots_reach_the_model_natively_and_the_controller_view_never_does(tmp_path, monkeypatch):
    monkeypatch.delenv(vm_ui2.CONTROLLER_VIEW, raising=False)
    env = vm_ui2.VM2Environment(TASKS['b2v-calendar-1'], tmp_path)
    env.run = 'run-1'
    png = base64.b64encode(PNG).decode()
    fake_guest(monkeypatch, env, {'observation_id': 'o1', 'width': 1920, 'height': 1080,
                                  'modality': 'browser-visual', 'png': png})
    value = env.rpc({'kind': 'observe'})
    assert value['_evidence']['image_input'] is True and env.latest == 'o1' and env.elements == {}
    message = vm_ui.observation_message({'result': value})
    assert message['images'] == [value['_evidence']['screenshot_path']]
    assert set(json.loads(message['content'])['result']) == {'observation_id', 'width', 'height', 'modality'}
    fake_guest(monkeypatch, env, {'observation_id': 'o2', 'png': png, 'controller_view': {'elements': []}})
    with pytest.raises(ValueError, match='Controller-only'):
        env.rpc({'kind': 'observe'})
    semantic = vm_ui2.VM2Environment(TASKS['b2-calendar-1'], tmp_path / 's')
    semantic.run = 'run-2'
    fake_guest(monkeypatch, semantic, {'observation_id': 'o3', 'text': 'x', 'elements': [], 'png': png})
    assert semantic.rpc({'kind': 'observe'})['_evidence']['image_input'] is False


class FakePage:
    def __init__(self):
        self.url, self.waits = 'http://127.0.0.1:9/invoices?page=2', 0

    def evaluate(self, script):
        if script == 'document.readyState':
            return 'complete'
        if 'getBoundingClientRect' in script:
            return {'boxes': {'btn-apply': [10, 107, 100, 30]}, 'viewport': [0, 87, 1920, 993]}
        return {'text': 'Invoices', 'elements': [{'id': 'btn-apply', 'button': 'Apply'}]}

    def wait_for_load_state(self, state, timeout):
        self.waits += 1


def worker_browser(controller_view):
    module = ref.worker_module()
    spec = {'family': 'invoices', 'data': TASKS['b2-invoices-1'].initial['data'], 'modality': 'browser-visual'}
    if controller_view:
        spec['controller_view'] = True
    browser = module.Browser(spec)
    browser.page = FakePage()
    return module, browser


def test_worker_visual_observation_is_pixels_only_unless_the_self_test_asks():
    module, browser = worker_browser(False)
    result = browser.observe(lambda: 'PNGDATA')
    assert set(result) == {'observation_id', 'width', 'height', 'modality', 'png'}
    assert result['modality'] == 'browser-visual' and (result['width'], result['height']) == (1920, 1080)
    module, browser = worker_browser(True)
    view = browser.observe(lambda: 'PNGDATA')['controller_view']
    assert view['page'] == '/invoices?page=2' and view['viewport'] == [0, 87, 1920, 993]
    assert view['elements'] == [{'id': 'btn-apply', 'button': 'Apply', 'box': [10, 107, 100, 30]}]
    assert "window.outerHeight - window.innerHeight" in module.BOXES
    module = ref.worker_module()
    semantic = module.Browser({'family': 'invoices', 'data': TASKS['b2-invoices-1'].initial['data'],
                               'modality': 'browser-semantic', 'controller_view': True})
    assert semantic.visual is False and semantic.controller_view is False


def test_worker_visual_actions_use_xdotool_and_desktop_commands_are_unchanged(monkeypatch):
    module, browser = worker_browser(False)
    calls = []
    monkeypatch.setattr(module.subprocess, 'run', lambda argv, **kw: calls.append(argv))
    monkeypatch.setattr(module.time, 'sleep', lambda s: None)
    browser.observation = 'o1'
    result = browser.act({'kind': 'click', 'x': 30, 'y': 40}, lambda: 'PNGDATA')
    assert calls == [['xdotool', 'mousemove', '30', '40', 'click', '1']] and browser.page.waits == 2
    assert 'controller_view' not in result
    with pytest.raises(ValueError):
        browser.act({'kind': 'click', 'target': 'btn-apply'}, lambda: 'PNGDATA')
    calls.clear()
    for action in ({'kind': 'type', 'text': 'Acme'}, {'kind': 'key', 'key': 'ctrl+a'},
                   {'kind': 'scroll', 'x': 960, 'y': 540, 'direction': 'down', 'clicks': 3}):
        module.pointer_action(action, {})
    assert calls == [['xdotool', 'type', '--clearmodifiers', '--delay', '8', '--', 'Acme'],
                     ['xdotool', 'key', '--clearmodifiers', 'ctrl+a'],
                     ['xdotool', 'mousemove', '960', '540', 'click', '--repeat', '3', '--delay', '40', '5']]
    with pytest.raises(ValueError):
        module.pointer_action({'kind': 'key', 'key': 'alt+F4'}, {})


class FakeScreen:
    """Offline stand-in for the guest: the worker's Site, synthetic boxes in screen pixels below an 87-pixel browser
    toolbar, scrolling, focus and a select popup. Clicks outside the viewport (on the toolbar) do nothing."""
    TOP, HEIGHT = 87, 993

    def __init__(self, spec, row=48):
        self.browser, self.ROW = ref.OfflineBrowser(spec), row
        self.offset, self.focus, self.popup, self.selected = 0, None, None, False

    def top(self, i):
        return self.TOP + 30 + self.ROW * i - self.offset

    def observe(self):
        view = self.browser.observe()
        elements = [{**e, 'box': [200, self.top(i), 300, 30]} for i, e in enumerate(view['elements'])]
        return {'observation_id': uuid.uuid4().hex, 'width': 1920, 'height': 1080, 'modality': 'browser-visual',
                'controller_view': {**view, 'elements': elements, 'viewport': [0, self.TOP, 1920, self.HEIGHT]}}

    def hit(self, x, y):
        if not self.TOP <= y < self.TOP + self.HEIGHT:
            return None
        for i, item in enumerate(self.browser.observe()['elements']):
            if 200 <= x < 500 and self.top(i) <= y < self.top(i) + 30:
                return item
        return None

    def act(self, name, arguments):
        assert name.startswith('desktop.') and 'target' not in arguments and 'field' not in arguments
        kind = name.split('.')[1]
        if kind == 'scroll':
            step = 120 * arguments['clicks']
            self.offset = max(0, self.offset + (step if arguments['direction'] == 'down' else -step))
        elif kind == 'click':
            item, self.popup, self.selected = self.hit(arguments['x'], arguments['y']), None, False
            if item is None:
                self.focus = None
            elif 'select' in item:
                self.popup, self.index = item, item['options'].index(item['value'])
            elif 'text' in item:
                self.focus = item
            else:
                before = self.browser.path
                self.browser.act('click', {'target': item['id']})
                if self.browser.path != before:
                    self.offset, self.focus = 0, None
        elif kind == 'key':
            key = arguments['key']
            if self.popup is not None:
                if key == 'Home':
                    self.index = 0
                elif key == 'Down':
                    self.index = min(self.index + 1, len(self.popup['options']) - 1)
                elif key == 'Return':
                    self.browser.act('fill', {'field': self.popup['id'], 'value': self.popup['options'][self.index]})
                    self.popup = None
            elif self.focus is not None and key == 'ctrl+a':
                self.selected = True
            elif self.focus is not None and key == 'BackSpace' and self.selected:
                self.browser.act('fill', {'field': self.focus['id'], 'value': ''})
        elif kind == 'type' and self.focus is not None:
            current = self.browser.element(self.focus['id'])['value']
            value = arguments['text'] if self.selected else current + arguments['text']
            self.browser.act('fill', {'field': self.focus['id'], 'value': value})
            self.selected = False
        return self.observe()


def run_visual(task, policy='reference', limit=400, row=48):
    screen = FakeScreen(task.initial, row)
    solver = ref.ScriptedSolver(task, policy)
    observation, steps, scrolls = screen.observe(), 0, 0
    while steps < limit:
        step = solver.next(observation)
        if step is None:
            break
        name, arguments = step
        scrolls += name == 'desktop.scroll'
        observation = screen.act(name, arguments)
        steps += 1
    return screen.browser.export(), steps, scrolls


@pytest.mark.parametrize('name', VISUAL)
def test_coordinate_reference_solver_passes_and_the_wrong_policy_fails_offline(name):
    task = TASKS[name]
    state, steps, _ = run_visual(task)
    assert steps < 400 and passed(ui2_oracle.grade(task, state)), name
    wrong = ref.WRONG[task.initial['family']]
    assert not passed(ui2_oracle.grade(task, run_visual(task, wrong)[0])), name


def test_reference_solver_scrolls_targets_into_view_on_a_tall_page():
    scrolls = 0
    for name in VISUAL:
        state, steps, used = run_visual(TASKS[name], limit=800, row=110)
        assert steps < 800 and passed(ui2_oracle.grade(TASKS[name], state)), name
        scrolls += used
    assert scrolls > 0


def test_plans_admit_only_claude_models_and_never_mix_modalities(tmp_path, monkeypatch):
    monkeypatch.setattr(suite.Provider, 'complete', lambda *a, **k: pytest.fail('Preparation invoked a model'))
    monkeypatch.setattr(suite.vm, 'home', lambda: tmp_path)
    (tmp_path / 'baseline.json').write_text('{"sha256":"clean"}')
    document = suite.prepare(tmp_path / 'plan', ('haiku', 'opus'), ('low',), ('browser',), pairing='solo',
                             tasks=list(ui2_tasks.visual_ids(True)))
    assert document['task_suites'] == ['ui-2-visual'] and len(document['rows']) == 4 * 2
    assert document['modalities']['browser'].startswith('guest Chromium, screenshot pixels')
    assert document['config']['limits'] == asdict(suite.UI2V_LIMITS) and suite.UI2V_LIMITS.tool_calls == 72
    semantic = suite.prepare(tmp_path / 'semantic', ('haiku',), ('low',), ('browser',), pairing='solo',
                             tasks=['b2-shop-1'])
    assert semantic['config']['limits'] == asdict(suite.UI2_LIMITS)
    with pytest.raises(ValueError, match='Claude models only'):
        suite.prepare(tmp_path / 'p2', ('haiku', 'hydrogen'), ('low',), ('browser',), pairing='solo',
                      tasks=list(ui2_tasks.visual_ids(True)))
    with pytest.raises(ValueError, match='own plan'):
        suite.prepare(tmp_path / 'p3', ('haiku',), ('low',), ('browser',), tasks=['b2-shop-1', 'b2v-shop-1'])


def test_model_runs_refuse_the_controller_view_switch(tmp_path, monkeypatch):
    monkeypatch.setattr(suite, 'read_plan', lambda path: ({'rows': []}, None))
    monkeypatch.setenv(vm_ui2.CONTROLLER_VIEW, '1')
    with pytest.raises(ValueError, match='controller-only'):
        suite.run(tmp_path / 'plan', tmp_path / 'out', '2026-12-06T12:00:00+00:00', 1, 1, 1000)


def test_visual_trials_get_a_longer_guest_window_than_their_time_limit():
    assert vm_ui2.VISUAL_MINUTES * 60 - 60 > suite.UI2V_LIMITS.seconds + suite.UI2V_LIMITS.verification_seconds
    assert vm_ui2.MINUTES * 60 - 60 == 960
    source = Path(vm_ui2.__file__).read_text(encoding='utf-8')
    assert "RuntimeMaxSec={minutes * 60 - 60}" in source and 'VISUAL_MINUTES if self.modality' in source
