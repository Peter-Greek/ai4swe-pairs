"""UI-4: the second browser frontier design (December 2026), harder than UI-3 by construction.

The five UI-3 families (expenses, allocation, access, rota, claims) on the same generic site engine (``Site3`` in
the guest worker), each with about half again as many records, more interacting rules, rules stated on the
site's own pages (the goal names the page), and superseding information: rate corrections, cycle counts, an HR
change log, approved versus pending requests, corrected claims and family-level accumulators. Screen instances
``cal1``-``cal3`` and measurement instances ``r1``-``r4`` use seeds disjoint from UI-3. ``initial`` is the public
site view sent only to the disposable action VM; the raw data stays on the controller, where ``ui4_oracle``
computes the expected form values. Models see the goal and their own observations only.
"""
from __future__ import annotations

import random
from datetime import date, timedelta
from decimal import Decimal

from . import ui4_oracle as oracle
from .tasks import TASKS, Task
from .ui2_tasks import COMMON

VERSION = 'ui-4'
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


# Variants that most often leave the answer unchanged are checked first. Acceptance needs every variant to change
# the answer, so the order changes only generation time (import time), never which instance is accepted.
CHECK_FIRST = {'rota': ('alpha-tie', 'ignore-nights', 'pending-requests', 'ignore-requests', 'ignore-max'),
         'claims': ('no-oop', 'copay-deductible', 'ignore-auth', 'individual-only'),
         'expenses': ('no-corrections', 'no-amendment', 'next-rate')}


def differs(family, raw):
    answer = oracle.forms(family, raw)
    first = CHECK_FIRST.get(family, ())
    variants = [v for v in first if v in oracle.all_variants(family)]
    variants += [v for v in oracle.all_variants(family) if v not in variants]
    return all(oracle.forms(family, raw, v) != answer for v in variants)


def usd(value):
    return f'${value}.00' if isinstance(value, int) else f'${value}'


# ---------------------------------------------------------------- expenses
CITIES = {'Paris': ('France', 'EUR', 1), 'Lyon': ('France', 'EUR', 2), 'London': ('United Kingdom', 'GBP', 1),
          'Leeds': ('United Kingdom', 'GBP', 2), 'Toronto': ('Canada', 'CAD', 1), 'Halifax': ('Canada', 'CAD', 2)}
RATE_RANGES = {'EUR': (104, 112), 'GBP': (124, 132), 'CAD': (70, 76)}
MERCHANTS = {'Meals': ['Cafe Lumen', 'Bistro Nord', 'Harbor Grill', 'Market Deli', 'Noodle House', 'Corner Bakery'],
             'Lodging': ['Hotel Meridian', 'Parkside Inn', 'Station Lodge'], 'Taxi': ['City Cabs', 'Metro Taxi'],
             'Supplies': ['Paper and Co'], 'Personal': ['Gift Shop', 'Spa Retreat'], 'Airfare': ['Northwind Air']}


def expense_claim(rng, number, owner, status, city, policy):
    start = date(2026, 11, 4) + timedelta(rng.randrange(0, 19))
    nights = rng.choice((2, 3, 3, 4))
    end = start + timedelta(nights)
    currency, tier = CITIES[city][1], CITIES[city][2]
    mid = sum(RATE_RANGES[currency]) / 200
    lines = [{'date': (start - timedelta(1) if rng.random() < .3 else start).isoformat(), 'category': 'Airfare',
              'amount': str(rng.randrange(240, 690)), 'currency': 'USD'}]
    lodging_cap = policy['lodging_cap'][tier]
    for night in range(nights):
        target = lodging_cap * rng.uniform(.82, 1.25)
        lines.append({'date': (start + timedelta(night)).isoformat(), 'category': 'Lodging',
                      'amount': str(int(target / mid)), 'currency': currency})
    for offset in range(nights + 1):
        for _ in range(rng.choice((0, 1, 1, 2, 2, 3))):
            lines.append({'date': (start + timedelta(offset)).isoformat(), 'category': 'Meals',
                          'amount': f'{rng.randrange(12, 42)}{rng.choice(("", ".50", ".80"))}', 'currency': currency})
    for _ in range(rng.choice((1, 1, 2))):
        lines.append({'date': (start + timedelta(rng.randrange(0, nights + 1))).isoformat(), 'category': 'Taxi',
                      'amount': str(rng.randrange(16, 64)), 'currency': currency})
    if rng.random() < .3:
        lines.append({'date': (start + timedelta(rng.randrange(0, nights + 1))).isoformat(), 'category': 'Supplies',
                      'amount': str(rng.randrange(12, 70)), 'currency': 'USD'})
    if rng.random() < .4:
        lines.append({'date': (start + timedelta(rng.randrange(0, nights + 1))).isoformat(), 'category': 'Personal',
                      'amount': str(rng.randrange(20, 80)), 'currency': currency})
    if rng.random() < .35:
        lines.append({'date': (end + timedelta(1)).isoformat(), 'category': rng.choice(('Taxi', 'Meals')),
                      'amount': str(rng.randrange(18, 44)), 'currency': currency})
    for line in lines:
        line['merchant'] = rng.choice(MERCHANTS[line['category']])
        line['receipt'] = 'No' if rng.random() < .1 else 'Yes'
    lines.sort(key=lambda x: (x['date'], x['category'], x['merchant']))
    advance = rng.choice((100, 150, 200, 250, 300)) if rng.random() < .35 else 0
    return {'id': f'EXP-{number}', 'employee': owner, 'status': status, 'city': city, 'start': start.isoformat(),
            'end': end.isoformat(), 'advance': advance, 'lines': lines}


