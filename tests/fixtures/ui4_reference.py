"""Reference and deliberately wrong UI-4 solvers (browser frontier tier, second design). Synthetic evidence only.

Each solver reads only the public goal and its observations (page text and element ids) and derives the answer
with logic written separately from ``ai4swe.ui4_oracle``, which this module never imports. The wrong policy of
each family breaks exactly one rule that is new in UI-4, so its trials must fail grading.
"""
from __future__ import annotations

import importlib.util
import re
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

_spec = importlib.util.spec_from_file_location('ui2_reference_for_ui4', Path(__file__).with_name('ui2_reference.py'))
ui2 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ui2)
table_rows, has, click, fill = ui2.table_rows, ui2.has, ui2.click, ui2.fill

WRONG = {'expenses': 'no-corrections', 'allocation': 'no-reserve', 'access': 'ignore-changes', 'rota': 'ignore-nights',
         'claims': 'individual-only'}
DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']


def cents(value):
    return value.quantize(Decimal('0.01'), ROUND_HALF_UP)


def slug(value):
    return re.sub(r'[^a-z0-9]+', '-', str(value).lower()).strip('-')


def dollars(value):
    return Decimal(value.replace('$', '').replace(',', ''))


def header_rows(text, prefix):
    header = next(line for line in text.split('\n') if line.startswith(prefix))
    return header.split(' | '), table_rows(text, header)


def walk_items(obs, first_prefix):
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
    if policy != 'no-corrections':
        for day, currency, value in table_rows(obs['text'], 'Date | Currency | Corrected rate'):
            rates[day][currency] = Decimal(value)
    obs = yield click('nav-destinations')
    tiers = {r[0]: int(r[3]) for r in table_rows(obs['text'], 'City | Country | Currency | Tier')}
    obs = yield click('nav-policy')
    caps = {int(r[0].split()[1]): (dollars(r[1]), dollars(r[2]))
            for r in table_rows(obs['text'], 'Tier | Daily meal cap | Nightly lodging cap')}
    threshold = dollars(re.search(r'worth more than (\$[\d.,]+) after conversion', obs['text']).group(1))
    since, amended_tier, amended_cap = re.search(
        r'dated on or after (\S+), the Tier (\d) nightly lodging cap is (\$[\d.,]+?)\. ', obs['text']).groups()
    amended_tier, amended_cap = int(amended_tier), dollars(amended_cap)

    def rate(day, currency):
        if currency == 'USD':
            return Decimal(1)
        year, month, number = map(int, day.split('-'))
        while f'{year}-{month:02d}-{number:02d}' not in rates:
            number -= 1  # every counted line falls in November, after the first published date
        return rates[f'{year}-{month:02d}-{number:02d}'][currency]
    obs = yield click('nav-claims')
    obs = yield fill('field-employee', target)
    obs = yield click('btn-apply')
    first_link = next(e['id'] for e in obs['elements'] if e['id'].startswith('claim-'))
    obs = yield click(first_link)
    while True:
        city, first, last, advance, status = re.search(
            r'Destination: (.+?)\. Trip: (\S+) to (\S+) \(first and last day\)\. Cash advance: (none|\$[\d.,]+)\. '
            r'Status: (\w+)\.', obs['text']).groups()
        if status == 'Submitted':
            meal, lodging = caps[tiers[city]]
            lines = table_rows(obs['text'], 'Date | Category | Merchant | Amount | Currency | Receipt')
            rows = [(d, c, cents(Decimal(a) * rate(d, cur)), r) for d, c, _, a, cur, r in lines
                    if first <= d <= last and c != 'Personal']
            if any(r == 'No' and value > threshold for _, _, value, r in rows):
                decision, amount = 'Reject', '0.00'
            else:
                meals, total = {}, Decimal(0)
                for day, category, value, _ in rows:
                    if category == 'Meals':
                        meals[day] = meals.get(day, Decimal(0)) + value
                    elif category == 'Lodging':
                        cap = amended_cap if tiers[city] == amended_tier and day >= since else lodging
                        total += min(value, cap)
                    else:
                        total += value
                for day, value in meals.items():
                    total += min(value, cents(meal * Decimal('0.75')) if day in (first, last) else meal)
                total = max(Decimal(0), total - (Decimal(0) if advance == 'none' else dollars(advance)))
                decision, amount = 'Approve', f'{total:.2f}'
            obs = yield fill('field-decision', decision)
            obs = yield fill('field-amount', amount)
            obs = yield click('btn-save')
        if not has(obs, 'next-item'):
            break
        obs = yield click('next-item')


