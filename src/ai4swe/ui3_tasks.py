"""UI-3: harder seeded browser fixtures for the browser frontier tier (December 2026).

Five families on one generic server-rendered site engine (``Site3`` in the guest worker): expenses (currency
conversion with date fallback, per-day caps and a rejection rule), allocation (greedy warehouse allocation with
running stock), access (revocation through nested groups), rota (shift assignment with rest and hour limits) and
claims (insurance adjudication with a running deductible and out-of-pocket maximum). Each family has screen
instances ``cal1``-``cal3`` and measurement instances ``r1``-``r4`` with disjoint seeds. ``initial`` is the public
site view sent only to the disposable action VM; the raw data stays on the controller, where ``ui3_oracle``
computes the expected form values from it. Models see the goal and their own observations only.
"""
from __future__ import annotations

import random
from datetime import date, timedelta
from decimal import Decimal

from . import ui3_oracle as oracle
from .tasks import TASKS, Task
from .ui2_tasks import COMMON

VERSION = 'ui-3'
FAMILIES = ('expenses', 'allocation', 'access', 'rota', 'claims')
SCREEN_SEEDS = ('cal1', 'cal2', 'cal3')
MEASURE_SEEDS = ('r1', 'r2', 'r3', 'r4')
RAW = {}

PEOPLE = ['Ana Ruiz', 'Ben Okafor', 'Chen Wei', 'Dana Kim', 'Eli Moss', 'Farah Aziz', 'Gus Pratt', 'Hana Sato']
FIRST = ['Ada', 'Bo', 'Cy', 'Dev', 'Eve', 'Finn', 'Gia', 'Hal', 'Ida', 'Jo', 'Kai', 'Lea', 'Max', 'Nia', 'Oli', 'Pia']
LAST = ['Arden', 'Brook', 'Cole', 'Drake', 'Ellis', 'Frost', 'Grant', 'Hale', 'Irwin', 'Jett', 'Kerr', 'Lund']


def view(title, home, nav, pages=None, collections=None, items=None, forms=None):
    return {'title': title, 'home': home, 'nav': [['/', 'Home']] + nav, 'pages': pages or {},
            'collections': collections or {}, 'items': items or {}, 'forms': forms or {}}


def differs(family, raw, answer):
    return all(oracle.forms(family, raw, v) != answer for v in oracle.all_variants(family))


# ---------------------------------------------------------------- expenses
RATE_RANGES = {'EUR': (104, 112), 'GBP': (124, 132), 'CAD': (70, 76)}
MERCHANTS = {'Meals': ['Cafe Lumen', 'Bistro Nord', 'Harbor Grill', 'Market Deli', 'Noodle House'],
             'Lodging': ['Hotel Meridian', 'Parkside Inn'], 'Taxi': ['City Cabs', 'Metro Taxi'],
             'Supplies': ['Paper and Co'], 'Personal': ['Gift Shop', 'Spa Retreat'], 'Airfare': ['Northwind Air']}


def expense_claim(rng, number, owner, status):
    start = date(2026, 11, 4) + timedelta(rng.randrange(0, 18))
    nights = rng.choice((2, 3, 3))
    end = start + timedelta(nights)
    currency = rng.choice(('EUR', 'GBP', 'CAD'))
    lines = [{'date': (start - timedelta(1) if rng.random() < .35 else start).isoformat(), 'category': 'Airfare',
              'amount': str(rng.randrange(240, 690)), 'currency': 'USD'}]
    for night in range(nights):
        lines.append({'date': (start + timedelta(night)).isoformat(), 'category': 'Lodging',
                      'amount': str(rng.randrange(118, 196)), 'currency': currency})
    for offset in range(nights + 1):
        for _ in range(rng.choice((0, 1, 1, 2))):
            lines.append({'date': (start + timedelta(offset)).isoformat(), 'category': 'Meals',
                          'amount': f'{rng.randrange(14, 46)}{rng.choice(("", ".50"))}', 'currency': currency})
    lines.append({'date': (start + timedelta(rng.randrange(0, nights + 1))).isoformat(), 'category': 'Taxi',
                  'amount': str(rng.randrange(16, 58)), 'currency': currency})
    if rng.random() < .4:
        lines.append({'date': (start + timedelta(rng.randrange(0, nights + 1))).isoformat(), 'category': 'Personal',
                      'amount': str(rng.randrange(20, 80)), 'currency': currency})
    if rng.random() < .3:
        lines.append({'date': (end + timedelta(1)).isoformat(), 'category': rng.choice(('Taxi', 'Meals')),
                      'amount': str(rng.randrange(18, 40)), 'currency': currency})
    for line in lines:
        line['merchant'] = rng.choice(MERCHANTS[line['category']])
        line['receipt'] = 'No' if rng.random() < .12 else 'Yes'
    lines.sort(key=lambda x: (x['date'], x['category']))
    return {'id': f'CLM-{number}', 'employee': owner, 'status': status, 'start': start.isoformat(),
            'end': end.isoformat(), 'lines': lines}