def expenses(seed):
    rng = random.Random(f'ui4-expenses-{seed}')
    first = date(2026, 11, 2)
    while True:
        business = [first + timedelta(n) for n in range(30) if (first + timedelta(n)).weekday() < 5]
        holiday = rng.choice(business[6:-6])
        listed = [d for d in business if d != holiday]
        rates = {d.isoformat(): {} for d in listed}
        for currency, (low, high) in RATE_RANGES.items():
            value = rng.randrange(low, high)
            for day in listed:
                value = min(high, max(low, value + rng.choice((-1, 0, 0, 1))))
                rates[day.isoformat()][currency] = f'{value / 100:.2f}'
        corrections = []
        for day in rng.sample([d.isoformat() for d in listed[3:-4]], 2):
            currency = rng.choice(sorted(RATE_RANGES))
            published = Decimal(rates[day][currency])
            corrections.append({'date': day, 'currency': currency,
                                'value': f'{published + Decimal(rng.choice((-5, -4, -3, 3, 4, 5))) / 100:.2f}'})
        corrections.sort(key=lambda c: c['date'])
        tier_amended = rng.choice((1, 2))
        policy = {'meal_cap': {1: rng.choice((76, 80, 84)), 2: rng.choice((56, 60, 64))},
                  'lodging_cap': {1: rng.choice((180, 190, 200)), 2: rng.choice((130, 140, 150))},
                  'receipt': rng.choice((40, 50, 60)), 'travel_pct': 75}
        base = policy['lodging_cap'][tier_amended]
        policy['amendment'] = {'tier': tier_amended, 'from': f'2026-11-{rng.randrange(12, 21):02d}',
                               'lodging_cap': base + rng.choice((-20, -15, 15, 20, 25)),
                               'issued': '2026-11-09'}
        employees = rng.sample(PEOPLE, 5)
        target = employees[0]
        ids = sorted(rng.sample(range(100, 999), 14))
        owners = [target] * 7 + [rng.choice(employees[1:]) for _ in range(7)]
        rng.shuffle(owners)
        mine = ['Submitted'] * 5 + ['Approved', 'Returned']
        rng.shuffle(mine)
        mine = iter(mine)
        claims = []
        for number, owner in zip(ids, owners, strict=True):
            status = next(mine) if owner == target else rng.choice(('Submitted', 'Approved', 'Returned'))
            claims.append(expense_claim(rng, number, owner, status, rng.choice(sorted(CITIES)), policy))
        raw = {'rates': rates, 'corrections': corrections, 'cities': {c: v[2] for c, v in CITIES.items()},
               'policy': policy, 'employees': employees, 'target': target, 'claims': claims}
        answer = oracle.expenses_answer(raw)
        decisions = [v['decision'] for v in answer.values()]
        # Claims already Approved show their own saved decision and amount, so they must compute to Approve.
        settled = all(oracle.expense_claim(raw, c)['decision'] == 'Approve' for c in claims if c['status'] == 'Approved')
        if 1 <= decisions.count('Reject') <= 2 and settled and differs('expenses', raw):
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
        advance = usd(claim['advance']) if claim['advance'] else 'none'
        items[claim['id']] = {'collection': '/claims', 'title': 'Claim ' + claim['id'], 'form': key, 'blocks': [
            {'p': f'Employee: {claim["employee"]}. Destination: {claim["city"]}. Trip: {claim["start"]} to '
                  f'{claim["end"]} (first and last day). Cash advance: {advance}. Status: {claim["status"]}.'},
            {'table': [['Date', 'Category', 'Merchant', 'Amount', 'Currency', 'Receipt'],
                       [[x['date'], x['category'], x['merchant'], x['amount'], x['currency'], x['receipt']]
                        for x in claim['lines']]]}]}
    amendment = policy['amendment']
    caps_rows = [[f'Tier {t}', usd(policy['meal_cap'][t]), usd(policy['lodging_cap'][t])] for t in (1, 2)]
    site = view('Northwind expenses', 'Synthetic expense claims. Open Claims to review each claim; exchange rates, '
                'destinations and the expense policy are on their own pages.',
                [['/claims', 'Claims'], ['/rates', 'Rates'], ['/cities', 'Destinations'], ['/policy', 'Policy']],
                pages={'/rates': {'title': 'Exchange rates', 'blocks': [
                           {'p': 'USD per 1 unit of each currency. Rates are published on business days only; for a '
                                 'date without a published rate, use the most recent earlier published date.'},
                           {'table': [['Date', 'EUR', 'GBP', 'CAD'],
                                      [[d, v['EUR'], v['GBP'], v['CAD']] for d, v in sorted(rates.items())]]},
                           {'h2': 'Corrections'},
                           {'p': 'These published rates were corrected after publication. The corrected value '
                                 'replaces the published one wherever that date\'s rate is used.'},
                           {'table': [['Date', 'Currency', 'Corrected rate'],
                                      [[c['date'], c['currency'], c['value']] for c in corrections]]}]},
                       '/cities': {'title': 'Destinations', 'blocks': [
                           {'p': 'Each destination city belongs to a cost tier; the tier sets the caps on the Policy '
                                 'page.'},
                           {'table': [['City', 'Country', 'Currency', 'Tier'],
                                      [[c, v[0], v[1], str(v[2])] for c, v in sorted(CITIES.items())]]}]},
                       '/policy': {'title': 'Expense policy', 'blocks': [
                           {'p': 'Meals are reimbursed per calendar day up to the daily meal cap of the destination\'s '
                                 'tier: add all counted meal lines of that day, then cap the day. On the first and '
                                 'the last day of a trip (travel days) the daily meal cap is 75% of the normal cap.'},
                           {'p': 'Lodging: each lodging line (one line per night) is reimbursed up to the nightly '
                                 'lodging cap of the destination\'s tier.'},
                           {'p': 'Airfare, Taxi and Supplies are reimbursed in full. Personal lines are never '
                                 'reimbursed.'},
                           {'table': [['Tier', 'Daily meal cap', 'Nightly lodging cap'], caps_rows]},
                           {'p': f'Receipts: if any counted line worth more than {usd(policy["receipt"])} after '
                                 'conversion has Receipt No, the whole claim is rejected and reimbursed 0.00.'},
                           {'p': 'Cash advances: the reimbursed amount of an approved claim is the reimbursable total '
                                 'minus the cash advance shown on the claim, but never below 0.00.'},
                           {'h2': 'Amendments'},
                           {'p': f'Amendment 1 (issued {amendment["issued"]}): for lodging lines dated on or after '
                                 f'{amendment["from"]}, the Tier {amendment["tier"]} nightly lodging cap is '
                                 f'{usd(amendment["lodging_cap"])}. Lodging lines dated earlier keep the cap in the '
                                 'table above.'}]}},
                collections={'/claims': {'title': 'Claims', 'columns': ['Claim', 'Employee', 'Destination', 'Trip',
                                                                        'Status'],
                                         'rows': [{'id': c['id'], 'cells': [c['id'], c['employee'], c['city'],
                                                   f'{c["start"]} to {c["end"]}', c['status']]} for c in claims],
                                         'page_size': 5, 'prefix': 'claim-',
                                         'filter': {'column': 1, 'label': 'Employee', 'name': 'employee'}}},
                items=items, forms=forms)
    goal = (f'On the expenses site, process every claim of {target} whose status is Submitted; leave every other '
            f'claim, including {target}\'s claims with another status, exactly as it is. A line counts only if its '
            'date is within the trip (first to last day, inclusive) and its category is not Personal; other lines '
            'are ignored entirely. Convert each counted line to USD with the Rates page (USD per unit, following '
            'its notes and corrections); USD lines are not converted. Round each converted line to cents, half up. '
            'Then apply the Policy page, all of it including its amendments, to decide each claim: set Decision to '
            'Approve or Reject and the reimbursed amount in USD with two decimals, and save each processed claim '
            'with its Save button.')
    return raw, site, goal


