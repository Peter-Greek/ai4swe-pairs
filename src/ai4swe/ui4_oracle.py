"""Controller-only UI-4 oracles (browser frontier tier, second design, December 2026).

UI-4 keeps the five UI-3 back-office families and makes each harder in the same three ways: more records with
running state, more interacting rules (several of them stated only on the site's own pages), and superseding
information that must replace what a page shows first (rate corrections, cycle counts, an HR change log, corrected
claims). Expected final form values are computed from each instance's raw data by applying the public rules. The
reference solvers (tests/fixtures/ui4_reference.py) are written separately, read only observations, and never
import this module. Each named variant applies one deliberately wrong rule; the generators keep only instances in
which every variant changes the answer, and the tests use them for the wrong-policy self-test. Grading is the
UI-3 grader: one check per target form (per field on sheet forms), data unchanged, every other form unchanged.
"""
from __future__ import annotations

from decimal import Decimal

from .ui3_oracle import amount, grade, initial_forms, money, same, text  # noqa: F401  (grade is shared)

RESERVE = 2
NIGHT_LIMIT = 2
REST = 11 * 60


# ------------------------------------------------------------------ expenses
def rate_for(raw, day, currency, variant=None):
    """USD per unit: the published rate of the most recent listed date on or before ``day``; corrections win."""
    if currency == 'USD':
        return Decimal(1)
    listed = sorted(raw['rates'])
    if variant == 'next-rate':
        used = [d for d in listed if d >= day][0]
    else:
        used = [d for d in listed if d <= day][-1]
    fixed = {(c['date'], c['currency']): c['value'] for c in raw['corrections']}
    if variant != 'no-corrections' and (used, currency) in fixed:
        return Decimal(fixed[(used, currency)])
    return Decimal(raw['rates'][used][currency])


def line_usd(raw, line, variant=None):
    return money(Decimal(line['amount']) * rate_for(raw, line['date'], line['currency'], variant))


def counted_lines(raw, claim, variant=None):
    out = []
    for line in claim['lines']:
        if line['category'] == 'Personal':
            continue
        if variant != 'ignore-trip' and not claim['start'] <= line['date'] <= claim['end']:
            continue
        out.append((line, line_usd(raw, line, variant)))
    return out


def caps(raw, claim, variant=None):
    tier = 1 if variant == 'ignore-tier' else raw['cities'][claim['city']]
    policy = raw['policy']
    return tier, Decimal(policy['meal_cap'][tier]), Decimal(policy['lodging_cap'][tier])


def meal_cap_for(raw, claim, day, variant=None):
    _, meal, _ = caps(raw, claim, variant)
    if variant != 'no-travel-day' and day in (claim['start'], claim['end']):
        return money(meal * raw['policy']['travel_pct'] / 100)
    return meal


def lodging_cap_for(raw, claim, day, variant=None):
    tier, _, lodging = caps(raw, claim, variant)
    amendment = raw['policy']['amendment']
    if variant != 'no-amendment' and tier == amendment['tier'] and day >= amendment['from']:
        return Decimal(amendment['lodging_cap'])
    return lodging


def expense_claim(raw, claim, variant=None):
    counted = counted_lines(raw, claim, variant)
    threshold = raw['policy']['receipt']
    if variant != 'ignore-receipts' and any(line['receipt'] == 'No' and usd > threshold for line, usd in counted):
        return {'decision': 'Reject', 'amount': '0.00'}
    total, meals = Decimal(0), {}
    for line, usd in counted:
        if line['category'] == 'Meals':
            if variant == 'per-line-meals':
                total += min(usd, meal_cap_for(raw, claim, line['date'], variant))
            else:
                meals[line['date']] = meals.get(line['date'], Decimal(0)) + usd
        elif line['category'] == 'Lodging':
            total += min(usd, lodging_cap_for(raw, claim, line['date'], variant))
        else:
            total += usd
    total += sum((min(v, meal_cap_for(raw, claim, d, variant)) for d, v in meals.items()), Decimal(0))
    if variant != 'ignore-advance':
        total = max(Decimal(0), total - Decimal(claim['advance']))
    return {'decision': 'Approve', 'amount': text(total)}


def expenses_answer(raw, variant=None):
    return {c['id']: expense_claim(raw, c, variant) for c in raw['claims']
            if c['employee'] == raw['target'] and c['status'] == 'Submitted'}