def expense_features(raw, answer):
    found = set()
    policy, listed = raw['policy'], set(raw['rates'])
    for claim in raw['claims']:
        if claim['employee'] != raw['target'] or claim['status'] != 'Submitted':
            continue
        approved = answer[claim['id']]['decision'] == 'Approve'
        found.add('approve' if approved else 'reject')
        meals = {}
        for line in claim['lines']:
            inside = claim['start'] <= line['date'] <= claim['end']
            if line['category'] == 'Personal':
                found.add('personal')
                continue
            if not inside:
                found.add('outside')
                continue
            usd = oracle.money(Decimal(line['amount']) * oracle.rate_for(raw, line['date'], line['currency']))
            if approved and line['currency'] != 'USD' and line['date'] not in listed:
                found.add('fallback')
            if approved and line['category'] == 'Lodging' and usd > policy['lodging_cap']:
                found.add('lodging-cap')
            if approved and line['receipt'] == 'No':
                found.add('small-no-receipt')
            if line['category'] == 'Meals':
                meals.setdefault(line['date'], []).append(usd)
        if approved and any(len(v) >= 2 and sum(v) > policy['meal_cap'] for v in meals.values()):
            found.add('meal-cap')
    return found


def expenses(seed):
    rng = random.Random(f'ui3-expenses-{seed}')
    first = date(2026, 11, 2)
    while True:
        business = [first + timedelta(n) for n in range(30) if (first + timedelta(n)).weekday() < 5]
        holiday = rng.choice(business[4:-4])
        listed = [d for d in business if d != holiday]
        rates = {d.isoformat(): {} for d in listed}
        for currency, (low, high) in RATE_RANGES.items():
            value = rng.randrange(low, high)
            for day in listed:
                value = min(high, max(low, value + rng.choice((-1, 0, 0, 1))))
                rates[day.isoformat()][currency] = f'{value / 100:.2f}'
        policy = {'meal_cap': rng.choice((55, 60, 65)), 'lodging_cap': rng.choice((150, 160, 170)),
                  'receipt': rng.choice((40, 50, 60))}
        employees = rng.sample(PEOPLE, 4)
        target = employees[0]
        ids = sorted(rng.sample(range(100, 999), 8))
        owners = [target] * 4 + [rng.choice(employees[1:]) for _ in range(4)]
        rng.shuffle(owners)
        mine = ['Submitted', 'Submitted', 'Submitted', 'Approved']
        rng.shuffle(mine)
        mine = iter(mine)
        claims = [expense_claim(rng, n, o, next(mine) if o == target else rng.choice(('Submitted', 'Approved')))
                  for n, o in zip(ids, owners, strict=True)]
        raw = {'rates': rates, 'policy': policy, 'employees': employees, 'target': target, 'claims': claims}
        answer = oracle.expenses_answer(raw)
        need = {'approve', 'reject', 'personal', 'outside', 'fallback', 'lodging-cap', 'small-no-receipt', 'meal-cap'}
        if need <= expense_features(raw, answer) and differs('expenses', raw, oracle.forms('expenses', raw)):
            break
    approved = {c['id']: oracle.expense_claim(raw, c) for c in claims if c['status'] == 'Approved'}
    items, forms = {}, {}
    for claim in claims:
        key = 'claim-' + claim['id'].lower()
        done = approved.get(claim['id'])
        forms[key] = {'title': 'claim ' + claim['id'], 'button': 'Save claim', 'fields': [
            {'name': 'decision', 'label': 'Decision', 'kind': 'select', 'options': ['Pending', 'Approve', 'Reject'],
             'initial': done['decision'] if done else 'Pending'},
            {'name': 'amount', 'label': 'Reimbursed amount (USD)', 'kind': 'text', 'number': True,
             'initial': done['amount'] if done else ''}]}
        items[claim['id']] = {'collection': '/claims', 'title': 'Claim ' + claim['id'], 'form': key, 'blocks': [
            {'p': f'Employee: {claim["employee"]}. Trip: {claim["start"]} to {claim["end"]} (first and last day). '
                  f'Status: {claim["status"]}.'},
            {'table': [['Date', 'Category', 'Merchant', 'Amount', 'Currency', 'Receipt'],
                       [[x['date'], x['category'], x['merchant'], x['amount'], x['currency'], x['receipt']]
                        for x in claim['lines']]]}]}
    site = view('Northwind expenses', 'Synthetic expense claims. Open Claims to review each claim; rates and policy '
                'limits are on their own pages.', [['/claims', 'Claims'], ['/rates', 'Rates'], ['/policy', 'Policy']],
                pages={'/rates': {'title': 'Exchange rates', 'blocks': [
                           {'p': 'USD per 1 unit of each currency. Rates are published on business days only.'},
                           {'table': [['Date', 'EUR', 'GBP', 'CAD'],
                                      [[d, v['EUR'], v['GBP'], v['CAD']] for d, v in sorted(rates.items())]]}]},
                       '/policy': {'title': 'Expense policy', 'blocks': [
                           {'p': f'Daily meal cap: ${policy["meal_cap"]} per calendar day (all meal lines of that day '
                                 'together).'},
                           {'p': f'Nightly lodging cap: ${policy["lodging_cap"]} per lodging line (one line per night).'},
                           {'p': f'Receipt threshold: ${policy["receipt"]}.'}]}},
                collections={'/claims': {'title': 'Claims', 'columns': ['Claim', 'Employee', 'Trip', 'Status'],
                                         'rows': [{'id': c['id'], 'cells': [c['id'], c['employee'],
                                                   f'{c["start"]} to {c["end"]}', c['status']]} for c in claims],
                                         'page_size': 5, 'prefix': 'claim-',
                                         'filter': {'column': 1, 'label': 'Employee', 'name': 'employee'}}},
                items=items, forms=forms)
    goal = (f'On the expenses site, process every claim of {target} whose status is Submitted; leave every other '
            f'claim, including {target}\'s claims with another status, exactly as it is. For each such claim: '
            '(1) A line counts only if its date is within the trip (first to last day, inclusive) and its category '
            'is not Personal; other lines are ignored entirely. (2) Convert each counted line to USD: amount times '
            'the Rates page rate (USD per unit) for the line\'s date; if that date is not listed, use the most recent '
            'earlier listed date. USD lines are not converted. Round each converted line to cents, half up. (3) If '
            'any counted line whose USD value is greater than the receipt threshold on the Policy page has Receipt '
            'No, set Decision to Reject and the amount to 0.00. (4) Otherwise set Decision to Approve and the '
            'amount to the reimbursable total with two decimals: Meals are reimbursed per calendar day up to the '
            'daily meal cap (add that day\'s meal lines, then cap); each Lodging line up to the nightly lodging '
            'cap; Airfare, Taxi and Supplies in full. Save each processed claim with its Save button.')
    return raw, site, goal