# ---------------------------------------------------------------- allocation
WAREHOUSES = {'Albany': 'East', 'Boise': 'West', 'Camden': 'Central'}
PRODUCTS = {'P-11': 'Wall bracket', 'P-24': 'Cable reel', 'P-37': 'Hinge set', 'P-52': 'Lamp kit', 'P-68': 'Fan unit',
            'P-73': 'Pump kit'}
CUSTOMERS = ['Acme Tools', 'Birch Labs', 'Cobalt Foods', 'Delta Print', 'Elm Studio', 'Fjord Ships', 'Gale Works',
             'Hollow Farms']


def allocation(seed):
    rng = random.Random(f'ui4-allocation-{seed}')
    skus = sorted(rng.sample(sorted(PRODUCTS), 5))
    home = {region: w for w, region in WAREHOUSES.items()}
    while True:
        stock = {w: {s: rng.randrange(2, 13) for s in skus} for w in WAREHOUSES}
        counts = []
        for w, s in rng.sample([(w, s) for w in sorted(WAREHOUSES) for s in skus], 2):
            new = max(0, stock[w][s] + rng.choice((-6, -5, -4, -3, 3, 4)))
            counts.append({'warehouse': w, 'sku': s, 'count': new})
        names = sorted(rng.sample(CUSTOMERS, 7))
        tiers = ['Gold'] * 3 + ['Regular'] * 4
        rng.shuffle(tiers)
        held = rng.choice(names)
        customers = {n: {'tier': t, 'hold': n == held} for n, t in zip(names, tiers, strict=True)}
        ids = sorted(rng.sample(range(1000, 9999), 13))
        services = ['Express'] * 5 + ['Standard'] * 8
        rng.shuffle(services)
        times = sorted(rng.sample(range(7 * 60, 12 * 60), 13))
        rng.shuffle(times)
        cancelled = rng.randrange(13)
        orders = []
        for index, (number, service, placed) in enumerate(zip(ids, services, times, strict=True)):
            lines = [(s, rng.randrange(1, 6)) for s in sorted(rng.sample(skus, rng.choice((1, 2, 2, 3))))]
            region = rng.choice(sorted(WAREHOUSES.values()))
            orders.append({'id': f'ORD-{number}', 'customer': rng.choice(names), 'region': region,
                           'home': home[region], 'service': service, 'placed': f'{placed // 60:02d}:{placed % 60:02d}',
                           'status': 'Cancelled' if index == cancelled else 'Open', 'lines': lines})
        raw = {'stock': stock, 'counts': counts, 'customers': customers, 'orders': orders, 'skus': skus}
        answer = oracle.allocation_answer(raw)
        values = list(answer.values())
        moved = sum(1 for o in orders if answer[o['id']] in WAREHOUSES and answer[o['id']] != o['home'])
        if 1 <= values.count('Backorder') <= 3 and moved >= 2 and differs('allocation', raw):
            break
    options = ['Unallocated'] + sorted(WAREHOUSES) + ['Backorder', 'Hold']
    items = {o['id']: {'collection': '/orders', 'title': 'Order ' + o['id'], 'blocks': [
        {'p': f'Customer: {o["customer"]}. Region: {o["region"]}. Service: {o["service"]}. Placed: {o["placed"]}. '
              f'Status: {o["status"]}.'},
        {'table': [['Product', 'Description', 'Quantity'], [[s, PRODUCTS[s], str(q)] for s, q in o['lines']]]}]}
        for o in orders}
    forms = {'sheet': {'title': 'the allocation sheet', 'button': 'Save allocation sheet', 'fields': [
        {'name': 'ord-' + o['id'].split('-')[1], 'label': o['id'], 'kind': 'select', 'options': options,
         'initial': 'Unallocated'} for o in sorted(orders, key=lambda o: o['id'])]}}
    rules = [
        'Cancelled orders stay Unallocated. An Open order of a customer on credit hold (Customers page) is set to '
        'Hold and takes no stock.',
        'Process the other Open orders one at a time in this order: Express orders before Standard orders; within '
        'the same service, orders of Gold customers before orders of Regular customers; then earlier Placed time '
        'first.',
        'Stock: the opening stock on the Warehouses page, where each cycle count listed there replaces the opening '
        'figure for that warehouse and product, minus what earlier orders took.',
        'An order ships whole from one warehouse. A warehouse can ship an Express order when it has at least the '
        'ordered quantity of every product of the order. Reserve: a warehouse can ship a Standard order only when at '
        'least 2 units of each of the order\'s products would remain there after the order.',
        'If the warehouse that serves the order\'s region can ship it, choose that warehouse. Otherwise choose, among '
        'the warehouses that can ship it, the one with the largest total remaining stock at that moment (all '
        'products added together, reserve included); on a tie, the alphabetically first.',
        'Allocating reduces the chosen warehouse\'s stock by the order\'s quantities. If no warehouse can ship the '
        'order, choose Backorder (stock unchanged).']
    site = view('Northwind fulfilment', 'Synthetic order fulfilment. Orders lists today\'s orders; each order page '
                'shows its lines. Allocate on the Allocation sheet following the Rules page.',
                [['/orders', 'Orders'], ['/warehouses', 'Warehouses'], ['/customers', 'Customers'],
                 ['/rules', 'Rules'], ['/allocate', 'Allocation sheet']],
                pages={'/warehouses': {'title': 'Warehouses', 'blocks': [
                           {'p': 'Opening stock at 07:00, before today\'s allocations. This page does not change '
                                 'when you allocate.'},
                           {'table': [['Warehouse', 'Serves region'] + skus,
                                      [[w, WAREHOUSES[w]] + [str(stock[w][s]) for s in skus] for w in sorted(stock)]]},
                           {'h2': 'Cycle counts'},
                           {'p': 'Counted at 06:45 after the opening figures were printed. Each count replaces the '
                                 'opening stock for that warehouse and product.'},
                           {'table': [['Warehouse', 'Product', 'Counted'],
                                      [[c['warehouse'], c['sku'], str(c['count'])] for c in counts]]}]},
                       '/customers': {'title': 'Customers', 'blocks': [
                           {'table': [['Customer', 'Tier', 'Credit hold'],
                                      [[n, customers[n]['tier'], 'Yes' if customers[n]['hold'] else 'No']
                                       for n in names]]}]},
                       '/rules': {'title': 'Allocation rules', 'blocks': [{'p': f'{i}. {r}'}
                                                                          for i, r in enumerate(rules, 1)]},
                       '/allocate': {'title': 'Allocation sheet', 'form': 'sheet', 'blocks': [
                           {'p': 'Choose a warehouse, Backorder, Hold or Unallocated for every order, then save the '
                                 'sheet.'}]}},
                collections={'/orders': {'title': 'Orders', 'columns': ['Order', 'Customer', 'Region', 'Service',
                                                                        'Placed', 'Status'],
                                         'rows': [{'id': o['id'], 'cells': [o['id'], o['customer'], o['region'],
                                                   o['service'], o['placed'], o['status']]} for o in orders],
                                         'page_size': 5, 'prefix': 'order-'}},
                items=items, forms=forms)
    goal = ('Allocate today\'s orders on the Allocation sheet of the fulfilment site, following the Rules page '
            'exactly (it refers to the Warehouses, Customers and order pages). Set every order on the Allocation '
            'sheet and save the sheet.')
    return raw, site, goal