# ------------------------------------------------------------------ allocation
def opening_after_counts(raw, variant=None):
    stock = {w: dict(s) for w, s in raw['stock'].items()}
    if variant != 'ignore-counts':
        for count in raw['counts']:
            stock[count['warehouse']][count['sku']] = count['count']
    return stock


def allocation_answer(raw, variant=None):
    stock = opening_after_counts(raw, variant)
    customers = raw['customers']
    answer = {o['id']: 'Unallocated' for o in raw['orders']}
    queue = []
    for order in raw['orders']:
        if order['status'] != 'Open':
            continue
        if customers[order['customer']]['hold'] and variant != 'ignore-hold':
            answer[order['id']] = 'Hold'
            continue
        queue.append(order)

    def key(o):
        gold = customers[o['customer']]['tier'] == 'Gold'
        if variant == 'time-order':
            return (o['placed'], o['id'])
        if variant == 'ignore-tier':
            return (o['service'] != 'Express', o['placed'], o['id'])
        return (o['service'] != 'Express', not gold, o['placed'], o['id'])
    for order in sorted(queue, key=key):
        if variant == 'no-reserve':
            keep = 0
        elif variant == 'reserve-all':
            keep = RESERVE
        else:
            keep = RESERVE if order['service'] == 'Standard' else 0
        able = [w for w in sorted(stock) if all(stock[w][sku] - qty >= keep for sku, qty in order['lines'])]
        if not able:
            answer[order['id']] = 'Backorder'
            continue
        if order['home'] in able:
            chosen = order['home']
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
    frontier = list(found)
    while frontier:
        for child in raw['nesting'].get(frontier.pop(), []):
            if child not in found:
                found.add(child)
                frontier.append(child)
    return found


def hr_state(raw, variant=None):
    """Contract end dates and leave periods after applying the change log in date order."""
    contracts = {u['id']: u['contract_end'] for u in raw['users'] if u['type'] == 'Contractor'}
    leave = {u['id']: [tuple(p) for p in u.get('leave', [])] for u in raw['users']}
    if variant != 'ignore-changes':
        for change in sorted(raw['changes'], key=lambda c: (c['date'], c['user'])):
            user = change['user']
            if change['kind'] == 'extend':
                contracts[user] = change['to']
            elif change['kind'] == 'cancel':
                leave[user] = [p for p in leave[user] if p[0] != change['from']]
            elif change['kind'] == 'add':
                leave[user] = leave[user] + [(change['from'], change['to'])]
    return contracts, leave


def must_lose(raw, user, state, variant=None):
    if user['id'] in raw['exempt'] and variant != 'ignore-exempt':
        return False
    contracts, leave = state
    today = raw['today']
    if user['type'] == 'Contractor':
        end = contracts[user['id']]
        return end <= today if variant == 'end-inclusive' else end < today
    return any(start <= today <= stop for start, stop in leave[user['id']])


def access_paths(raw, user, variant=None):
    """The user's direct groups through which they reach a resource under review that they currently have."""
    review = raw['review'][:1] if variant == 'one-resource' else raw['review']
    paths = set()
    for resource in review:
        if variant != 'ignore-deny' and set(user['groups']) & set(raw['deny'][resource]):
            continue
        paths |= set(user['groups']) & reach(raw, resource, variant)
    return paths


def access_answer(raw, variant=None):
    state = hr_state(raw, variant)
    answer = {}
    for user in raw['users']:
        keep = list(user['groups'])
        paths = access_paths(raw, user, variant)
        if must_lose(raw, user, state, variant) and paths:
            keep = [] if variant == 'remove-all' else [g for g in keep if g not in paths]
        answer[user['id']] = sorted(keep)
    return answer


# ------------------------------------------------------------------ rota
def rota_answer(raw, variant=None):
    shifts = {p['name']: [(s['start'], s['end'], s['template'] == 'Night') for s in raw['existing']
                          if s['staff'] == p['name']] for p in raw['staff']}
    static = {name: sum(e - s for s, e, _ in items) for name, items in shifts.items()}
    away = {p['name']: set(p['unavailable']) for p in raw['staff']}
    if variant != 'ignore-requests':
        allowed = {'Approved', 'Pending'} if variant == 'pending-requests' else {'Approved'}
        for request in raw['requests']:
            if request['status'] in allowed:
                away[request['name']].add(request['day'])
    order = sorted(raw['open'], key=(lambda s: s['id']) if variant == 'id-order' else (lambda s: (s['start'], s['id'])))
    answer = {}
    for shift in order:
        night = shift['template'] == 'Night'
        eligible = []
        for person in raw['staff']:
            name = person['name']
            mine = shifts[name]
            if shift['skill'] not in person['skills'] or shift['day'] in away[name]:
                continue
            gap = 0 if variant == 'no-rest' else REST
            if any(not (end + gap <= shift['start'] or shift['end'] + gap <= start) for start, end, _ in mine):
                continue
            hours = sum(e - s for s, e, _ in mine)
            if variant != 'ignore-max' and hours + shift['end'] - shift['start'] > person['max_hours'] * 60:
                continue
            if night and variant != 'ignore-nights' and sum(n for _, _, n in mine) + 1 > NIGHT_LIMIT:
                continue
            load = static[name] if variant == 'static-hours' else hours
            eligible.append((load, name) if variant == 'alpha-tie' else (load, len(mine), name))
        if eligible:
            name = min(eligible)[-1]
            shifts[name].append((shift['start'], shift['end'], night))
            answer[shift['id']] = name
        else:
            answer[shift['id']] = 'Agency'
    return answer