# ------------------------------------------------------------------ allocation
def solve_allocation(goal, policy):
    obs = yield click('nav-warehouses')
    header, rows = header_rows(obs['text'], 'Warehouse | Serves region')
    skus = header[2:]
    stock = {r[0]: dict(zip(skus, map(int, r[2:]), strict=True)) for r in rows}
    serves = {r[1]: r[0] for r in rows}
    for warehouse, sku, counted in table_rows(obs['text'], 'Warehouse | Product | Counted'):
        stock[warehouse][sku] = int(counted)
    obs = yield click('nav-customers')
    customers = {r[0]: (r[1] == 'Gold', r[2] == 'Yes') for r in table_rows(obs['text'], 'Customer | Tier | Credit hold')}
    obs = yield click('nav-orders')
    pages = yield from walk_items(obs, 'order-')
    orders = []
    for page in pages:
        number = page['text'].split('\n')[0].split()[-1]
        customer, region, service, placed, status = re.search(
            r'Customer: (.+?)\. Region: (\w+)\. Service: (\w+)\. Placed: (\S+)\. Status: (\w+)\.', page['text']).groups()
        lines = [(r[0], int(r[2])) for r in table_rows(page['text'], 'Product | Description | Quantity')]
        orders.append((number, customer, region, service, placed, status, lines))
    picks = {o[0]: 'Unallocated' for o in orders}
    queue = []
    for order in orders:
        if order[5] != 'Open':
            continue
        if customers[order[1]][1]:
            picks[order[0]] = 'Hold'
        else:
            queue.append(order)
    queue.sort(key=lambda o: (o[3] != 'Express', not customers[o[1]][0], o[4]))
    for number, _, region, service, _, _, lines in queue:
        keep = 2 if service == 'Standard' and policy != 'no-reserve' else 0
        fits = [w for w in sorted(stock) if all(stock[w][s] - q >= keep for s, q in lines)]
        if not fits:
            picks[number] = 'Backorder'
            continue
        home = serves[region]
        pick = home if home in fits else sorted(fits, key=lambda w: (-sum(stock[w].values()), w))[0]
        picks[number] = pick
        for sku, qty in lines:
            stock[pick][sku] -= qty
    obs = yield click('nav-allocation-sheet')
    for number, value in sorted(picks.items()):
        obs = yield fill('field-ord-' + number.split('-')[1], value)
    obs = yield click('btn-save')


# ------------------------------------------------------------------ access
def solve_access(goal, policy):
    today = re.search(r'Today is (\S+?)\. ', goal).group(1)
    review = re.search(r'for the resources (.+?) and (.+?) on the directory site', goal).groups()
    obs = yield click('nav-hr')
    contracts = {r[0]: r[2] for r in table_rows(obs['text'], 'User | Name | Contract ends')}
    leave = {}
    for r in table_rows(obs['text'], 'User | Name | From | To'):
        leave.setdefault(r[0], []).append((r[2], r[3]))
    if policy != 'ignore-changes':
        for _day, user, _name, change in table_rows(obs['text'], 'Recorded | User | Name | Change'):
            if change.startswith('Contract extended to '):
                contracts[user] = change.split()[-1]
            elif change.startswith('Leave starting '):
                start = change.split()[2]
                leave[user] = [p for p in leave.get(user, []) if p[0] != start]
            elif change.startswith('Leave added: '):
                start, _, stop = change[len('Leave added: '):].split()
                leave.setdefault(user, []).append((start, stop))
    obs = yield click('nav-exemptions')
    exempt = {r[0] for r in table_rows(obs['text'], 'User | Name | Reason')}
    losing = {u for u, end in contracts.items() if end < today}
    losing |= {u for u, periods in leave.items() if any(a <= today <= b for a, b in periods)}
    losing -= exempt
    obs = yield click('nav-resources')
    rows = table_rows(obs['text'], 'Resource | Access granted to groups | Denied groups')
    grants = {r[0]: r[1].split(', ') for r in rows}
    denied = {r[0]: set() if r[2] == 'none' else set(r[2].split(', ')) for r in rows}
    obs = yield click('nav-groups')
    members = {r[0]: ([] if r[1] == 'none' else r[1].split(', ')) for r in table_rows(obs['text'], 'Group | Member groups')}
    paths = {}
    for resource in review:
        frontier = list(grants[resource])
        found = set(frontier)
        while frontier:
            for child in members[frontier.pop()]:
                if child not in found:
                    found.add(child)
                    frontier.append(child)
        paths[resource] = found
    obs = yield click('nav-users')
    for user in sorted(losing):
        while not has(obs, 'user-' + slug(user)):
            obs = yield click('page-next')
        obs = yield click('user-' + slug(user))
        mine = {e['checkbox'] for e in obs['elements'] if e['id'].startswith('groups-') and e.get('checked')}
        via = set()
        for resource in review:
            if not mine & denied[resource]:
                via |= mine & paths[resource]
        drop = [e for e in obs['elements'] if e['id'].startswith('groups-') and e.get('checked') and e['checkbox'] in via]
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
    obs = yield click('nav-requests')
    for name, day, status in table_rows(obs['text'], 'Name | Day | Status'):
        if status == 'Approved':
            staff[name]['off'].append(day)
    obs = yield click('nav-schedule')
    booked = {name: [] for name in staff}
    for day, start, end, name in table_rows(obs['text'], 'Day | Start | End | Staff'):
        booked[name].append(span(day, start, end) + (start == '22:00',))
    obs = yield click('nav-open-shifts')
    shifts = [(span(d, s, e), number, d, skill, s == '22:00') for number, d, s, e, skill in
              table_rows(obs['text'], 'Shift | Day | Start | End | Skill')]
    picks = {}
    for (start, end), number, day, skill, night in sorted(shifts):
        best = None
        for name in sorted(staff):
            info, mine = staff[name], booked[name]
            if skill not in info['skills'] or day in info['off']:
                continue
            if any(start < b + 660 and a < end + 660 for a, b, _ in mine):
                continue
            hours = sum(b - a for a, b, _ in mine)
            if hours + end - start > info['max']:
                continue
            if night and policy != 'ignore-nights' and sum(n for _, _, n in mine) >= 2:
                continue
            key = (hours, len(mine), name)
            if best is None or key < best:
                best = key
        if best:
            booked[best[2]].append((start, end, night))
        picks[number] = best[2] if best else 'Agency'
    obs = yield click('nav-assignment-sheet')
    for number, value in sorted(picks.items()):
        obs = yield fill('field-shift-' + number.split('-')[1], value)
    obs = yield click('btn-save')