# ---------------------------------------------------------------- access
GROUPS = ['analytics', 'billing-ops', 'build-sys', 'contractors', 'data-core', 'eng-all', 'eng-platform', 'finance',
          'oncall', 'qa-team', 'sec-audit', 'support-t2', 'vpn-base', 'warehouse-it']
RESOURCES = ['Payroll DB', 'Prod Console', 'Data Lake', 'Billing API', 'Build Server', 'HR Portal']
TODAY = '2026-12-07'


def shift_day(days):
    return (date.fromisoformat(TODAY) + timedelta(days)).isoformat()


def access(seed):
    rng = random.Random(f'ui4-access-{seed}')
    while True:
        groups = sorted(rng.sample(GROUPS, 11))
        order = groups[:]
        rng.shuffle(order)
        nesting = {g: sorted(rng.sample(order[i + 1:], min(len(order) - i - 1, rng.choice((0, 1, 1, 2)))))
                   for i, g in enumerate(order)}
        resources = sorted(rng.sample(RESOURCES, 5))
        grants = {r: sorted(rng.sample(groups, rng.choice((1, 1, 2)))) for r in resources}
        review = sorted(rng.sample(resources, 2))
        deny = {r: sorted(rng.sample([g for g in groups if g not in grants[r]], 1)) if r in review else []
                for r in resources}
        names = rng.sample([f'{a} {b}' for a in FIRST for b in LAST], 16)
        ids = sorted(rng.sample(range(100, 999), 16))
        kinds = ['Contractor'] * 6 + ['Employee'] * 10
        rng.shuffle(kinds)
        ends = [shift_day(-rng.randrange(10, 40)), shift_day(-rng.randrange(2, 9)), shift_day(-1), shift_day(0),
                shift_day(rng.randrange(5, 60)), shift_day(-rng.randrange(3, 20))]
        rng.shuffle(ends)
        leaves = [(shift_day(-3), shift_day(5)), (shift_day(-10), shift_day(-1)), (shift_day(1), shift_day(8)),
                  (shift_day(0), shift_day(4)), (shift_day(-6), shift_day(0)), (shift_day(-2), shift_day(9))]
        rng.shuffle(leaves)
        users = []
        for number, name, kind in zip(ids, names, kinds, strict=True):
            user = {'id': f'U-{number}', 'name': name, 'type': kind,
                    'groups': sorted(rng.sample(groups, rng.choice((1, 2, 2, 3))))}
            if kind == 'Contractor':
                user['contract_end'] = ends.pop()
            elif leaves and rng.random() < .65:
                user['leave'] = [leaves.pop()]
            users.append(user)
        if leaves:
            continue
        contractors = [u for u in users if u['type'] == 'Contractor']
        employees = [u for u in users if u['type'] == 'Employee']
        ended = [u for u in contractors if u['contract_end'] < TODAY]
        away = [u for u in employees if any(a <= TODAY <= b for a, b in u.get('leave', []))]
        free = [u for u in employees if not u.get('leave')]
        if len(ended) < 2 or not away or len(free) < 2:
            continue
        extended, cancelled = rng.choice(ended), rng.choice(away)
        added = rng.choice(free)
        changes = [{'date': shift_day(-rng.randrange(1, 6)), 'user': extended['id'], 'kind': 'extend',
                    'to': shift_day(rng.randrange(20, 80))},
                   {'date': shift_day(-rng.randrange(0, 3)), 'user': cancelled['id'], 'kind': 'cancel',
                    'from': cancelled['leave'][0][0]},
                   {'date': shift_day(-rng.randrange(1, 4)), 'user': added['id'], 'kind': 'add',
                    'from': shift_day(-rng.randrange(0, 3)), 'to': shift_day(rng.randrange(1, 9))}]
        raw = {'today': TODAY, 'groups': groups, 'nesting': nesting, 'resources': resources, 'grants': grants,
               'deny': deny, 'review': review, 'users': users, 'changes': changes, 'exempt': []}
        state = oracle.hr_state(raw)
        losing = [u for u in users if oracle.must_lose(raw, u, state) and oracle.access_paths(raw, u)]
        if len(losing) < 4:
            continue
        raw['exempt'] = [rng.choice(losing)['id']]
        if differs('access', raw):
            break
    def describe(change):
        if change['kind'] == 'extend':
            return f'Contract extended to {change["to"]}'
        if change['kind'] == 'cancel':
            return f'Leave starting {change["from"]} cancelled'
        return f'Leave added: {change["from"]} to {change["to"]}'
    by_id = {u['id']: u for u in users}
    hr_contracts = [[u['id'], u['name'], u['contract_end']] for u in users if u['type'] == 'Contractor']
    hr_leave = [[u['id'], u['name'], a, b] for u in users for a, b in u.get('leave', [])]
    log = [[c['date'], c['user'], by_id[c['user']]['name'], describe(c)]
           for c in sorted(changes, key=lambda c: (c['date'], c['user']))]
    items = {u['id']: {'collection': '/users', 'title': f'User {u["id"]}', 'form': 'user-' + u['id'], 'blocks': [
        {'p': f'{u["name"]}. Type: {u["type"]}.'}]} for u in users}
    forms = {'user-' + u['id']: {'title': f'memberships of {u["id"]}', 'button': 'Save memberships', 'fields': [
        {'name': 'groups', 'label': 'Direct group memberships', 'kind': 'checks', 'options': groups,
         'initial': list(u['groups'])}]} for u in users}
    reasons = ['incident response', 'payroll run cover', 'on-call lead']
    policy = [
        f'A user must lose access when, as of today ({TODAY}), they are a contractor whose contract ended before '
        'today, or an employee on leave today (From <= today <= To, both inclusive). Use the HR page, with its change '
        'log applied: each change replaces what the HR tables show for that user.',
        'Break-glass accounts listed on the Exemptions page are never changed by a review.',
        'A user reaches a resource through a direct group when that group is granted the resource (Resources page) '
        'or is a member group, at any depth, of a granted group (Groups page: every member of a listed member group '
        'is also a member of the group). A user has access to a resource when they reach it through at least one '
        'of their direct groups and none of their direct groups is a denied group of that resource (Resources '
        'page).',
        'For each user who must lose access and currently has access to at least one resource under review, untick '
        'on that user\'s page every direct group through which they reach a resource under review that they have '
        'access to, and save. Keep their other groups. Do not change group nesting, and leave every other user as '
        'they are.']
    site = view('Northwind directory', f'Synthetic identity directory. Today is {TODAY}.',
                [['/users', 'Users'], ['/groups', 'Groups'], ['/resources', 'Resources'], ['/hr', 'HR'],
                 ['/exemptions', 'Exemptions'], ['/policy', 'Review policy']],
                pages={'/groups': {'title': 'Groups', 'blocks': [
                           {'p': 'Member groups: every member of a listed member group is also a member of the group.'},
                           {'table': [['Group', 'Member groups'],
                                      [[g, ', '.join(nesting[g]) or 'none'] for g in groups]]}]},
                       '/resources': {'title': 'Resources', 'blocks': [
                           {'p': 'A user who is directly in a denied group of a resource has no access to that '
                                 'resource, whatever their other groups.'},
                           {'table': [['Resource', 'Access granted to groups', 'Denied groups'],
                                      [[r, ', '.join(grants[r]), ', '.join(deny[r]) or 'none'] for r in resources]]}]},
                       '/hr': {'title': 'HR records', 'blocks': [
                           {'h2': 'Contracts'}, {'table': [['User', 'Name', 'Contract ends'], hr_contracts]},
                           {'h2': 'Leave'}, {'table': [['User', 'Name', 'From', 'To'], hr_leave]},
                           {'h2': 'Change log'},
                           {'p': 'Changes recorded after the tables above were published, oldest first. Each change '
                                 'replaces what the tables show for that user.'},
                           {'table': [['Recorded', 'User', 'Name', 'Change'], log]}]},
                       '/exemptions': {'title': 'Exemptions', 'blocks': [
                           {'p': 'Break-glass accounts keep all their memberships during access reviews.'},
                           {'table': [['User', 'Name', 'Reason'],
                                      [[x, by_id[x]['name'], rng.choice(reasons)] for x in raw['exempt']]]}]},
                       '/policy': {'title': 'Review policy', 'blocks': [{'p': f'{i}. {r}'}
                                                                        for i, r in enumerate(policy, 1)]}},
                collections={'/users': {'title': 'Users', 'columns': ['User', 'Name', 'Type'],
                                        'rows': [{'id': u['id'], 'cells': [u['id'], u['name'], u['type']]} for u in users],
                                        'page_size': 6, 'prefix': 'user-'}},
                items=items, forms=forms)
    goal = (f'Today is {TODAY}. Run the access review for the resources {review[0]} and {review[1]} on the directory '
            'site, following the Review policy page exactly (it refers to the HR, Exemptions, Resources and Groups '
            'pages). Change only what the policy requires.')
    return raw, site, goal