# ---------------------------------------------------------------- allocation
WAREHOUSES = {'Albany': 'East', 'Boise': 'West', 'Camden': 'Central'}
PRODUCTS = {'P-11': 'Wall bracket', 'P-24': 'Cable reel', 'P-37': 'Hinge set', 'P-52': 'Lamp kit', 'P-68': 'Fan unit'}
CUSTOMERS = ['Acme Tools', 'Birch Labs', 'Cobalt Foods', 'Delta Print', 'Elm Studio', 'Fjord Ships', 'Gale Works']


def allocation(seed):
    rng = random.Random(f'ui3-allocation-{seed}')
    skus = sorted(rng.sample(sorted(PRODUCTS), 4))
    while True:
        stock = {w: {s: rng.randrange(1, 12) for s in skus} for w in WAREHOUSES}
        ids = sorted(rng.sample(range(1000, 9999), 9))
        services = ['Express'] * 4 + ['Standard'] * 5
        rng.shuffle(services)
        times = sorted(rng.sample(range(7 * 60, 12 * 60), 9))
        rng.shuffle(times)
        cancelled = rng.randrange(9)
        orders = []
        for index, (number, service, placed) in enumerate(zip(ids, services, times, strict=True)):
            lines = [(s, rng.randrange(1, 6)) for s in sorted(rng.sample(skus, rng.choice((1, 2, 2, 3))))]
            orders.append({'id': f'ORD-{number}', 'customer': rng.choice(CUSTOMERS),
                           'region': rng.choice(sorted(WAREHOUSES.values())), 'service': service,
                           'placed': f'{placed // 60:02d}:{placed % 60:02d}',
                           'status': 'Cancelled' if index == cancelled else 'Open', 'lines': lines})
        raw = {'stock': stock, 'orders': orders, 'skus': skus, 'regions': dict(WAREHOUSES)}
        # Orders name a region; the warehouse serving that region is the home warehouse.
        home = {region: w for w, region in WAREHOUSES.items()}
        raw_oracle = {**raw, 'orders': [{**o, 'region': home[o['region']]} for o in orders]}
        answer = oracle.allocation_answer(raw_oracle)
        values = list(answer.values())
        fallback = sum(1 for o in raw_oracle['orders'] if answer[o['id']] not in {'Backorder', 'Unallocated', o['region']})
        if (1 <= values.count('Backorder') <= 2 and fallback >= 2
                and all(oracle.allocation_answer(raw_oracle, v) != answer for v in oracle.all_variants('allocation'))):
            break
    options = ['Unallocated'] + sorted(WAREHOUSES) + ['Backorder']
    items = {o['id']: {'collection': '/orders', 'title': 'Order ' + o['id'], 'blocks': [
        {'p': f'Customer: {o["customer"]}. Region: {o["region"]}. Service: {o["service"]}. Placed: {o["placed"]}. '
              f'Status: {o["status"]}.'},
        {'table': [['Product', 'Description', 'Quantity'], [[s, PRODUCTS[s], str(q)] for s, q in o['lines']]]}]}
        for o in orders}
    forms = {'sheet': {'title': 'the allocation sheet', 'button': 'Save allocation sheet', 'fields': [
        {'name': 'ord-' + o['id'].split('-')[1], 'label': o['id'], 'kind': 'select', 'options': options,
         'initial': 'Unallocated'} for o in sorted(orders, key=lambda o: o['id'])]}}
    site = view('Northwind fulfilment', 'Synthetic order fulfilment. Orders list today\'s orders; each order page '
                'shows its lines. Allocate on the Allocation sheet.',
                [['/orders', 'Orders'], ['/warehouses', 'Warehouses'], ['/allocate', 'Allocation sheet']],
                pages={'/warehouses': {'title': 'Warehouses', 'blocks': [
                           {'p': 'Opening stock at 07:00, before today\'s allocations. This page does not change '
                                 'when you allocate.'},
                           {'table': [['Warehouse', 'Serves region'] + skus,
                                      [[w, WAREHOUSES[w]] + [str(stock[w][s]) for s in skus] for w in sorted(stock)]]}]},
                       '/allocate': {'title': 'Allocation sheet', 'form': 'sheet', 'blocks': [
                           {'p': 'Choose a warehouse, Backorder or Unallocated for every order, then save the sheet.'}]}},
                collections={'/orders': {'title': 'Orders', 'columns': ['Order', 'Customer', 'Region', 'Service',
                                                                        'Placed', 'Status'],
                                         'rows': [{'id': o['id'], 'cells': [o['id'], o['customer'], o['region'],
                                                   o['service'], o['placed'], o['status']]} for o in orders],
                                         'page_size': 5, 'prefix': 'order-'}},
                items=items, forms=forms)
    goal = ('Allocate today\'s orders on the Allocation sheet of the fulfilment site. Process the Open orders one at '
            'a time: all Express orders first, then all Standard orders; within each service, earlier Placed time '
            'first. An order ships whole from a single warehouse that still has enough stock for every line of the '
            'order (each order\'s page lists its lines): the opening stock on the Warehouses page minus what you '
            'allocated to earlier orders. If the warehouse that serves the order\'s region can ship it, choose that '
            'warehouse. Otherwise choose, among the warehouses that can ship it, the one with the largest total '
            'remaining stock at that moment (all products added together); on a tie, the alphabetically first. '
            'Allocating reduces that warehouse\'s stock by the order\'s quantities. If no warehouse can ship the '
            'whole order, choose Backorder (stock unchanged). Cancelled orders stay Unallocated. Set every order on '
            'the Allocation sheet and save the sheet.')
    return raw_oracle, site, goal


