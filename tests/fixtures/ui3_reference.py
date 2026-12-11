"""Reference and deliberately wrong UI-3 solvers (browser frontier tier). Synthetic infrastructure evidence only.

Each solver reads only the public goal and its observations (page text and element ids) and derives the answer
with logic written separately from ``ai4swe.ui3_oracle``, which this module never imports. The wrong policy of
each family breaks exactly one rule, so its trials must fail grading.
"""
from __future__ import annotations

import importlib.util
import re
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

_spec = importlib.util.spec_from_file_location('ui2_reference_for_ui3', Path(__file__).with_name('ui2_reference.py'))
ui2 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ui2)
table_rows, has, click, fill = ui2.table_rows, ui2.has, ui2.click, ui2.fill

WRONG = {'expenses': 'per-line-meals', 'allocation': 'opening-stock', 'access': 'direct-only', 'rota': 'no-rest',
         'claims': 'billed'}
DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']


def cents(value):
    return value.quantize(Decimal('0.01'), ROUND_HALF_UP)


def slug(value):
    return re.sub(r'[^a-z0-9]+', '-', str(value).lower()).strip('-')


def header_rows(text, prefix):
    """Rows of the table whose header line starts with ``prefix`` (for headers with instance-specific columns)."""
    header = next(line for line in text.split('\n') if line.startswith(prefix))
    return header.split(' | '), table_rows(text, header)


def walk_items(obs, first_prefix):
    """From a list page, open the first item and follow next-item links; yields each item page."""
    first = next(e['id'] for e in obs['elements'] if e['id'].startswith(first_prefix))
    obs = yield click(first)
    pages = [obs]
    while has(obs, 'next-item'):
        obs = yield click('next-item')
        pages.append(obs)
    return pages


# ------------------------------------------------------------------ expenses
def solve_expenses(goal, policy):
    target = re.search(r'process every claim of (.+?) whose status is Submitted', goal).group(1)
    obs = yield click('nav-rates')
    rates = {r[0]: dict(zip(('EUR', 'GBP', 'CAD'), map(Decimal, r[1:]), strict=True))
             for r in table_rows(obs['text'], 'Date | EUR | GBP | CAD')}
    obs = yield click('nav-policy')
    meal_cap = Decimal(re.search(r'Daily meal cap: \$(\d+)', obs['text']).group(1))
    lodging_cap = Decimal(re.search(r'Nightly lodging cap: \$(\d+)', obs['text']).group(1))
    threshold = Decimal(re.search(r'Receipt threshold: \$(\d+)', obs['text']).group(1))
    obs = yield click('nav-claims')
    obs = yield fill('field-employee', target)
    obs = yield click('btn-apply')
    todo = [r[0] for r in table_rows(obs['text'], 'Claim | Employee | Trip | Status') if r[3] == 'Submitted']

    def rate(day, currency):
        if currency == 'USD':
            return Decimal(1)
        year, month, number = map(int, day.split('-'))
        while f'{year}-{month:02d}-{number:02d}' not in rates:
            number -= 1  # every trip day falls inside one month of published rates
        return rates[f'{year}-{month:02d}-{number:02d}'][currency]
    for claim in todo:
        obs = yield click('claim-' + slug(claim))
        first, last = re.search(r'Trip: (\S+) to (\S+) \(first', obs['text']).groups()
        lines = table_rows(obs['text'], 'Date | Category | Merchant | Amount | Currency | Receipt')
        rows = [(d, c, cents(Decimal(a) * rate(d, cur)), r) for d, c, _, a, cur, r in lines
                if first <= d <= last and c != 'Personal']
        if any(r == 'No' and usd > threshold for _, _, usd, r in rows):
            decision, amount = 'Reject', '0.00'
        else:
            meals, total = {}, Decimal(0)
            for day, category, usd, _ in rows:
                if category == 'Meals':
                    if policy == 'per-line-meals':
                        total += min(usd, meal_cap)
                    else:
                        meals[day] = meals.get(day, Decimal(0)) + usd
                elif category == 'Lodging':
                    total += min(usd, lodging_cap)
                else:
                    total += usd
            total += sum(min(v, meal_cap) for v in meals.values())
            decision, amount = 'Approve', f'{total:.2f}'
        obs = yield fill('field-decision', decision)
        obs = yield fill('field-amount', amount)
        obs = yield click('btn-save')
        obs = yield click('back')