# ------------------------------------------------------------------ claims
def solve_claims(goal, policy):
    obs = yield click('nav-plan')
    plan = {r[0]: r[1] for r in table_rows(obs['text'], 'Item | Value')}
    ded_i, ded_f = Decimal(plan['Individual deductible']), Decimal(plan['Family deductible'])
    oop_i, oop_f = Decimal(plan['Individual out-of-pocket maximum']), Decimal(plan['Family out-of-pocket maximum'])
    share = Decimal(plan['Coinsurance (member share)'].rstrip('%')) / 100
    copay = Decimal(plan['Office visit copay'])
    ytd = table_rows(obs['text'], 'Member | Deductible met | Out-of-pocket met')
    ded = {r[0]: Decimal(r[1]) for r in ytd}
    oop = {r[0]: Decimal(r[2]) for r in ytd}
    obs = yield click('nav-fee-schedule')
    fees = {r[0]: (r[2] == 'Office visit', Decimal(r[3]), r[4] == 'Required')
            for r in table_rows(obs['text'], 'Code | Service | Type | Allowed | Prior authorization')}
    obs = yield click('nav-directory')
    network = {r[0]: r[1] for r in table_rows(obs['text'], 'Provider | Network')}
    obs = yield click('nav-claims')
    pages = yield from walk_items(obs, 'claim-')
    claims = []
    for page in pages:
        number = page['text'].split('\n')[0].split()[-1]
        member, day, provider, code, billed, auth = re.search(
            r'Member: (.+?)\. Service date: (\S+)\. Provider: (.+?)\. Code: (\d+) .*?Billed: ([\d.]+)\. '
            r'Authorization: (\S+?)\. ', page['text']).groups()
        replaces = re.search(r'replaces (CLM-\d+)', page['text'])
        claims.append((day, number, member, provider, code, Decimal(billed), auth != 'none',
                       'Duplicate of' in page['text'], replaces.group(1) if replaces else None))
    replaced = {c[8] for c in claims if c[8]}
    values = {}
    for _day, number, member, provider, code, billed, authorized, duplicate, _ in sorted(claims):
        if duplicate or number in replaced:
            plan_pays, paid = Decimal(0), Decimal(0)
        elif network[provider] != 'In network':
            plan_pays, paid = Decimal(0), billed
        elif fees[code][2] and not authorized:
            plan_pays, paid = Decimal(0), Decimal(0)
        else:
            office, allowed, _ = fees[code]
            ded_left, oop_left = ded_i - ded[member], oop_i - oop[member]
            if policy != 'individual-only':
                ded_left = min(ded_left, ded_f - sum(ded.values()))
                oop_left = min(oop_left, oop_f - sum(oop.values()))
            ded_left, oop_left = max(ded_left, Decimal(0)), max(oop_left, Decimal(0))
            if office:
                first, paid = Decimal(0), min(copay, allowed, oop_left)
            else:
                first = min(ded_left, allowed)
                paid = min(first + cents((allowed - first) * share), oop_left)
            ded[member] += min(first, paid)
            oop[member] += paid
            plan_pays = allowed - paid
        key = number.split('-')[1]
        values['plan-' + key], values['member-' + key] = f'{plan_pays:.2f}', f'{paid:.2f}'
    obs = yield click('nav-claims-sheet')
    for name, value in sorted(values.items()):
        obs = yield fill('field-' + name, value)
    obs = yield click('btn-save')


BROWSER = {'expenses': solve_expenses, 'allocation': solve_allocation, 'access': solve_access, 'rota': solve_rota,
           'claims': solve_claims}


def browser_solver(task, policy='reference'):
    return BROWSER[task.initial['family']](task.goal, policy)


class OfflineBrowser4(ui2.OfflineBrowser):
    """The UI-2 offline browser over the worker's generic site engine, as the guest builds it for UI-4."""
    def __init__(self, spec):
        self.module = ui2.worker_module()
        self.site = self.module.make_site(spec)
        self.go('/')


def run_browser(task, policy='reference', limit=160):
    browser = OfflineBrowser4(task.initial)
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