# ------------------------------------------------------------------ claims
def claims_answer(raw, variant=None):
    plan = raw['plan']
    fees = {f['code']: f for f in raw['fees']}
    network = {p['name']: p['network'] for p in raw['providers']}
    ded = {m['name']: Decimal(m['deductible_met']) for m in raw['members']}
    oop = {m['name']: Decimal(m['oop_met']) for m in raw['members']}
    replaced = {c['replaces'] for c in raw['claims'] if c['replaces']}
    order = sorted(raw['claims'], key=(lambda c: c['id']) if variant == 'id-order' else (lambda c: (c['date'], c['id'])))
    answer = {}
    for claim in order:
        who = claim['member']
        zero = {'plan': '0.00', 'member': '0.00'}
        if claim['duplicate_of'] and variant != 'ignore-duplicates':
            answer[claim['id']] = zero
            continue
        if claim['id'] in replaced and variant != 'ignore-corrections':
            answer[claim['id']] = zero
            continue
        if network[claim['provider']] != 'In network':
            answer[claim['id']] = {'plan': '0.00', 'member': text(claim['billed'])}
            continue
        fee = fees[claim['code']]
        if fee['auth'] and not claim['auth'] and variant != 'ignore-auth':
            answer[claim['id']] = zero
            continue
        allowed = Decimal(claim['billed'] if variant == 'billed' else fee['allowed'])
        ded_left = Decimal(plan['deductible']) - ded[who]
        oop_left = Decimal(plan['oop_max']) - oop[who]
        if variant != 'individual-only':
            ded_left = min(ded_left, Decimal(plan['family_deductible']) - sum(ded.values()))
            oop_left = min(oop_left, Decimal(plan['family_oop']) - sum(oop.values()))
        ded_left, oop_left = max(ded_left, Decimal(0)), max(oop_left, Decimal(0))
        if fee['office_visit']:
            member = min(Decimal(plan['copay']), allowed)
            towards = Decimal(0)
            if variant == 'copay-deductible':
                towards = min(member, ded_left)
        else:
            towards = min(allowed, ded_left)
            member = towards + money((allowed - towards) * Decimal(plan['coinsurance']) / 100)
        if variant != 'no-oop':
            member = min(member, oop_left)
        ded[who] += min(towards, member)
        oop[who] += member
        answer[claim['id']] = {'plan': text(allowed - member), 'member': text(member)}
    return answer


# ------------------------------------------------------------------ forms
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
    raise ValueError('unknown UI-4 family')


def expected(spec, raw):
    return {'forms': forms(spec['family'], raw)}


VARIANTS = {
    'expenses': ('next-rate', 'no-corrections', 'ignore-trip', 'ignore-receipts', 'per-line-meals', 'ignore-tier',
                 'no-travel-day', 'no-amendment', 'ignore-advance'),
    'allocation': ('time-order', 'ignore-tier', 'ignore-hold', 'ignore-counts', 'no-reserve', 'reserve-all',
                   'fallback-alpha', 'opening-stock'),
    'access': ('direct-only', 'one-resource', 'end-inclusive', 'ignore-changes', 'ignore-exempt', 'ignore-deny',
               'remove-all'),
    'rota': ('id-order', 'no-rest', 'ignore-max', 'static-hours', 'ignore-requests', 'pending-requests',
             'ignore-nights', 'alpha-tie'),
    'claims': ('id-order', 'ignore-duplicates', 'ignore-corrections', 'ignore-auth', 'billed', 'copay-deductible',
               'no-oop', 'individual-only'),
}


def all_variants(family):
    return VARIANTS[family]