# ------------------------------------------------------------------ allocation
def solve_allocation(goal, policy):
    obs = yield click('nav-warehouses')
    header, rows = header_rows(obs['text'], 'Warehouse | Serves region')
    skus = header[2:]
    stock = {r[0]: dict(zip(skus, map(int, r[2:]), strict=True)) for r in rows}
    serves = {r[1]: r[0] for r in rows}
    obs = yield click('nav-orders')
    pages = yield from walk_items(obs, 'order-')
    orders = []
    for page in pages:
        number = page['text'].split('\n')[0].split()[-1]
        region, service, placed, status = re.search(
            r'Region: (\w+)\. Service: (\w+)\. Placed: (\S+)\. Status: (\w+)\.', page['text']).groups()
        lines = [(r[0], int(r[2])) for r in table_rows(page['text'], 'Product | Description | Quantity')]
        orders.append((number, region, service, placed, status, lines))
    picks = {o[0]: 'Unallocated' for o in orders}
    queue = sorted((o for o in orders if o[4] == 'Open'), key=lambda o: (0 if o[2] == 'Express' else 1, o[3]))
    for number, region, _, _, _, lines in queue:
        fits = [w for w in sorted(stock) if all(stock[w][s] >= q for s, q in lines)]
        if not fits:
            picks[number] = 'Backorder'
            continue
        home = serves[region]
        pick = home if home in fits else sorted(fits, key=lambda w: (-sum(stock[w].values()), w))[0]
        picks[number] = pick
        if policy != 'opening-stock':
            for sku, qty in lines:
                stock[pick][sku] -= qty
    obs = yield click('nav-allocation-sheet')
    for number, value in sorted(picks.items()):
        obs = yield fill('field-ord-' + number.split('-')[1], value)
    obs = yield click('btn-save')


# ------------------------------------------------------------------ access
def solve_access(goal, policy):
    today = re.search(r'Today is (\S+?)\. ', goal).group(1)
    resource = re.search(r'access review for the resource (.+?) on the directory site', goal).group(1)
    obs = yield click('nav-hr')
    ended = {r[0] for r in table_rows(obs['text'], 'User | Name | Contract ends') if r[2] < today}
    away = {r[0] for r in table_rows(obs['text'], 'User | Name | From | To') if r[2] <= today <= r[3]}
    obs = yield click('nav-resources')
    granted = next(r[1].split(', ') for r in table_rows(obs['text'], 'Resource | Access granted to groups')
                   if r[0] == resource)
    obs = yield click('nav-groups')
    members = {r[0]: ([] if r[1] == 'none' else r[1].split(', ')) for r in table_rows(obs['text'], 'Group | Member groups')}
    paths = set(granted)
    if policy != 'direct-only':
        frontier = list(granted)
        while frontier:
            group = frontier.pop()
            for child in members[group]:
                if child not in paths:
                    paths.add(child)
                    frontier.append(child)
    obs = yield click('nav-users')
    for user in sorted(ended | away):
        while not has(obs, 'user-' + slug(user)):
            obs = yield click('page-next')
        obs = yield click('user-' + slug(user))
        boxes = [e for e in obs['elements'] if e['id'].startswith('groups-') and e.get('checked')]
        drop = [e for e in boxes if e['checkbox'] in paths]
        for element in drop:
            obs = yield click(element['id'])
        if drop:
            obs = yield click('btn-save')
        obs = yield click('back')
        while has(obs, 'page-prev'):
            obs = yield click('page-prev')


# ------------------------------------------------------------------ rota
def solve_rota(goal, policy):
    def span(day, start, end):
        base = DAYS.index(day) * 1440
        a = base + int(start[:2]) * 60 + int(start[3:])
        b = base + int(end[:2]) * 60 + int(end[3:])
        return a, b if b > a else b + 1440
    obs = yield click('nav-staff')
    staff = {r[0]: {'skills': r[1].split(', '), 'max': int(r[2]) * 60,
                    'off': [] if r[3] == 'none' else r[3].split(', ')}
             for r in table_rows(obs['text'], 'Name | Skills | Max hours per week | Unavailable days')}
    obs = yield click('nav-schedule')
    booked = {name: [] for name in staff}
    for day, start, end, name in table_rows(obs['text'], 'Day | Start | End | Staff'):
        booked[name].append(span(day, start, end))
    obs = yield click('nav-open-shifts')
    shifts = [(span(d, s, e), number, d, skill) for number, d, s, e, skill in
              table_rows(obs['text'], 'Shift | Day | Start | End | Skill')]
    rest = 0 if policy == 'no-rest' else 660
    picks = {}
    for (start, end), number, day, skill in sorted(shifts):
        best = None
        for name in sorted(staff):
            info = staff[name]
            if skill not in info['skills'] or day in info['off']:
                continue
            if any(start < b + rest and a < end + rest for a, b in booked[name]):
                continue
            hours = sum(b - a for a, b in booked[name])
            if hours + end - start > info['max']:
                continue
            if best is None or hours < best[0]:
                best = (hours, name)
        if best:
            booked[best[1]].append((start, end))
        picks[number] = best[1] if best else 'Agency'
    obs = yield click('nav-assignment-sheet')
    for number, value in sorted(picks.items()):
        obs = yield fill('field-shift-' + number.split('-')[1], value)
    obs = yield click('btn-save')


