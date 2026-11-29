"""Prospective coding instances. Development examples remain public; new private seeds stay here."""
import json
import random
from dataclasses import replace

from . import reasoning_cases as cases

VERSION = 'coding-measurement-1'
SEED = 261124710


def holdout_scale(name, rng):
    """Full-contract performance instance with an independent oracle."""
    if name == 'portfolio':
        projects = [{'id': f'H{i:02}', 'cost': rng.randrange(1, 5), 'value': rng.randrange(2, 30),
                     'requires': [], 'conflicts': []} for i in range(18)]
        # Independent knapsack DP oracle for a new full-size performance instance.
        states = {0: (0, ())}
        for project in projects:
            for cost, (value, ids) in list(states.items()):
                nxt = cost + project['cost']
                candidate = value + project['value'], ids + (project['id'],)
                if nxt <= 21 and (nxt not in states or (-candidate[0], candidate[1]) < (-states[nxt][0], states[nxt][1])):
                    states[nxt] = candidate
        cost, (value, ids) = min(states.items(), key=lambda item: (-item[1][0], item[0], item[1][1]))
        expected = {'ids': list(ids), 'cost': cost, 'value': value}
        rng.shuffle(projects)
        return {'id': 'holdout-scale', 'args': [projects, 21], 'expected': expected}
    elif name == 'route':
        graph = [[[i + 1, 1]] if i < 59 else [] for i in range(60)]
        for i in range(60):
            graph[i].extend([[rng.randrange(60), rng.randrange(7)] for _ in range(2)])
        args = [graph, [rng.randrange(9) for _ in graph], 25, 0, 59, 0, True]
        return cases.case('holdout-scale', args, cases.route_oracle)
    elif name == 'ledger':
        names = [f'a{i}' for i in range(12)]
        events = []
        for i in range(2000):
            event = {'id': f'e{rng.randrange(i + 1)}', 'seq': rng.randrange(300)}
            if i % 4:
                event.update(kind='transfer', src=rng.choice(names), dst=rng.choice(names), amount=rng.randrange(-2, 100))
            else:
                event.update(kind='reverse', target=f'e{rng.randrange(i + 1)}')
            events.append(event)
        return cases.case('holdout-scale', [{n: 500 for n in names}, events], cases.ledger_oracle)
    else:
        names = [f'p{i}' for i in range(8)]
        rng.shuffle(names)
        catalog = {n: [{'version': v, 'deps': [[names[(i + 1) % 8], v, v]]} for v in range(1, 5)]
                   for i, n in enumerate(names)}
        return {'id': 'holdout-scale', 'args': [catalog, [[names[0], 2, 4]]],
                'expected': {n: 4 for n in names}}


def build(development):
    result = {}
    factories = [('portfolio', cases.portfolio_cases), ('route', cases.route_cases),
                 ('ledger', cases.ledger_cases), ('packages', cases.package_cases)]
    for offset, (name, factory) in enumerate(factories):
        source = development['reason-' + name]
        _, generated = factory(SEED + offset)
        seeded = next(value for key, value in generated.items() if key.startswith('seeded-'))
        rng = random.Random(SEED + 100 + offset)
        scale = holdout_scale(name, rng)
        identifier = 'measure-' + name
        result[identifier] = replace(source, id=identifier, suite=VERSION,
            private_cases={'holdout-seeded': tuple({**v, 'id': 'holdout-' + v['id']} for v in seeded),
                           'holdout-scale': (scale,)},
            public_tests='# Development examples only; prospective private instances are separate.\n'
                         + json.dumps(source.public_cases, indent=2))
    return result