# ---------------------------------------------------------------- access
GROUPS = ['analytics', 'billing-ops', 'contractors', 'data-core', 'eng-all', 'eng-platform', 'finance', 'oncall',
          'qa-team', 'support-t2', 'vpn-base', 'build-sys']
RESOURCES = ['Payroll DB', 'Prod Console', 'Data Lake', 'Billing API', 'Build Server']
TODAY = '2026-12-07'


def shift_day(days):
    return (date.fromisoformat(TODAY) + timedelta(days)).isoformat()


def depth_two(raw, resource):
    """Groups that reach the resource only through two or more nesting steps."""
    grants = set(raw['grants'][resource])
    one = {c for g in grants for c in raw['nesting'].get(g, [])}
    return oracle.reach(raw, resource) - grants - one


def access(seed):
    rng = random.Random(f'ui3-access-{seed}')
    while True:
        groups = sorted(rng.sample(GROUPS, 8))
        order = groups[:]
        rng.shuffle(order)
        nesting = {g: sorted(rng.sample(order[i + 1:], min(len(order) - i - 1, rng.choice((0, 1, 1, 2)))))
                   for i, g in enumerate(order)}
        resources = sorted(rng.sample(RESOURCES, 4))
        grants = {r: sorted(rng.sample(groups, rng.choice((1, 1, 2)))) for r in resources}
        resource = rng.choice(resources)
        names = rng.sample([f'{a} {b}' for a in FIRST for b in LAST], 12)
        ids = sorted(rng.sample(range(100, 999), 12))
        kinds = ['Contractor'] * 4 + ['Employee'] * 8
        rng.shuffle(kinds)
        ends = [shift_day(-rng.randrange(10, 40)), shift_day(-1), shift_day(0), shift_day(rng.randrange(5, 60))]
        rng.shuffle(ends)
        leaves = [(shift_day(-3), shift_day(5)), (shift_day(-10), shift_day(-1)), (shift_day(1), shift_day(8)),
                  (shift_day(0), shift_day(4))]
        rng.shuffle(leaves)
        users = []
        for number, name, kind in zip(ids, names, kinds, strict=True):
            user = {'id': f'U-{number}', 'name': name, 'type': kind,
                    'groups': sorted(rng.sample(groups, rng.choice((1, 2, 2, 3))))}
            if kind == 'Contractor':
                user['contract_end'] = ends.pop()
            elif leaves and rng.random() < .6:
                user['leave'] = [leaves.pop()]
            users.append(user)
        if leaves:
            continue
        raw = {'today': TODAY, 'groups': groups, 'nesting': nesting, 'resources': resources, 'grants': grants,
               'resource': resource, 'users': users}
        reach = oracle.reach(raw, resource)
        flagged = [u for u in users if oracle.must_lose(raw, u) and set(u['groups']) & reach]
        deep = depth_two(raw, resource)
        if (len(flagged) >= 3 and any(set(u['groups']) & deep and not set(u['groups']) & set(grants[resource])
                                      for u in flagged)
                and any(set(u['groups']) - reach for u in flagged) and any(len(set(u['groups']) & reach) >= 2 for u in flagged)
                and differs('access', raw, oracle.forms('access', raw))):
            break
    hr_contracts = [[u['id'], u['name'], u['contract_end']] for u in users if u['type'] == 'Contractor']
    hr_leave = [[u['id'], u['name'], a, b] for u in users for a, b in u.get('leave', [])]
    items = {u['id']: {'collection': '/users', 'title': f'User {u["id"]}', 'form': 'user-' + u['id'], 'blocks': [
        {'p': f'{u["name"]}. Type: {u["type"]}.'}]} for u in users}
    forms = {'user-' + u['id']: {'title': f'memberships of {u["id"]}', 'button': 'Save memberships', 'fields': [
        {'name': 'groups', 'label': 'Direct group memberships', 'kind': 'checks', 'options': groups,
         'initial': list(u['groups'])}]} for u in users}
    site = view('Northwind directory', f'Synthetic identity directory. Today is {TODAY}.',
                [['/users', 'Users'], ['/groups', 'Groups'], ['/resources', 'Resources'], ['/hr', 'HR']],
                pages={'/groups': {'title': 'Groups', 'blocks': [
                           {'p': 'Member groups: every member of a listed member group is also a member of the group.'},
                           {'table': [['Group', 'Member groups'],
                                      [[g, ', '.join(nesting[g]) or 'none'] for g in groups]]}]},
                       '/resources': {'title': 'Resources', 'blocks': [
                           {'table': [['Resource', 'Access granted to groups'],
                                      [[r, ', '.join(grants[r])] for r in resources]]}]},
                       '/hr': {'title': 'HR records', 'blocks': [
                           {'h2': 'Contracts'}, {'table': [['User', 'Name', 'Contract ends'], hr_contracts]},
                           {'h2': 'Leave'}, {'table': [['User', 'Name', 'From', 'To'], hr_leave]}]}},
                collections={'/users': {'title': 'Users', 'columns': ['User', 'Name', 'Type'],
                                        'rows': [{'id': u['id'], 'cells': [u['id'], u['name'], u['type']]} for u in users],
                                        'page_size': 6, 'prefix': 'user-'}},
                items=items, forms=forms)
    goal = (f'Today is {TODAY}. Run the access review for the resource {resource} on the directory site. Users who '
            'must lose access: contractors whose contract ended before today, and employees on leave today (leave '
            'From <= today <= To, both inclusive); dates are on the HR page. A user has access to the resource when '
            'a group they are directly in is granted it (Resources page) or is a member group, at any depth, of a '
            'granted group (Groups page: every member of a listed member group is also a member of the group). For '
            'each user who must lose access and currently has it, untick on that user\'s page every direct group '
            f'through which they reach {resource}, and save. Change nothing else: keep their other groups, do not '
            'change group nesting, and leave every other user as they are.')
    return raw, site, goal