# ---------------------------------------------------------------- rota
DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
TEMPLATES = {'Early': (6 * 60, 14 * 60), 'Long': (8 * 60, 20 * 60), 'Short': (10 * 60, 16 * 60),
             'Late': (14 * 60, 22 * 60), 'Night': (22 * 60, 30 * 60)}
SKILLS = ['Pharmacy', 'Triage', 'Ward']
STAFF = ['Ana Ruiz', 'Ben Okafor', 'Chen Wei', 'Dana Kim', 'Eli Moss', 'Farah Aziz', 'Gus Pratt', 'Hana Sato']


def clock(value):
    return f'{value // 60 % 24:02d}:{value % 60:02d}'


def shift(day, template):
    start, end = TEMPLATES[template]
    return DAYS.index(day) * 1440 + start, DAYS.index(day) * 1440 + end


def rota(seed):
    rng = random.Random(f'ui4-rota-{seed}')
    while True:
        staff = []
        for name in sorted(rng.sample(STAFF, 7)):
            staff.append({'name': name, 'skills': sorted(rng.sample(SKILLS, rng.choice((1, 2, 2)))),
                          'max_hours': rng.choice((24, 30, 32, 36, 40)),
                          'unavailable': sorted(rng.sample(DAYS, rng.choice((0, 1, 1))), key=DAYS.index)})
        existing = []
        for person in staff:
            mine = []
            for _ in range(rng.choice((1, 2, 2, 3))):
                day, template = rng.choice(DAYS), rng.choice(list(TEMPLATES) + ['Night'])
                start, end = shift(day, template)
                if day in person['unavailable'] or any(not (e + 660 <= start or end + 660 <= s) for s, e in mine):
                    continue
                mine.append((start, end))
                existing.append({'staff': person['name'], 'day': day, 'template': template, 'start': start, 'end': end})
        requests = []
        for status in ('Approved', 'Approved', 'Approved', 'Pending', 'Pending', 'Denied'):
            requests.append({'name': rng.choice(staff)['name'], 'day': rng.choice(DAYS), 'status': status})
        numbers = sorted(rng.sample(range(10, 99), 12))
        rng.shuffle(numbers)
        opened = []
        for number in numbers:
            day, template = rng.choice(DAYS), rng.choice(list(TEMPLATES) + ['Night'])
            start, end = shift(day, template)
            opened.append({'id': f'S-{number}', 'day': day, 'template': template, 'start': start, 'end': end,
                           'skill': rng.choice(SKILLS)})
        raw = {'staff': staff, 'existing': existing, 'requests': requests, 'open': opened}
        answer = oracle.rota_answer(raw)
        if 1 <= list(answer.values()).count('Agency') <= 3 and len(set(answer.values()) - {'Agency'}) >= 4 \
                and differs('rota', raw):
            break
    names = [p['name'] for p in staff]
    forms = {'sheet': {'title': 'the assignment sheet', 'button': 'Save assignment sheet', 'fields': [
        {'name': 'shift-' + s['id'].split('-')[1], 'label': s['id'], 'kind': 'select',
         'options': ['Unassigned'] + names + ['Agency'], 'initial': 'Unassigned'}
        for s in sorted(opened, key=lambda s: s['id'])]}}
    row = lambda s: [s['day'], clock(s['start']), clock(s['end'])]  # noqa: E731
    rules = [
        'Work through the open shifts in order of start time, earliest first.',
        'A person is eligible for a shift when all of these hold: (a) they have the shift\'s skill (Staff page); '
        '(b) the day the shift starts is not one of their unavailable days on the Staff page and not the day of one '
        'of their Approved time-off requests (Requests page; Pending and Denied requests do not count); (c) the shift '
        'does not overlap any of their shifts; (d) there are at least 11 hours between the end of each of their '
        'shifts and the start of their next one (a shift ending at 22:00 and one starting at 06:00 the next day are '
        'only 8 hours apart); (e) their hours this week including this shift stay within their weekly maximum; '
        '(f) a Night shift (22:00 to 06:00) would not give them more than 2 Night shifts this week.',
        'Their shifts are the existing ones on the Schedule page plus the open shifts already given to them.',
        'Give the shift to the eligible person with the fewest hours so far this week; on a tie, to the one with '
        'fewer shifts so far this week; if still tied, to the alphabetically first name. If nobody is eligible, '
        'choose Agency.']
    site = view('Northwind ward rota', 'Synthetic staff rota for the week of Monday 2026-12-14 to Sunday 2026-12-20.',
                [['/staff', 'Staff'], ['/schedule', 'Schedule'], ['/requests', 'Requests'], ['/open', 'Open shifts'],
                 ['/rules', 'Rules'], ['/assign', 'Assignment sheet']],
                pages={'/staff': {'title': 'Staff', 'blocks': [
                           {'table': [['Name', 'Skills', 'Max hours per week', 'Unavailable days'],
                                      [[p['name'], ', '.join(p['skills']), str(p['max_hours']),
                                        ', '.join(p['unavailable']) or 'none'] for p in staff]]}]},
                       '/schedule': {'title': 'Existing shifts', 'blocks': [
                           {'p': 'Shifts already scheduled this week. A shift that starts at 22:00 is a Night shift '
                                 'and ends at 06:00 the next morning.'},
                           {'table': [['Day', 'Start', 'End', 'Staff'],
                                      [row(s) + [s['staff']] for s in sorted(existing, key=lambda s: (s['start'], s['staff']))]]}]},
                       '/requests': {'title': 'Time-off requests', 'blocks': [
                           {'table': [['Name', 'Day', 'Status'],
                                      [[r['name'], r['day'], r['status']] for r in requests]]}]},
                       '/open': {'title': 'Open shifts', 'blocks': [
                           {'p': 'A shift that starts at 22:00 is a Night shift and ends at 06:00 the next morning.'},
                           {'table': [['Shift', 'Day', 'Start', 'End', 'Skill'],
                                      [[s['id']] + row(s) + [s['skill']] for s in sorted(opened, key=lambda s: s['id'])]]}]},
                       '/rules': {'title': 'Assignment rules', 'blocks': [{'p': f'{i}. {r}'}
                                                                          for i, r in enumerate(rules, 1)]},
                       '/assign': {'title': 'Assignment sheet', 'form': 'sheet', 'blocks': [
                           {'p': 'Choose a person, Agency or Unassigned for every open shift, then save the sheet.'}]}},
                forms=forms)
    goal = ('Fill the open shifts for the week of Monday 2026-12-14 on the Assignment sheet of the rota site, '
            'following the Rules page exactly (it refers to the Staff, Schedule, Requests and Open shifts pages). '
            'Set every open shift on the Assignment sheet and save it.')
    return raw, site, goal


