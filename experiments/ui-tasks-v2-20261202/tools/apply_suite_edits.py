"""One-time source edit for UI-2 wiring in suite.py and cli.py (kept as provenance)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def sub(path, old, new, count=1):
    p = ROOT / path
    s = p.read_text(encoding='utf-8')
    assert s.count(old) == count, (path, old[:70], s.count(old))
    p.write_text(s.replace(old, new), encoding='utf-8')


S = 'src/ai4swe/suite.py'
sub(S, "DEFAULT_TASKS = tuple(t.id for t in TASKS.values() if t.suite in {'reasoning-1', 'ui-1'})\n",
    "DEFAULT_TASKS = tuple(t.id for t in TASKS.values() if t.suite in {'reasoning-1', 'ui-1'})\n"
    "# UI-2 trials are longer multi-page/multi-view workflows; every condition shares these limits.\n"
    "UI2_LIMITS = Limits(seconds=900, verification_seconds=40, tokens=400000, turns=40, tool_calls=32, output_tokens=8192)\n"
    "UI1_LIMITS = Limits(seconds=600, verification_seconds=40, tokens=200000, turns=32, tool_calls=28, output_tokens=8192)\n")
sub(S, """    if not selected or any(t not in TASKS or TASKS[t].domain not in domains for t in selected):
        raise ValueError('Tasks must be nonempty and belong to the selected domains')
    batch = Batch('unified-vm-suite', subscriptions.reasoning_models(tuple(names), tuple(efforts)),
                  selected, repeats=repeats, mode='pilot', backend='vm', pairing=pairing,
                  limits=Limits(seconds=600, verification_seconds=40, tokens=200000,
                                turns=32, tool_calls=28, output_tokens=8192))
""", """    if not selected or any(t not in TASKS or TASKS[t].domain not in domains for t in selected):
        raise ValueError('Tasks must be nonempty and belong to the selected domains')
    ui2 = {TASKS[t].suite == 'ui-2' for t in selected}
    if len(ui2) != 1:
        raise ValueError('Prepare UI-2 tasks in their own plan; they use different frozen limits')
    batch = Batch('unified-vm-suite', subscriptions.reasoning_models(tuple(names), tuple(efforts)),
                  selected, repeats=repeats, mode='pilot', backend='vm', pairing=pairing,
                  limits=UI2_LIMITS if True in ui2 else UI1_LIMITS)
""")
sub(S, """             'baseline_sha256': json.loads((vm.home() / 'baseline.json').read_text())['sha256'],
             'armed': False,""", """             'baseline_sha256': json.loads((vm.home() / 'baseline.json').read_text())['sha256'],
             'ui2_worker_sha256': vm_ui2.worker_hash(), 'task_suites': sorted({TASKS[t].suite for t in selected}),
             'armed': False,""")
sub(S, "from . import engine, subscriptions, vm, vm_clients, vm_ui\n",
    "from . import engine, subscriptions, vm, vm_clients, vm_ui, vm_ui2\n")
sub(S, """            or value['ui_worker_sha256'] != vm_ui.worker_hash()):
        raise SafetyError('Source/tasks changed after preparation; create a fresh plan')""",
    """            or value['ui_worker_sha256'] != vm_ui.worker_hash()
            or value.get('ui2_worker_sha256', vm_ui2.worker_hash()) != vm_ui2.worker_hash()):
        raise SafetyError('Source/tasks changed after preparation; create a fresh plan')""")
sub(S, "def run(plan_path, output, deadline, max_trials, max_requests, max_tokens, quota_ceiling=80, progress=None):\n"
       "    document, batch = read_plan(plan_path)\n",
    """def run(plan_path, output, deadline, max_trials, max_requests, max_tokens, quota_ceiling=80, progress=None,
        select=None, max_requests_by_model=None, max_tokens_by_model=None):
    document, batch = read_plan(plan_path)
    if select is not None:
        select = list(select)
        if not select or len(set(select)) != len(select) or set(select) - {r['run_id'] for r in document['rows']}:
            raise ValueError('Selected rows must be unique run IDs from this plan')
    caps = {}
    for name, value, low, high in (('max_requests_by_model', max_requests_by_model, 1, 20000),
                                   ('max_tokens_by_model', max_tokens_by_model, 1000, 50_000_000)):
        if value is not None:
            if set(value) - {m.id for m in batch.models} or any(type(v) is not int or not low <= v <= high
                                                                 for v in value.values()):
                raise ValueError('Per-model caps must name plan models with finite integer limits')
            caps[name] = dict(value)