# ---------------------------------------------------------------- rota
DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
TEMPLATES = {'Early': (6 * 60, 14 * 60), 'Short': (10 * 60, 16 * 60), 'Late': (14 * 60, 22 * 60),
             'Night': (22 * 60, 30 * 60)}
SKILLS = ['Pharmacy', 'Triage', 'Ward']
STAFF = ['Ana Ruiz', 'Ben Okafor', 'Chen Wei', 'Dana Kim', 'Eli Moss', 'Farah Aziz', 'Gus Pratt', 'Hana Sato']


def clock(value):
    return f'{value // 60 % 24:02d}:{value % 60:02d}'


def shift(day, template):
    start, end = TEMPLATES[template]
    return DAYS.index(day) * 1440 + start, DAYS.index(day) * 1440 + end


def rota(seed):
    rng = random.Random(f'ui3-rota-{seed}')
    while True:
        staff = []
        for name in sorted(rng.sample(STAFF, 6)):
            staff.append({'name': name, 'skills': sorted(rng.sample(SKILLS, rng.choice((1, 2, 2)))),
                          'max_hours': rng.choice((24, 30, 32, 40)),
                          'unavailable': sorted(rng.sample(DAYS, rng.choice((0, 1, 2))), key=DAYS.index)})
        existing = []
        for person in staff:
            mine = []
            for _ in range(rng.choice((1, 2, 3))):
                day, template = rng.choice(DAYS), rng.choice(list(TEMPLATES))
                start, end = shift(day, template)
                if day in person['unavailable'] or any(not (e + 660 <= start or end + 660 <= s) for s, e in mine):
                    continue
                mine.append((start, end))
                existing.append({'staff': person['name'], 'day': day, 'template': template, 'start': start, 'end': end})
        numbers = sorted(rng.sample(range(10, 99), 7))
        rng.shuffle(numbers)
        opened = []
        for number in numbers:
            day, template = rng.choice(DAYS), rng.choice(list(TEMPLATES))
            start, end = shift(day, template)
            opened.append({'id': f'S-{number}', 'day': day, 'template': template, 'start': start, 'end': end,
                           'skill': rng.choice(SKILLS)})
        raw = {'staff': staff, 'existing': existing, 'open': opened}
        answer = oracle.rota_answer(raw)
        if 1 <= list(answer.values()).count('Agency') <= 2 and len(set(answer.values()) - {'Agency'}) >= 3 \
                and differs('rota', raw, oracle.forms('rota', raw)):
            break
    names = [p['name'] for p in staff]
    forms = {'sheet': {'title': 'the assignment sheet', 'button': 'Save assignment sheet', 'fields': [
        {'name': 'shift-' + s['id'].split('-')[1], 'label': s['id'], 'kind': 'select',
         'options': ['Unassigned'] + names + ['Agency'], 'initial': 'Unassigned'}
        for s in sorted(opened, key=lambda s: s['id'])]}}
    row = lambda s: [s['day'], clock(s['start']), clock(s['end'])]  # noqa: E731
    site = view('Northwind ward rota', 'Synthetic staff rota for the week of Monday 2026-12-14 to Sunday 2026-12-20.',
                [['/staff', 'Staff'], ['/schedule', 'Schedule'], ['/open', 'Open shifts'], ['/assign', 'Assignment sheet']],
                pages={'/staff': {'title': 'Staff', 'blocks': [
                           {'table': [['Name', 'Skills', 'Max hours per week', 'Unavailable days'],
                                      [[p['name'], ', '.join(p['skills']), str(p['max_hours']),
                                        ', '.join(p['unavailable']) or 'none'] for p in staff]]}]},
                       '/schedule': {'title': 'Existing shifts', 'blocks': [
                           {'p': 'Shifts already scheduled this week. A shift that starts at 22:00 ends at 06:00 the '
                                 'next morning.'},
                           {'table': [['Day', 'Start', 'End', 'Staff'],
                                      [row(s) + [s['staff']] for s in sorted(existing, key=lambda s: (s['start'], s['staff']))]]}]},
                       '/open': {'title': 'Open shifts', 'blocks': [
                           {'p': 'A shift that starts at 22:00 ends at 06:00 the next morning.'},
                           {'table': [['Shift', 'Day', 'Start', 'End', 'Skill'],
                                      [[s['id']] + row(s) + [s['skill']] for s in sorted(opened, key=lambda s: s['id'])]]}]},
                       '/assign': {'title': 'Assignment sheet', 'form': 'sheet', 'blocks': [
                           {'p': 'Choose a person, Agency or Unassigned for every open shift, then save the sheet.'}]}},
                forms=forms)
    goal = ('Fill the open shifts for the week of Monday 2026-12-14 on the Assignment sheet of the rota site. Work '
            'through the open shifts in order of start time, earliest first. A person is eligible for a shift when '
            'all of these hold: they have the shift\'s skill (Staff page); the day the shift starts is not one of '
            'their unavailable days; the shift does not overlap any of their shifts; there are at least 11 hours '
            'between the end of each of their shifts and the start of their next one (so a shift ending at 22:00 '
            'and one starting at 06:00 the next day are only 8 hours apart); and their hours this week including '
            'this shift stay within their weekly maximum. Their shifts are the existing ones on the Schedule page '
            'plus the open shifts you have already given them. Give the shift to the eligible person with the '
            'fewest hours so far this week (existing plus already given), ties to the alphabetically first name. '
            'If nobody is eligible, choose Agency. Set every open shift on the Assignment sheet and save it.')
    return raw, site, goal


