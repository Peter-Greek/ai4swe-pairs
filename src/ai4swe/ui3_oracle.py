"""Controller-only UI-3 oracles and the grader (browser frontier tier, December 2026).

Expected final form values are computed from each instance's raw data by applying the public rules in the goal.
The reference solvers (tests/fixtures/ui3_reference.py) are written separately, read only observations, and never
import this module. Named variants apply one deliberately wrong rule each; the generators use them to make sure
every trap changes the answer, and the tests use them for the wrong-policy self-test.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from .ui2_oracle import data_hash

CENT = Decimal('0.01')


def money(value):
    return Decimal(value).quantize(CENT, ROUND_HALF_UP)


def text(value):
    return f'{money(value):.2f}'


# ------------------------------------------------------------------ expenses
def rate_for(raw, day, currency, variant=None):
    if currency == 'USD':
        return Decimal(1)
    listed = sorted(raw['rates'])
    if variant == 'next-rate':
        later = [d for d in listed if d >= day]
        return Decimal(raw['rates'][later[0]][currency])
    earlier = [d for d in listed if d <= day]
    return Decimal(raw['rates'][earlier[-1]][currency])


def expense_claim(raw, claim, variant=None):
    policy = raw['policy']
    counted = []
    for line in claim['lines']:
        if line['category'] == 'Personal':
            continue
        if variant != 'ignore-trip' and not claim['start'] <= line['date'] <= claim['end']:
            continue
        usd = money(Decimal(line['amount']) * rate_for(raw, line['date'], line['currency'], variant))
        counted.append((line, usd))
    if variant != 'ignore-receipts' and any(line['receipt'] == 'No' and usd > policy['receipt'] for line, usd in counted):
        return {'decision': 'Reject', 'amount': '0.00'}
    total, meals = Decimal(0), {}
    for line, usd in counted:
        if line['category'] == 'Meals':
            if variant == 'per-line-meals':
                total += min(usd, Decimal(policy['meal_cap']))
            else:
                meals[line['date']] = meals.get(line['date'], Decimal(0)) + usd
        elif line['category'] == 'Lodging':
            total += min(usd, Decimal(policy['lodging_cap']))
        else:
            total += usd
    total += sum((min(v, Decimal(policy['meal_cap'])) for v in meals.values()), Decimal(0))
    return {'decision': 'Approve', 'amount': text(total)}


def expenses_answer(raw, variant=None):
    return {c['id']: expense_claim(raw, c, variant) for c in raw['claims']
            if c['employee'] == raw['target'] and c['status'] == 'Submitted'}


# ------------------------------------------------------------------ allocation
def allocation_answer(raw, variant=None):
    stock = {w: dict(s) for w, s in raw['stock'].items()}
    opened = [o for o in raw['orders'] if o['status'] == 'Open']
    if variant == 'time-order':
        queue = sorted(opened, key=lambda o: (o['placed'], o['id']))
    else:
        queue = sorted(opened, key=lambda o: (o['service'] != 'Express', o['placed'], o['id']))
    answer = {o['id']: 'Unallocated' for o in raw['orders']}
    for order in queue:
        able = [w for w in sorted(stock) if all(stock[w][sku] >= qty for sku, qty in order['lines'])]
        if not able:
            answer[order['id']] = 'Backorder'
            continue
        if order['region'] in able:
            chosen = order['region']
        elif variant == 'home-only':
            answer[order['id']] = 'Backorder'
            continue
        elif variant == 'fallback-alpha':
            chosen = able[0]
        else:
            chosen = min(able, key=lambda w: (-sum(stock[w].values()), w))
        answer[order['id']] = chosen
        if variant != 'opening-stock':
            for sku, qty in order['lines']:
                stock[chosen][sku] -= qty
    return answer


# ------------------------------------------------------------------ access
def reach(raw, resource, variant=None):
    """Groups whose direct members have the resource: granting groups and, at any depth, their member groups."""
    found = set(raw['grants'][resource])
    if variant == 'direct-only':
        return found
    changed = True
    while changed:
        changed = False
        for parent, children in raw['nesting'].items():
            if parent in found:
                for child in children:
                    if child not in found:
                        found.add(child)
                        changed = True
    return found


def must_lose(raw, user, variant=None):
    today = raw['today']
    if user['type'] == 'Contractor':
        end = user['contract_end']
        return end <= today if variant == 'end-inclusive' else end < today
    if variant == 'ignore-leave':
        return False
    return any(start <= today <= stop for start, stop in user.get('leave', []))


def access_answer(raw, variant=None):
    groups = reach(raw, raw['resource'], variant)
    answer = {}
    for user in raw['users']:
        keep = list(user['groups'])
        if must_lose(raw, user, variant) and set(keep) & groups:
            keep = [] if variant == 'remove-all' else [g for g in keep if g not in groups]
        answer[user['id']] = sorted(keep)
    return answer


# ------------------------------------------------------------------ rota
def rota_answer(raw, variant=None):
    shifts = {p['name']: [(s['start'], s['end']) for s in raw['existing'] if s['staff'] == p['name']] for p in raw['staff']}
    static = {name: sum(e - s for s, e in items) for name, items in shifts.items()}
    order = sorted(raw['open'], key=(lambda s: s['id']) if variant == 'id-order' else (lambda s: (s['start'], s['id'])))
    answer = {}
    for shift in order:
        eligible = []
        for person in raw['staff']:
            if shift['skill'] not in person['skills'] or shift['day'] in person['unavailable']:
                continue
            clash = False
            for start, end in shifts[person['name']]:
                gap = 0 if variant == 'no-rest' else 11 * 60
                if not (end + gap <= shift['start'] or shift['end'] + gap <= start):
                    clash = True
                    break
            if clash:
                continue
            hours = sum(e - s for s, e in shifts[person['name']])
            if variant != 'ignore-max' and hours + shift['end'] - shift['start'] > person['max_hours'] * 60:
                continue
            eligible.append((static[person['name']] if variant == 'static-hours' else hours, person['name']))
        if eligible:
            name = min(eligible)[1]
            shifts[name].append((shift['start'], shift['end']))
            answer[shift['id']] = name
        else:
            answer[shift['id']] = 'Agency'
    return answer


# ------------------------------------------------------------------ claims
def claims_answer(raw, variant=None):
    plan = raw['plan']
    deductible_left = Decimal(plan['deductible'] - plan['deductible_met'])
    oop_left = Decimal(plan['oop_max'] - plan['oop_met'])
    network = {p['name']: p['network'] for p in raw['providers']}
    fees = {f['code']: f for f in raw['fees']}
    order = sorted(raw['claims'], key=(lambda c: c['id']) if variant == 'id-order' else (lambda c: (c['date'], c['id'])))
    answer = {}
    for claim in order:
        if claim['duplicate_of'] and variant != 'ignore-duplicates':
            answer[claim['id']] = {'plan': '0.00', 'member': '0.00'}
            continue
        if network[claim['provider']] != 'In network':
            answer[claim['id']] = {'plan': '0.00', 'member': text(claim['billed'])}
            continue
        fee = fees[claim['code']]
        allowed = Decimal(claim['billed'] if variant == 'billed' else fee['allowed'])
        if fee['office_visit']:
            member = min(Decimal(plan['copay']), allowed)
            if variant == 'copay-deductible':
                deductible_left = max(Decimal(0), deductible_left - member)
            if variant != 'no-oop':
                member = min(member, oop_left)
            oop_left -= member
        else:
            towards = min(allowed, deductible_left)
            coinsurance = money((allowed - towards) * Decimal(plan['coinsurance']) / 100)
            member = towards + coinsurance
            if variant != 'no-oop':
                member = min(member, oop_left)
            # The deductible part is paid before coinsurance, so a cap can only cut into coinsurance first.
            deductible_left -= min(towards, member)
            oop_left -= member
        answer[claim['id']] = {'plan': text(allowed - member), 'member': text(member)}
    return answer


# ------------------------------------------------------------------ forms and grading
def forms(family, raw, variant=None):
    """Expected values of the forms the goal asks to change: {form key: {field: value}}."""
    if family == 'expenses':
        return {'claim-' + k.lower(): v for k, v in expenses_answer(raw, variant).items()}
    if family == 'allocation':
        return {'sheet': {'ord-' + k.split('-')[1]: v for k, v in allocation_answer(raw, variant).items()}}
    if family == 'access':
        answer = access_answer(raw, variant)
        return {'user-' + u['id']: {'groups': answer[u['id']]} for u in raw['users'] if answer[u['id']] != sorted(u['groups'])}
    if family == 'rota':
        return {'sheet': {'shift-' + k.split('-')[1]: v for k, v in rota_answer(raw, variant).items()}}
    if family == 'claims':
        values = {}
        for key, value in claims_answer(raw, variant).items():
            number = key.split('-')[1]
            values['plan-' + number], values['member-' + number] = value['plan'], value['member']
        return {'sheet': values}
    raise ValueError('unknown UI-3 family')


def expected(spec, raw):
    return {'forms': forms(spec['family'], raw)}


def amount(value):
    if not isinstance(value, str):
        return None
    cleaned = value.strip().replace(',', '').removeprefix('$').strip()
    try:
        number = Decimal(cleaned)
    except InvalidOperation:
        return None
    return number.quantize(CENT, ROUND_HALF_UP) if number == number.quantize(CENT, ROUND_HALF_UP) else None


def same(field, got, want):
    if field['kind'] == 'checks':
        return isinstance(got, list) and sorted(map(str, got)) == sorted(want)
    if field['kind'] == 'text' and field.get('number'):
        value = amount(got)
        return value is not None and value == Decimal(want)
    return isinstance(got, str) and got.strip() == want


def initial_forms(view):
    return {key: {f['name']: f['initial'] for f in form['fields']} for key, form in view['forms'].items()}


def grade(task, state):
    """Return named checks. ``state`` is untrusted guest export data."""
    spec, want = task.initial, task.expected['forms']
    view = spec['data']
    state = state if isinstance(state, dict) else {}
    checks = {'data-unchanged': {'passed': state.get('data_sha256') == data_hash(view)}}
    app = state.get('state') if isinstance(state.get('state'), dict) else {}
    saved = app.get('forms') if isinstance(app.get('forms'), dict) else {}
    for key, fields in want.items():
        got = saved.get(key) if isinstance(saved.get(key), dict) else {}
        definitions = {f['name']: f for f in view['forms'][key]['fields']}
        if key == 'sheet':
            for name, value in fields.items():
                checks[name] = {'passed': same(definitions[name], got.get(name), value)}
        else:
            checks[key] = {'passed': all(same(definitions[n], got.get(n), v) for n, v in fields.items())}
    initial = initial_forms(view)
    others = [k for k in initial if k not in want]
    checks['others-unchanged'] = {'passed': set(saved) == set(initial) and all(saved.get(k) == initial[k] for k in others)}
    return checks


def all_variants(family):
    return {'expenses': ('next-rate', 'ignore-trip', 'ignore-receipts', 'per-line-meals'),
            'allocation': ('time-order', 'home-only', 'fallback-alpha', 'opening-stock'),
            'access': ('direct-only', 'end-inclusive', 'ignore-leave', 'remove-all'),
            'rota': ('id-order', 'no-rest', 'ignore-max', 'static-hours'),
            'claims': ('id-order', 'ignore-duplicates', 'billed', 'copay-deductible', 'no-oop')}[family]


def iso(day):
    return day.isoformat() if isinstance(day, date) else day


def days_between(first, last):
    start, end = date.fromisoformat(first), date.fromisoformat(last)
    return [(start + timedelta(n)).isoformat() for n in range((end - start).days + 1)]
