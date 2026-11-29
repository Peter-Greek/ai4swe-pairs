"""Public synthetic UI fixtures and controller-only independent expected values."""
from itertools import permutations

from .tasks import TASKS, Task

VERSION = 'ui-1'


def add(name, domain, title, source, fields, expected, contract):
    task = Task(name, domain, contract + ' Read the Source view, enter the three answers in the Form view, '
                'click Save, and verify the saved state. Use synthetic data only. '
                'Comma-separated answers have no spaces. Never use terminals, browser developer tools or external sites.',
                initial={'title': title, 'source': source, 'fields': fields, 'suite': VERSION},
                expected=expected, fields=tuple(fields), suite=VERSION)
    TASKS[name] = task


def register():
    invoices = [('I01', 1, 120, 'approved'), ('I02', 1, 75, 'approved'), ('I01', 2, 135, 'draft'),
                ('I03', 1, 90, 'void'), ('I02', 2, 80, 'approved'), ('I04', 1, 40, 'approved'),
                ('I01', 3, 125, 'approved'), ('I04', 2, 60, 'draft')]
    latest = {}
    for key, rev, amount, status in invoices:
        if status == 'approved' and (key not in latest or rev > latest[key][0]):
            latest[key] = (rev, amount)
    add('web-invoices', 'browser', 'Invoice reconciliation',
        'Invoice | Revision | Amount | State\n' + '\n'.join(' | '.join(map(str, r)) for r in invoices),
        ['selected', 'total', 'count'],
        {'selected': ','.join(f'{k}@{v[0]}' for k, v in sorted(latest.items())),
         'total': str(sum(v[1] for v in latest.values())), 'count': str(len(latest))},
        'For each invoice choose its highest approved revision; draft and void rows do not supersede approved rows. '
        'selected is sorted invoice@revision, total is the sum of the chosen amounts, count is the invoice count.')

    items = [('A', 4, 9), ('B', 5, 12), ('C', 3, 8), ('D', 6, 15), ('E', 2, 4), ('F', 3, 7)]
    candidates = []
    for mask in range(1 << len(items)):
        chosen = [v for i, v in enumerate(items) if mask >> i & 1]
        ids = ''.join(v[0] for v in chosen)
        cost, value = sum(v[1] for v in chosen), sum(v[2] for v in chosen)
        if cost <= 12 and ('D' not in ids or 'A' in ids) and not ('B' in ids and 'C' in ids):
            candidates.append((-value, cost, ids))
    value, cost, ids = min(candidates)
    add('web-cart', 'browser', 'Constrained purchase planning',
        'Budget: 12. D requires A. B and C conflict.\nItem | Cost | Value\n'
        + '\n'.join(' | '.join(map(str, r)) for r in items), ['items', 'cost', 'value'],
        {'items': ','.join(ids), 'cost': str(cost), 'value': str(-value)},
        'Choose a feasible subset maximizing total value, then minimizing cost, then lexicographically '
        'minimizing the sorted item IDs. items lists sorted IDs; cost and value are integer totals.')

    jobs = {'A': (3, 0, ''), 'B': (2, 1, 'A'), 'C': (4, 0, ''), 'D': (1, 8, 'B')}
    feasible = []
    for order in permutations(jobs):
        done, clock, idle = set(), 0, 0
        for j in order:
            duration, release, need = jobs[j]
            if need and need not in done:
                break
            idle += max(0, release - clock)
            clock = max(clock, release) + duration
            done.add(j)
        if len(done) == len(jobs):
            feasible.append((clock, order, idle))
    finish, order, idle = min(feasible)
    add('web-schedule', 'browser', 'Single-machine schedule',
        'Job | Duration | Release | Prerequisite\n' + '\n'.join(
            f'{j} | {d} | {r} | {p or "none"}' for j, (d, r, p) in jobs.items()),
        ['order', 'finish', 'idle'], {'order': ','.join(order), 'finish': str(finish), 'idle': str(idle)},
        'Schedule all nonpreemptive jobs on one machine starting at time 0; respect releases and prerequisites. '
        'Execute each chosen job as soon as possible. Minimize finish, then lexicographic job order. '
        'order is the comma-separated sequence, finish and idle are integer time units.')

    tickets = [('T1', 1, 'open', 3, 14, 'Mira'), ('T2', 1, 'open', 4, 16, 'Jon'),
               ('T1', 2, 'closed', 5, 12, 'Mira'), ('T3', 1, 'open', 4, 11, 'Lee'),
               ('T2', 2, 'open', 4, 10, 'Sam'), ('T3', 2, 'open', 4, 10, 'Alex')]
    last = {}
    for row in tickets:
        if row[0] not in last or row[1] > last[row[0]][1]:
            last[row[0]] = row
    selected = min((r for r in last.values() if r[2] == 'open'), key=lambda r: (-r[3], r[4], r[0]))
    add('web-tickets', 'browser', 'Support queue history',
        'Ticket | Revision | State | Severity | Due | Owner\n' + '\n'.join(' | '.join(map(str, r)) for r in tickets),
        ['ticket', 'owner', 'due'], {'ticket': selected[0], 'owner': selected[5], 'due': str(selected[4])},
        'Use only the highest revision per ticket. Among open tickets choose highest severity, earliest '
        'numeric due time, then smallest ticket ID. Return its ticket, owner and due.')

    versions = [('alpha', 1, 'approved'), ('beta', 1, 'approved'), ('alpha', 3, 'draft'),
                ('gamma', 2, 'approved'), ('beta', 2, 'approved'), ('gamma', 3, 'rejected')]
    picks = {}
    for name, revision, status in versions:
        if status == 'approved':
            picks[name] = max(picks.get(name, 0), revision)
    add('gui-versions', 'desktop', 'Approved file versions',
        'Document | Revision | State\n' + '\n'.join(' | '.join(map(str, r)) for r in versions),
        ['manifest', 'revision_sum', 'files'],
        {'manifest': ','.join(f'{k}-v{v}.txt' for k, v in sorted(picks.items())),
         'revision_sum': str(sum(picks.values())), 'files': str(len(picks))},
        'Create a manifest of the highest approved revision of each document. Preserve originals. '
        'manifest contains sorted name-vREV.txt names, revision_sum is the sum of revisions, files is the count.')

    events = [('e1', 'A', 'B', 30), ('e2', 'B', 'C', 50), ('e1', 'A', 'B', 30),
              ('e3', 'C', 'A', 80), ('e4', 'A', 'C', 15), ('e5', 'C', 'B', 5)]
    balance, seen = {'A': 100, 'B': 20, 'C': 5}, set()
    for key, src, dest, amount in events:
        if key not in seen and balance[src] >= amount:
            balance[src] -= amount
            balance[dest] += amount
        seen.add(key)
    add('gui-ledger', 'desktop', 'CSV transfer reconciliation',
        'Initial balances: A=100, B=20, C=5.\nID | From | To | Amount\n'
        + '\n'.join(' | '.join(map(str, r)) for r in events), ['A', 'B', 'C'],
        {k: str(v) for k, v in balance.items()},
        'Replay rows in displayed order. First occurrence of each ID reserves that ID even if rejected. '
        'Ignore duplicate IDs. Apply a transfer only if the source has enough funds; otherwise change nothing. '
        'Enter final balances A, B and C as integers.')

    notes = [('title', 1, 'approved', 'Launch review'), ('owner', 1, 'approved', 'Dana'),
             ('deadline', 1, 'approved', '2026-12-02'), ('title', 2, 'draft', 'Confidential launch'),
             ('owner', 3, 'approved', 'Ravi'), ('deadline', 2, 'approved', '2026-12-04')]
    final, revisions = {}, {}
    for field, revision, status, value in notes:
        if status == 'approved' and revision > revisions.get(field, 0):
            final[field] = value
            revisions[field] = revision
    add('gui-memo', 'desktop', 'Document revision notes',
        'Field | Revision | State | Value\n' + '\n'.join(' | '.join(map(str, r)) for r in notes),
        ['title', 'owner', 'deadline'], final,
        'For each field select its highest approved revision, ignoring drafts. '
        'Save exactly the title, owner and ISO deadline; preserve capitalization.')

    lines = [('P', 3, 17), ('Q', 2, 29), ('R', 4, 8)]
    subtotal = sum(q * price for _, q, price in lines)
    discount = subtotal // 10
    total = subtotal - discount + (subtotal - discount) * 5 // 100
    add('gui-export', 'desktop', 'Consistent report exports',
        'Item | Quantity | Unit price\n' + '\n'.join(' | '.join(map(str, r)) for r in lines)
        + '\nDiscount: floor(subtotal / 10). Tax: floor((subtotal - discount) * 5 / 100).',
        ['subtotal', 'discount', 'total'], {'subtotal': str(subtotal), 'discount': str(discount), 'total': str(total)},
        'Compute the subtotal, discount and final total including tax. Save creates CSV and text exports; '
        'verify they describe the same three integer values.')


register()