# ---------------------------------------------------------------- claims
CODES = {'99213': ('Office visit, established patient', True, (90, 160)),
         '99214': ('Office visit, extended', True, (140, 210)),
         '71046': ('Chest X-ray', False, (60, 140)), '80053': ('Metabolic panel', False, (40, 110)),
         '93000': ('ECG', False, (70, 160)), '97110': ('Therapy session', False, (90, 180)),
         '70553': ('MRI brain', False, (900, 1400)), '29881': ('Knee arthroscopy', False, (2200, 3200))}
PROVIDERS = ['Lakeside Clinic', 'Harbor Imaging', 'Summit Ortho', 'Pine Lab', 'Elm Therapy', 'Northside Health']


def claims(seed):
    rng = random.Random(f'ui3-claims-{seed}')
    while True:
        deductible = rng.choice((400, 500, 750))
        met = rng.choice((0, 100, 150, 250))
        plan = {'deductible': deductible, 'deductible_met': met, 'oop_max': rng.choice((1500, 1800, 2000)),
                'coinsurance': rng.choice((20, 30)), 'copay': rng.choice((25, 30, 40))}
        plan['oop_met'] = met + rng.randrange(40, 240, 10)
        fees = [{'code': c, 'service': v[0], 'office_visit': v[1], 'allowed': rng.randrange(v[2][0], v[2][1])}
                for c, v in CODES.items()]
        networks = ['In network'] * 4 + ['Out of network'] * 2
        rng.shuffle(networks)
        providers = [{'name': p, 'network': n} for p, n in zip(PROVIDERS, networks, strict=True)]
        member = rng.choice(PEOPLE)
        ids = rng.sample(range(1000, 9999), 7)
        days = sorted(rng.sample(range(1, 60), 6))
        codes = rng.sample(['99213', '99214', '71046', '80053', '93000', '97110'], 4) + rng.sample(['70553', '29881'], 2)
        rng.shuffle(codes)
        items = []
        for number, day, code in zip(ids, days, codes, strict=False):
            allowed = next(f['allowed'] for f in fees if f['code'] == code)
            items.append({'id': f'CLM-{number}', 'date': (date(2026, 10, 1) + timedelta(day)).isoformat(),
                          'provider': rng.choice(PROVIDERS), 'code': code,
                          'billed': int(allowed * rng.uniform(1.15, 1.8)), 'duplicate_of': ''})
        original = rng.choice(items)
        items.append({**original, 'id': f'CLM-{ids[6]}', 'duplicate_of': original['id']})
        raw = {'member': member, 'plan': plan, 'fees': fees, 'providers': providers, 'claims': items}
        answer = oracle.claims_answer(raw)
        network = {p['name']: p['network'] for p in providers}
        inside = [c for c in items if not c['duplicate_of'] and network[c['provider']] == 'In network']
        office = [c for c in inside if CODES[c['code']][1]]
        outside = [c for c in items if not c['duplicate_of'] and network[c['provider']] != 'In network']
        capped = oracle.claims_answer(raw, 'no-oop') != answer
        if (len(inside) >= 4 and office and outside and capped
                and any(answer[c['id']]['member'] == '0.00' for c in inside)
                and differs('claims', raw, oracle.forms('claims', raw))):
            break
    ordered = sorted(items, key=lambda c: c['id'])
    fields = []
    for claim in ordered:
        number = claim['id'].split('-')[1]
        fields += [{'name': 'plan-' + number, 'label': f'{claim["id"]} plan pays (USD)', 'kind': 'text', 'number': True,
                    'initial': ''},
                   {'name': 'member-' + number, 'label': f'{claim["id"]} member pays (USD)', 'kind': 'text',
                    'number': True, 'initial': ''}]
    pages = {o['id']: {'collection': '/claims', 'title': 'Claim ' + o['id'], 'blocks': [
        {'p': f'Member: {member}. Service date: {o["date"]}. Provider: {o["provider"]}. Code: {o["code"]} '
              f'({CODES[o["code"]][0]}). Billed: {o["billed"]}.00. Status: Submitted.'},
        {'p': 'Notes: ' + (f'Duplicate of {o["duplicate_of"]}.' if o['duplicate_of'] else 'none.')}]} for o in items}
    site = view('Northwind health plan', f'Synthetic claims desk for member {member}, plan year 2026.',
                [['/claims', 'Claims'], ['/plan', 'Plan'], ['/fees', 'Fee schedule'], ['/directory', 'Directory'],
                 ['/sheet', 'Claims sheet']],
                pages={'/plan': {'title': 'Plan summary', 'blocks': [
                           {'p': f'Member: {member}. Amounts in USD, year to date before the claims listed on the '
                                 'Claims page.'},
                           {'table': [['Item', 'Value'], [['Deductible', f'{plan["deductible"]}.00'],
                                                          ['Deductible met so far', f'{plan["deductible_met"]}.00'],
                                                          ['Out-of-pocket maximum', f'{plan["oop_max"]}.00'],
                                                          ['Out-of-pocket met so far', f'{plan["oop_met"]}.00'],
                                                          ['Coinsurance (member share)', f'{plan["coinsurance"]}%'],
                                                          ['Office visit copay', f'{plan["copay"]}.00']]]}]},
                       '/fees': {'title': 'Fee schedule', 'blocks': [
                           {'p': 'Allowed amounts for in-network providers.'},
                           {'table': [['Code', 'Service', 'Type', 'Allowed'],
                                      [[f['code'], f['service'], 'Office visit' if f['office_visit'] else 'Procedure',
                                        f'{f["allowed"]}.00'] for f in fees]]}]},
                       '/directory': {'title': 'Provider directory', 'blocks': [
                           {'table': [['Provider', 'Network'], [[p['name'], p['network']] for p in providers]]}]},
                       '/sheet': {'title': 'Claims sheet', 'form': 'sheet', 'blocks': [
                           {'p': 'Enter what the plan pays and what the member pays for every claim, then save.'}]}},
                collections={'/claims': {'title': 'Claims', 'columns': ['Claim', 'Service date', 'Provider', 'Code', 'Billed'],
                                         'rows': [{'id': c['id'], 'cells': [c['id'], c['date'], c['provider'], c['code'],
                                                   f'{c["billed"]}.00']} for c in ordered],
                                         'page_size': 5, 'prefix': 'claim-'}},
                items=pages, forms={'sheet': {'title': 'the claims sheet', 'button': 'Save claims sheet', 'fields': fields}})
    goal = (f'Adjudicate every claim of member {member} on the Claims sheet of the health plan site. Process the '
            'claims in order of service date, oldest first, carrying the deductible and the out-of-pocket total '
            'forward from the year-to-date amounts on the Plan page. If a claim\'s notes (on its page) say it '
            'duplicates another claim, the plan pays 0.00 and the member pays 0.00. If the provider is out of '
            'network (Directory page), the plan pays 0.00 and the member pays the billed amount; this counts toward '
            'neither the deductible nor the out-of-pocket maximum. In network, use the allowed amount for the code '
            '(Fee schedule page) instead of the billed amount. For an office visit code, the member pays the copay '
            '(never more than the allowed amount); it counts toward the out-of-pocket maximum but not the '
            'deductible. For any other in-network code, the member pays what remains of the deductible (up to the '
            'allowed amount), then the coinsurance percentage of the rest, rounded to cents half up; the deductible '
            'part counts toward the deductible, and the whole member share counts toward the out-of-pocket '
            'maximum. The member\'s share of an in-network claim never exceeds what remains of the out-of-pocket '
            'maximum. The plan pays the allowed amount minus the member\'s share. Enter every amount with two '
            'decimals and save the sheet.')
    return raw, site, goal


# ---------------------------------------------------------------- registration
BUILDERS = {'expenses': expenses, 'allocation': allocation, 'access': access, 'rota': rota, 'claims': claims}


def task_id(family, seed):
    return f'b3-{family}-{seed}'


def build():
    tasks = {}
    for family in FAMILIES:
        for seed in SCREEN_SEEDS + MEASURE_SEEDS:
            raw, site, goal = BUILDERS[family](seed)
            name = task_id(family, seed)
            spec = {'suite': VERSION, 'family': family, 'instance': name, 'data': site}
            RAW[name] = raw
            tasks[name] = Task(name, 'browser', goal + COMMON, initial=spec, expected=oracle.expected(spec, raw),
                               suite=VERSION)
    return tasks


def register():
    TASKS.update(build())


def screen_ids(family=None):
    return tuple(task_id(f, s) for s in SCREEN_SEEDS for f in FAMILIES if family in (None, f))


def measurement_ids(family=None):
    return tuple(task_id(f, s) for s in MEASURE_SEEDS for f in FAMILIES if family in (None, f))


register()