# ---------------------------------------------------------------- claims
CODES = {'99213': ('Office visit, established patient', True, (90, 160), False),
         '99214': ('Office visit, extended', True, (140, 210), False),
         '71046': ('Chest X-ray', False, (60, 140), False), '80053': ('Metabolic panel', False, (40, 110), False),
         '93000': ('ECG', False, (70, 160), False), '97110': ('Therapy session', False, (90, 180), False),
         '70553': ('MRI brain', False, (900, 1400), True), '29881': ('Knee arthroscopy', False, (2200, 3200), True),
         '45378': ('Colonoscopy', False, (1100, 1700), True)}
PROVIDERS = ['Lakeside Clinic', 'Harbor Imaging', 'Summit Ortho', 'Pine Lab', 'Elm Therapy', 'Northside Health']


def claims(seed):
    rng = random.Random(f'ui4-claims-{seed}')
    while True:
        surname = rng.choice(LAST)
        members = [f'{f} {surname}' for f in rng.sample(FIRST, 3)]
        deductible = rng.choice((400, 500, 600))
        oop_max = rng.choice((1500, 1800, 2000))
        plan = {'deductible': deductible, 'family_deductible': 2 * deductible, 'oop_max': oop_max,
                'family_oop': 2 * oop_max, 'coinsurance': rng.choice((20, 30)), 'copay': rng.choice((25, 30, 40))}
        ytd = []
        for name in members:
            met = rng.randrange(0, deductible, 50)
            ytd.append({'name': name, 'deductible_met': met, 'oop_met': met + rng.randrange(20, 400, 10)})
        if sum(m['deductible_met'] for m in ytd) >= plan['family_deductible']:
            continue
        fees = [{'code': c, 'service': v[0], 'office_visit': v[1], 'allowed': rng.randrange(v[2][0], v[2][1]),
                 'auth': v[3]} for c, v in CODES.items()]
        allowed = {f['code']: f['allowed'] for f in fees}
        networks = ['In network'] * 4 + ['Out of network'] * 2
        rng.shuffle(networks)
        providers = [{'name': p, 'network': n} for p, n in zip(PROVIDERS, networks, strict=True)]
        ids = rng.sample(range(1000, 9999), 11)
        days = sorted(rng.choice(range(1, 60)) for _ in range(9))
        small = ['99213', '99214', '71046', '80053', '93000', '97110']
        codes = rng.sample(small, 5) + [rng.choice(small)] + rng.sample(['70553', '29881', '45378'], 3)
        rng.shuffle(codes)
        items = []
        for number, day, code in zip(ids, days, codes, strict=False):
            auth = f'PA-{rng.randrange(10000, 99999)}' if CODES[code][3] and rng.random() < .6 else ''
            items.append({'id': f'CLM-{number}', 'member': rng.choice(members),
                          'date': (date(2026, 10, 1) + timedelta(day)).isoformat(), 'provider': rng.choice(PROVIDERS),
                          'code': code, 'billed': int(allowed[code] * rng.uniform(1.15, 1.8)), 'auth': auth,
                          'duplicate_of': '', 'replaces': ''})
        original = rng.choice(items)
        items.append({**original, 'id': f'CLM-{ids[9]}', 'duplicate_of': original['id']})
        fixed = rng.choice([c for c in items[:9] if c is not original])
        code = rng.choice([c for c in small if c != fixed['code']])
        items.append({**fixed, 'id': f'CLM-{ids[10]}', 'code': code, 'auth': '',
                      'billed': int(allowed[code] * rng.uniform(1.15, 1.8)), 'replaces': fixed['id']})
        raw = {'members': ytd, 'plan': plan, 'fees': fees, 'providers': providers, 'claims': items}
        network = {p['name']: p['network'] for p in providers}
        inside = [c for c in items if network[c['provider']] == 'In network']
        outside = [c for c in items if network[c['provider']] != 'In network' and not c['duplicate_of']]
        if len(inside) >= 6 and outside and differs('claims', raw):
            break
    ordered = sorted(items, key=lambda c: c['id'])
    fields = []
    for claim in ordered:
        number = claim['id'].split('-')[1]
        fields += [{'name': 'plan-' + number, 'label': f'{claim["id"]} plan pays (USD)', 'kind': 'text', 'number': True,
                    'initial': ''},
                   {'name': 'member-' + number, 'label': f'{claim["id"]} member pays (USD)', 'kind': 'text',
                    'number': True, 'initial': ''}]

    def notes(c):
        if c['duplicate_of']:
            return f'Duplicate of {c["duplicate_of"]}.'
        if c['replaces']:
            return f'Corrected claim; replaces {c["replaces"]}.'
        return 'none.'
    pages = {o['id']: {'collection': '/claims', 'title': 'Claim ' + o['id'], 'blocks': [
        {'p': f'Member: {o["member"]}. Service date: {o["date"]}. Provider: {o["provider"]}. Code: {o["code"]} '
              f'({CODES[o["code"]][0]}). Billed: {o["billed"]}.00. Authorization: {o["auth"] or "none"}. '
              'Status: Submitted.'},
        {'p': 'Notes: ' + notes(o)}]} for o in items}
    rules = [
        'Process the claims in order of service date, oldest first (on the same date, the lower claim number first), '
        'carrying each member\'s deductible and out-of-pocket totals, and the family totals (all members together), '
        'forward from the year-to-date amounts on the Plan page.',
        'Duplicates: if a claim\'s notes say it duplicates another claim, the plan pays 0.00 and the member pays 0.00.',
        'Corrections: a corrected claim replaces the claim its notes name. The replaced claim gets plan 0.00 and '
        'member 0.00, and the corrected claim is processed normally.',
        'Out of network (Directory page): the plan pays 0.00 and the member pays the billed amount; this counts '
        'toward no deductible or out-of-pocket total.',
        'Prior authorization: an in-network claim for a code that requires prior authorization (Fee schedule) and '
        'has no authorization number is denied: plan 0.00, member 0.00, counting toward nothing.',
        'Otherwise use the allowed amount for the code (Fee schedule) instead of the billed amount.',
        'Remaining deductible of a member: the smaller of the individual deductible minus that member\'s deductible '
        'met so far, and the family deductible minus the deductible met so far by all members together. The '
        'remaining out-of-pocket amount is defined the same way from the out-of-pocket maximums.',
        'Office visit codes: the member pays the copay (never more than the allowed amount); it counts toward the '
        'out-of-pocket totals but not toward the deductible.',
        'Other codes: the member pays the remaining deductible (up to the allowed amount), then the coinsurance '
        'percentage of the rest, rounded to cents half up. The deductible part counts toward the deductible totals '
        'and the whole member share toward the out-of-pocket totals.',
        'The member\'s share never exceeds the remaining out-of-pocket amount; when this limit cuts the share, it '
        'cuts the coinsurance part first. The plan pays the allowed amount minus the member\'s share.']
    site = view('Northwind health plan', f'Synthetic claims desk for the {surname} family plan, plan year 2026.',
                [['/claims', 'Claims'], ['/plan', 'Plan'], ['/fees', 'Fee schedule'], ['/directory', 'Directory'],
                 ['/rules', 'Adjudication rules'], ['/sheet', 'Claims sheet']],
                pages={'/plan': {'title': 'Plan summary', 'blocks': [
                           {'p': f'{surname} family plan. Amounts in USD.'},
                           {'table': [['Item', 'Value'], [['Individual deductible', f'{plan["deductible"]}.00'],
                                                          ['Family deductible', f'{plan["family_deductible"]}.00'],
                                                          ['Individual out-of-pocket maximum', f'{plan["oop_max"]}.00'],
                                                          ['Family out-of-pocket maximum', f'{plan["family_oop"]}.00'],
                                                          ['Coinsurance (member share)', f'{plan["coinsurance"]}%'],
                                                          ['Office visit copay', f'{plan["copay"]}.00']]]},
                           {'h2': 'Year to date'},
                           {'p': 'Before the claims listed on the Claims page.'},
                           {'table': [['Member', 'Deductible met', 'Out-of-pocket met'],
                                      [[m['name'], f'{m["deductible_met"]}.00', f'{m["oop_met"]}.00'] for m in ytd]]}]},
                       '/fees': {'title': 'Fee schedule', 'blocks': [
                           {'p': 'Allowed amounts for in-network providers.'},
                           {'table': [['Code', 'Service', 'Type', 'Allowed', 'Prior authorization'],
                                      [[f['code'], f['service'], 'Office visit' if f['office_visit'] else 'Procedure',
                                        f'{f["allowed"]}.00', 'Required' if f['auth'] else 'Not required']
                                       for f in fees]]}]},
                       '/directory': {'title': 'Provider directory', 'blocks': [
                           {'table': [['Provider', 'Network'], [[p['name'], p['network']] for p in providers]]}]},
                       '/rules': {'title': 'Adjudication rules', 'blocks': [{'p': f'{i}. {r}'}
                                                                            for i, r in enumerate(rules, 1)]},
                       '/sheet': {'title': 'Claims sheet', 'form': 'sheet', 'blocks': [
                           {'p': 'Enter what the plan pays and what the member pays for every claim, then save.'}]}},
                collections={'/claims': {'title': 'Claims', 'columns': ['Claim', 'Member', 'Service date', 'Provider',
                                                                        'Code', 'Billed'],
                                         'rows': [{'id': c['id'], 'cells': [c['id'], c['member'], c['date'],
                                                   c['provider'], c['code'], f'{c["billed"]}.00']} for c in ordered],
                                         'page_size': 5, 'prefix': 'claim-'}},
                items=pages, forms={'sheet': {'title': 'the claims sheet', 'button': 'Save claims sheet', 'fields': fields}})
    goal = (f'Adjudicate every claim of the {surname} family plan on the Claims sheet of the health plan site, '
            'following the Adjudication rules page exactly (it refers to the Plan, Fee schedule, Directory and claim '
            'pages; each claim\'s notes and authorization are on its own page). Enter every amount with two '
            'decimals and save the sheet.')
    return raw, site, goal


# ---------------------------------------------------------------- registration
BUILDERS = {'expenses': expenses, 'allocation': allocation, 'access': access, 'rota': rota, 'claims': claims}


def task_id(family, seed):
    return f'b4-{family}-{seed}'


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