""")
sub(S, """                  'max_requests_by_model': {m.id: max_requests for m in batch.models}}""",
    """                  'max_requests_by_model': {m.id: max_requests for m in batch.models}}
        permit['max_requests_by_model'].update(caps.get('max_requests_by_model', {}))
        if 'max_tokens_by_model' in caps:
            permit['max_tokens_by_model'] = caps['max_tokens_by_model']""")
sub(S, """        write_json(root / 'selection.json', {'plan_hash': document['plan_hash'], 'max_trials': max_trials,
                                            'deadline': end.isoformat(), 'full_planned_rows': len(document['rows'])})""",
    """        write_json(root / 'selection.json', {'plan_hash': document['plan_hash'], 'max_trials': max_trials,
                                            'deadline': end.isoformat(), 'full_planned_rows': len(document['rows']),
                                            'selected_run_ids': select, 'per_model_caps': caps})""")
sub(S, "        results = engine.run_batch(batch, root / 'batch', progress=progress, max_trials=max_trials)\n",
    "        results = engine.run_batch(batch, root / 'batch', progress=progress, max_trials=max_trials,\n"
    "                                   selected_run_ids=select)\n")
sub(S, """def self_test(output, tasks=None):
    root = Path(output).resolve()
    names = tuple(tasks or DEFAULT_TASKS)
    batch = Batch('unified-vm-self-test', (Model('fixture', 'scripted', 'fixture', 'synthetic', context=65536),),
                  names, repeats=1, mode='synthetic', backend='vm', pairing='solo',
                  limits=Limits(seconds=180, tokens=200000, turns=32, tool_calls=28, output_tokens=2048,
                                verification_seconds=25))
    results = engine.run_batch(batch, root, provider_factory=ScriptedUIProvider,""",
    '''def ui2_reference():
    import importlib.util
    path = Path(__file__).resolve().parents[2] / 'tests/fixtures/ui2_reference.py'
    spec = importlib.util.spec_from_file_location('ai4swe_ui2_reference', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ScriptedUI2Provider:
    """Controller-owned UI-2 fixture solver from tests/fixtures. Synthetic smoke only, never a model score."""
    policy = 'reference'

    def __init__(self, model):
        self.spec, self.solver = model, None

    def complete(self, messages, max_output, timeout, seed):
        from .providers import Reply
        task = TASKS[json.loads(messages[1]['content'])['task_id']]
        if task.suite != 'ui-2':
            return ScriptedUIProvider(self.spec).complete(messages, max_output, timeout, seed)
        if self.solver is None:
            module = ui2_reference()
            policy = module.WRONG[task.initial['family']] if self.policy == 'wrong' else self.policy
            self.solver = module.ScriptedSolver(task, policy)
            return Reply(canonical({'type': 'tool', 'name': task.domain + '.observe', 'arguments': {}}), 0, 0,
                         model='scripted-ui2')
        latest = {}
        for message in reversed(messages):
            if message['role'] == 'user' and message['content'].startswith('{'):
                value = json.loads(message['content']).get('result')
                if isinstance(value, dict) and 'observation_id' in value:
                    latest = value
                    break
        step = self.solver.next(latest)
        if step is None:
            action = {'type': 'done', 'summary': 'Synthetic UI-2 fixture solver finished.'}
        else:
            name, arguments = step
            action = {'type': 'tool', 'name': name,
                      'arguments': {'observation_id': latest.get('observation_id', ''), **arguments}}
        return Reply(canonical(action), 0, 0, model='scripted-ui2')


class ScriptedUI2WrongProvider(ScriptedUI2Provider):
    """Applies each family's deliberately wrong policy; every such trial must fail grading."""
    policy = 'wrong'


def self_test(output, tasks=None, solver='reference'):
    root = Path(output).resolve()
    names = tuple(tasks or DEFAULT_TASKS)
    ui2 = any(TASKS[t].suite == 'ui-2' for t in names)
    if solver not in {'reference', 'wrong'} or (solver == 'wrong' and not all(TASKS[t].suite == 'ui-2' for t in names)):
        raise ValueError('Wrong-policy self-tests are defined for UI-2 tasks only')
    limits = (Limits(seconds=420, tokens=200000, turns=70, tool_calls=60, output_tokens=2048, verification_seconds=30)
              if ui2 else Limits(seconds=180, tokens=200000, turns=32, tool_calls=28, output_tokens=2048,
                                 verification_seconds=25))
    batch = Batch('unified-vm-self-test', (Model('fixture', 'scripted', 'fixture', 'synthetic', context=65536),),
                  names, repeats=1, mode='synthetic', backend='vm', pairing='solo', limits=limits)
    factory = ScriptedUIProvider if not ui2 else ScriptedUI2WrongProvider if solver == 'wrong' else ScriptedUI2Provider
    results = engine.run_batch(batch, root, provider_factory=factory,''')
sub(S, """    report(root)
    return {'synthetic': True, 'passed': all(r['success'] for r in results), 'completed': len(results),
            'model_calls': 0, 'path': str(root)}""",
    """    report(root)
    expected_success = solver == 'reference'
    return {'synthetic': True, 'solver': solver, 'passed': all(r['success'] == expected_success for r in results),
            'completed': len(results), 'successes': sum(r['success'] for r in results), 'model_calls': 0,
            'path': str(root)}""")

C = 'src/ai4swe/cli.py'
sub(C, "    suite.add_argument('--codex-quota-ceiling', type=int, choices=(80, 95), default=80)\n",
    """    suite.add_argument('--codex-quota-ceiling', type=int, choices=(80, 95), default=80)
    suite.add_argument('--select', nargs='+', help='run only these frozen run IDs (suite run)')
    suite.add_argument('--model-requests', nargs='+', default=[], help='per-model request caps, e.g. luna-low=60')
    suite.add_argument('--model-tokens', nargs='+', default=[],
                       help='per-model conservative token caps, e.g. luna-low=900000')
    suite.add_argument('--solver', choices=('reference', 'wrong'), default='reference',
                       help='self-test policy; wrong applies UI-2 wrong policies that must fail')
""")
sub(C, "                    result = suite.self_test(root, args.tasks)\n",
    "                    result = suite.self_test(root, args.tasks, args.solver)\n")
sub(C, """                    result = suite.run(args.plan, root, args.deadline, args.max_trials, args.max_requests, args.max_tokens,
                                       args.codex_quota_ceiling,""",
    """                    def caps(items):
                        return {k: int(v) for k, v in (item.split('=', 1) for item in items)} or None
                    result = suite.run(args.plan, root, args.deadline, args.max_trials, args.max_requests, args.max_tokens,
                                       args.codex_quota_ceiling, select=args.select,
                                       max_requests_by_model=caps(args.model_requests),
                                       max_tokens_by_model=caps(args.model_tokens),""")
print('ok')