# ------------------------------------------------------------------ claims
def solve_claims(goal, policy):
    obs = yield click('nav-plan')
    plan = {r[0]: r[1] for r in table_rows(obs['text'], 'Item | Value')}
    deductible = Decimal(plan['Deductible']) - Decimal(plan['Deductible met so far'])
    pocket = Decimal(plan['Out-of-pocket maximum']) - Decimal(plan['Out-of-pocket met so far'])
    share = Decimal(plan['Coinsurance (member share)'].rstrip('%')) / 100
    copay = Decimal(plan['Office visit copay'])
    obs = yield click('nav-fee-schedule')
    fees = {r[0]: (r[2] == 'Office visit', Decimal(r[3])) for r in table_rows(obs['text'], 'Code | Service | Type | Allowed')}
    obs = yield click('nav-directory')
    network = {r[0]: r[1] for r in table_rows(obs['text'], 'Provider | Network')}
    obs = yield click('nav-claims')
    pages = yield from walk_items(obs, 'claim-')
    claims = []
    for page in pages:
        number = page['text'].split('\n')[0].split()[-1]
        day, provider, code, billed = re.search(
            r'Service date: (\S+)\. Provider: (.+?)\. Code: (\d+) .*?Billed: ([\d.]+)\.', page['text']).groups()
        duplicate = 'Duplicate of' in page['text']
        claims.append((day, number, provider, code, Decimal(billed), duplicate))
    values = {}
    for _day, number, provider, code, billed, duplicate in sorted(claims):
        if duplicate:
            plan_pays, member = Decimal(0), Decimal(0)
        elif network[provider] != 'In network':
            plan_pays, member = Decimal(0), billed
        else:
            office, allowed = fees[code]
            if policy == 'billed':
                allowed = billed
            if office:
                member = min(copay, allowed, pocket)
            else:
                first = min(deductible, allowed)
                member = min(first + cents((allowed - first) * share), pocket)
                deductible -= min(first, member)
            pocket -= member
            plan_pays = allowed - member
        key = number.split('-')[1]
        values['plan-' + key], values['member-' + key] = f'{plan_pays:.2f}', f'{member:.2f}'
    obs = yield click('nav-claims-sheet')
    for name, value in sorted(values.items()):
        obs = yield fill('field-' + name, value)
    obs = yield click('btn-save')


BROWSER = {'expenses': solve_expenses, 'allocation': solve_allocation, 'access': solve_access, 'rota': solve_rota,
           'claims': solve_claims}


def browser_solver(task, policy='reference'):
    return BROWSER[task.initial['family']](task.goal, policy)


class OfflineBrowser3(ui2.OfflineBrowser):
    """The UI-2 offline browser over the worker's generic UI-3 site."""
    def __init__(self, spec):
        self.module = ui2.worker_module()
        self.site = self.module.make_site(spec)
        self.go('/')


def run_browser(task, policy='reference', limit=120):
    browser = OfflineBrowser3(task.initial)
    solver = browser_solver(task, policy)
    steps = 0
    try:
        action = next(solver)
        while steps < limit:
            observation = browser.act(*action)
            steps += 1
            action = solver.send(observation)
    except StopIteration:
        pass
    return browser.export(), steps


class ScriptedSolver(ui2.ScriptedSolver):
    """One JSON action per controller turn for the zero-inference VM self-test."""
    def __init__(self, task, policy='reference'):
        self.task, self.policy, self.domain = task, policy, task.domain
        self.started, self.visual = False, None
        self.generator = browser_solver(task, policy)
