"""UI-2: seeded multi-page browser and multi-view desktop fixtures.

Each family has one calibration instance (``-cal``) and four measurement instances
(``-1`` .. ``-4``). ``initial`` is the public fixture specification sent only to the
disposable action VM; models receive the goal and their own observations. Expected
final states are computed by ``ui2_oracle`` from the raw data, never from a solver.
"""
from __future__ import annotations

import random

from .tasks import TASKS, Task

VERSION = 'ui-2'
# Screenshot-only twins of the browser tasks (Dec 2026 pilot): same sites, data and grading.
VISUAL_VERSION = 'ui-2-visual'
SEEDS = ('cal', 1, 2, 3, 4)
BROWSER_FAMILIES = ('invoices', 'shop', 'calendar', 'tickets')
DESKTOP_FAMILIES = ('release', 'ledger', 'memo', 'export')
COMMON = (' Use only the provided tools on this synthetic application. All data is synthetic. '
          'Never use terminals, developer tools or external sites. The controller grades the saved state '
          'after you finish; a confirmation message on screen is not a grade. How to act: each reply is one JSON '
          'action. The listed tools are not native functions that you call yourself; the controller performs the '
          'action you request and returns its result in the next message.')
# Added Dec 4 after pilot window 2: only the newest screenshot is attached to each request.
BROWSER_VISUAL = (' This is the screenshot-only version: each observation is only a screenshot of the 1920x1080 '
                  'Chromium window that shows the site, with no page text and no element list. Act with '
                  'desktop.click at pixel coordinates, desktop.type for text at the keyboard focus, desktop.key '
                  'and desktop.scroll. Pages can be taller than the window; scroll down to see the rest.')
DESKTOP_MEMORY = (' Each request shows you only the newest screenshot; earlier screenshots are not repeated. Use '
                  'desktop.note to write down facts you will need after switching tabs or scrolling.')

CUSTOMERS = ['Acme Tools', 'Birch Labs', 'Cobalt Foods', 'Delta Print', 'Elm Studio', 'Fjord Ships']
PEOPLE = ['Ana Ruiz', 'Ben Okafor', 'Chen Wei', 'Dana Kim', 'Eli Moss', 'Farah Aziz']
ENGINEERS = ['Grace Lin', 'Hugo Diaz', 'Ivy Chen', 'Jonas Berg', 'Kemi Ade', 'Liam Park']
PRODUCTS = ['Atlas', 'Beacon', 'Comet']
DAYS = ('2026-12-07', '2026-12-08')


def minutes(text):
    hours, mins = text.split(':')
    return int(hours) * 60 + int(mins)


def clock(value):
    return f'{value // 60:02d}:{value % 60:02d}'


# ---------------------------------------------------------------- browser data
def invoices(seed):
    rng = random.Random(f'ui2-invoices-{seed}')
    customers = rng.sample(CUSTOMERS, 4)
    target = customers[0]
    patterns = {'plain': ['approved'], 'draft-after': ['approved', 'approved', 'draft'],
                'void-after': ['approved', 'void'], 'void-before': ['void', 'approved'],
                'no-approved': ['draft', 'disputed'], 'disputed-after': ['approved', 'disputed'],
                'double': ['draft', 'approved', 'approved']}
    chosen = ['draft-after', 'void-after', 'no-approved', 'void-before', 'disputed-after']
    chosen += rng.sample(['plain', 'double'], 1 + (rng.random() < .5))
    rng.shuffle(chosen)
    ids = sorted(rng.sample(range(101, 990), 15))
    owners = [target] * len(chosen) + [rng.choice(customers[1:]) for _ in range(15 - len(chosen))]
    rng.shuffle(owners)
    states = iter(chosen)
    records = []
    for number, owner in zip(ids, owners, strict=True):
        shape = next(states) if owner == target else rng.choice(list(patterns))
        day = rng.randrange(2, 12)
        revisions = []
        for rev, state in enumerate(patterns[shape], 1):
            day += rng.randrange(1, 4)
            revisions.append({'rev': rev, 'amount': rng.randrange(60, 950, 5), 'state': state,
                              'updated': f'2026-11-{day:02d}'})
        records.append({'id': f'INV-{number}', 'customer': owner, 'revisions': revisions})
    goal = (f'On the invoice site, reconcile customer {target}. For each of that customer\'s invoices take its '
            'highest-numbered revision whose state is approved; draft and disputed revisions never replace an '
            'approved one. Exclude an invoice that has no approved revision, and exclude an invoice whose list '
            'contains a void revision numbered higher than that approved revision (it was cancelled); a void revision '
            'older than the approved one does not matter. Then open the Reconcile page and submit: invoices = the '
            'included invoice IDs in ascending order, each followed by @ and the chosen revision number, joined by '
            'commas without spaces (example: INV-104@2,INV-311@1); total = the sum of the chosen revisions\' amounts '
            'as an integer; count = the number of included invoices. Submit once you are sure; the last submission counts.')
    return {'family': 'invoices', 'title': 'Northwind invoices', 'customers': customers, 'target': target,
            'records': records, 'page_size': 6}, goal


def shop(seed):
    rng = random.Random(f'ui2-shop-{seed}')
    while True:
        connectors = ['HDMI', 'DisplayPort', 'USB-C']
        monitors = []
        for number in sorted(rng.sample(range(10, 99), 7)):
            monitors.append({'id': f'M-{number}', 'name': rng.choice(['Vista', 'Lumen', 'Orbit', 'Pixel', 'Nova'])
                             + f' {rng.choice([24, 27, 32])}{rng.choice("QKX")}',
                             'price': rng.randrange(149, 420), 'rating': rng.randrange(33, 50) / 10,
                             'stock': rng.choice(['In stock', 'In stock', 'In stock', 'Out of stock', 'Backorder']),
                             'input': rng.choice(connectors), 'refurbished': rng.random() < .25})
        cables = []
        for number in sorted(rng.sample(range(10, 99), 7)):
            left = rng.choice(['USB-C', 'USB-C', 'USB-C', 'USB-A'])
            cables.append({'id': f'C-{number}', 'ends': f'{left} to {rng.choice(connectors)}',
                           'price': rng.randrange(8, 40), 'stock': rng.choice(['In stock', 'In stock', 'Out of stock'])})
        rating, budget = rng.choice([4.0, 4.2, 4.4]), rng.randrange(300, 400, 10)
        coupons = [{'code': 'SAVE10', 'kind': 'percent', 'value': 10, 'minimum': rng.randrange(150, 260, 10)},
                   {'code': 'TAKE25', 'kind': 'fixed', 'value': 25, 'minimum': rng.randrange(200, 320, 10)},
                   {'code': 'CABLE' + str(rng.choice([6, 8, 9])), 'kind': 'cable', 'value': 0, 'minimum': 0},
                   {'code': 'NEWMON20', 'kind': 'monitor', 'value': 20, 'minimum': rng.randrange(240, 300, 10)}]
        coupons[2]['value'] = int(coupons[2]['code'][5:])
        rng.shuffle(coupons)
        data = {'family': 'shop', 'title': 'Northwind hardware store', 'monitors': monitors, 'cables': cables,
                'coupons': coupons, 'rating': rating, 'budget': budget, 'laptop_port': 'USB-C'}
        from .ui2_oracle import shop_answer, shop_discount
        answer = shop_answer(data)
        if answer is None:
            continue
        valid = [m for m in monitors if m['stock'] == 'In stock' and m['rating'] >= rating and m['price'] <= budget]
        cheapest_any = min(monitors, key=lambda m: (m['price'], m['id']))
        eligible = [c for c in coupons if shop_discount(data, c, answer['monitor'], answer['cable']) > 0]
        discounts = sorted((shop_discount(data, c, answer['monitor'], answer['cable']) for c in eligible), reverse=True)
        wrong_cable = [c for c in cables if c['price'] < next(x['price'] for x in cables if x['id'] == answer['cable'])]
        if (len(valid) >= 2 and cheapest_any['id'] != answer['monitor'] and len(eligible) >= 2
                and discounts[0] > discounts[1] and eligible[0]['code'] != answer['coupon'] and wrong_cable):
            break
    goal = (f'Buy one monitor and one cable for a laptop whose only video port is USB-C. The monitor must be "In stock", '
            f'rated at least {rating} and priced at most ${budget}; among those choose the cheapest (ties: lowest '
            'product ID). The cable must be "In stock" and connect USB-C to that monitor\'s video input, which is shown on '
            'the monitor\'s detail page; choose the cheapest such cable (ties: lowest ID). Read the Promotions page and apply '
            'the one coupon that gives this cart the largest discount among the coupons whose conditions it meets. '
            'Check out with Standard shipping and place exactly one order containing only these two items.')
    return data, goal


def calendar(seed):
    rng = random.Random(f'ui2-calendar-{seed}')
    titles = ['Budget sync', 'Launch review', 'Vendor call', 'Hiring panel', 'Roadmap check', 'Risk review']
    while True:
        people = []
        for index, name in enumerate(PEOPLE[:5]):
            busy = []
            for day in DAYS:
                for _ in range(rng.randrange(1, 4)):
                    start = rng.randrange(18, 32) * 30
                    busy.append({'day': day, 'start': clock(start), 'end': clock(start + rng.choice([30, 60, 90])),
                                 'what': rng.choice(['Focus time', 'Interview', '1:1', 'Standup', 'Training', 'Review'])})
            busy.sort(key=lambda b: (b['day'], b['start']))
            people.append({'id': f'p{index + 1}', 'name': name, 'busy': busy})
        rooms = []
        for index, (name, seats) in enumerate(zip(['Cedar', 'Maple', 'Oak', 'Pine', 'Elm'], rng.sample([2, 4, 5, 6, 8], 5), strict=True)):
            bookings = []
            for day in DAYS:
                for _ in range(rng.randrange(1, 4)):
                    start = rng.randrange(18, 32) * 30
                    bookings.append({'day': day, 'start': clock(start), 'end': clock(start + rng.choice([30, 60, 120]))})
            bookings.sort(key=lambda b: (b['day'], b['start']))
            rooms.append({'id': f'R{index + 1}', 'name': name, 'seats': seats,
                          'projector': rng.random() < .6, 'bookings': bookings})
        attendees = sorted(rng.sample(range(5), 3))
        data = {'family': 'calendar', 'title': 'Northwind room booking', 'people': people, 'rooms': rooms,
                'attendees': [people[i]['id'] for i in attendees], 'duration': rng.choice([60, 90]),
                'meeting': rng.choice(titles), 'days': list(DAYS)}
        from .ui2_oracle import calendar_answer
        answer = calendar_answer(data)
        if answer is None:
            continue
        variants = [calendar_answer(data, ignore_rooms=True), calendar_answer(data, touching_conflicts=True),
                    calendar_answer(data, largest_room=True), calendar_answer(data, ignore_person=0)]
        if (answer['start'] != '09:00' and all(v != answer for v in variants)
                and sum(r['projector'] and r['seats'] >= 3 for r in rooms) >= 2):
            break
    names = ', '.join(people[i]['name'] for i in attendees)
    goal = (f'Book a {data["duration"]}-minute meeting titled "{data["meeting"]}" for {names}. It may be on Monday '
            f'{DAYS[0]} or Tuesday {DAYS[1]}, must start on the hour or half hour no earlier than 09:00 and end by 17:00. '
            'It must not overlap any attendee\'s busy block (shown on each person\'s page) or the room\'s existing bookings '
            '(shown on each room\'s page); a meeting may start exactly when a block ends or end exactly when one starts. '
            'The room needs at least 3 seats and a projector. Choose the earliest feasible start (any Monday time is '
            'earlier than Tuesday); if several rooms fit that start, choose the one with the fewest seats, then the lowest '
            'room ID. Use the New booking form: enter the exact title, choose day, start, duration and room, tick exactly '
            'the three attendees, and submit. Create exactly one booking.')
    return data, goal


def tickets(seed):
    rng = random.Random(f'ui2-tickets-{seed}')
    product = rng.choice(PRODUCTS)
    shapes = ['qualify', 'qualify', 'closed-outage', 'older-outage', 'plain', rng.choice(['qualify', 'pending-outage'])]
    rng.shuffle(shapes)
    ids = sorted(rng.sample(range(100, 999), 12))
    owners = [product] * 6 + [rng.choice([p for p in PRODUCTS if p != product]) for _ in range(6)]
    rng.shuffle(owners)
    shape_iter = iter(shapes)
    while True:
        oncall = [{'date': date, 'product': p, 'engineer': e} for date in ('2026-12-07', '2026-12-08', '2026-12-09')
                  for p, e in zip(PRODUCTS, rng.sample(ENGINEERS, 3), strict=True)]
        rota = [o['engineer'] for o in oncall if o['product'] == product]
        if len(set(rota)) == 3:
            break
    texts = {'outage': ['Service is down for every user', 'Complete outage in the EU region', 'Login page returns 503 for all'],
             'bug': ['Export button misaligned', 'Report total off by one', 'Wrong timezone in emails'],
             'question': ['How do I add a seat?', 'Where is the audit log?', 'Can we change the invoice email?'],
             'resolved': ['Service restored after restart', 'Customer confirms it works again', 'Fix deployed and verified']}
    records = []
    for number, owner in zip(ids, owners, strict=True):
        shape = next(shape_iter) if owner == product else rng.choice(['qualify', 'plain', 'older-outage', 'closed-outage'])
        status = {'closed-outage': 'Closed', 'pending-outage': 'Pending'}.get(shape, rng.choice(['Open', 'Open', 'Pending']))
        tags = {'qualify': [rng.choice(['question', 'bug']), 'outage'], 'closed-outage': ['bug', 'outage'],
                'older-outage': ['outage', 'resolved'], 'plain': ['question', 'bug'],
                'pending-outage': ['question', 'outage']}[shape]
        history = [{'time': f'12-0{6 + i} {rng.randrange(8, 18):02d}:{rng.choice(["05", "20", "40"])}',
                    'sender': rng.choice(['Customer', 'Support']), 'tag': tag, 'text': rng.choice(texts[tag])}
                   for i, tag in enumerate(tags)]
        records.append({'id': f'T-{number}', 'product': owner, 'subject': rng.choice(
            ['Dashboard issue', 'Access problem', 'Billing question', 'Sync failure', 'Alert storm', 'Slow pages']),
            'status': status, 'priority': rng.choice(['P2', 'P3', 'P4']),
            'assignee': rng.choice(['Unassigned', 'Unassigned'] + ENGINEERS[:3]), 'history': history})
    goal = (f'Today is 2026-12-08. Triage product {product} in the support queue. A ticket qualifies when its product is '
            f'{product}, its status is Open or Pending, and its most recent message (the last row of its history) has the '
            f'tag outage. Set every qualifying ticket to priority P1 and assign it to today\'s on-call engineer for {product} '
            '(see the On-call page). Do not change any status. Every other ticket must stay exactly as it is. '
            'Save each edited ticket with its Save button.')
    return {'family': 'tickets', 'title': 'Northwind support', 'product': product, 'records': records,
            'oncall': oncall, 'today': '2026-12-08', 'page_size': 6, 'engineers': ENGINEERS}, goal


# ---------------------------------------------------------------- desktop data and layout
ROW = 52
TOP = 140


def tab_bar(labels):
    return [{'id': f'tab-{i}', 'label': label, 'x': 30 + i * 260, 'y': 65, 'w': 240, 'h': 52}
            for i, label in enumerate(labels)]


def table(tab, wid, columns, rows, y=TOP + 10, visible=8, check=False):
    return {'kind': 'table', 'tab': tab, 'id': wid, 'x': 30, 'y': y, 'row_h': ROW, 'visible': visible,
            'columns': columns, 'rows': rows, 'check': check}


def entry(tab, wid, label, value, y, w=520):
    return {'kind': 'entry', 'tab': tab, 'id': wid, 'label': label, 'value': value, 'x': 40, 'y': y,
            'label_w': 230, 'w': w, 'h': 48}


def choice(kind, tab, wid, label, options, value, y):
    return {'kind': kind, 'tab': tab, 'id': wid, 'label': label, 'options': options, 'value': value,
            'x': 40, 'y': y, 'label_w': 230, 'option_w': 230, 'h': 48}


def button(tab, wid, label, action, y):
    return {'kind': 'button', 'tab': tab, 'id': wid, 'label': label, 'action': action, 'x': 40, 'y': y, 'w': 320, 'h': 58}


def text(tab, wid, body, h=560):
    return {'kind': 'text', 'tab': tab, 'id': wid, 'text': body, 'x': 30, 'y': TOP + 10, 'w': 1500, 'h': h}


def release(seed):
    rng = random.Random(f'ui2-release-{seed}')
    while True:
        names = rng.sample(['alpha', 'beta', 'gamma', 'delta', 'epsilon', 'zeta', 'theta'], 5)
        files = []
        for name in names:
            day = rng.randrange(1, 9)
            for rev in range(1, rng.randrange(2, 5)):
                day += rng.randrange(1, 4)
                files.append({'name': f'{name}-r{rev}.txt', 'doc': name, 'rev': rev,
                              'state': rng.choice(['approved', 'approved', 'draft', 'rejected']),
                              'updated': f'2026-11-{day:02d}'})
        files.sort(key=lambda f: (f['doc'], f['rev']))
        approved = [f for f in files if f['state'] == 'approved']
        drafts = [f for f in files if f['state'] == 'draft']
        if len(files) < 11 or len(files) > 15 or len(approved) < 3 or not drafts:
            continue
        withdrawn = rng.choice(approved)
        promoted = rng.choice(drafts)
        notes = [{'kind': 'withdraw', 'file': withdrawn['name']}, {'kind': 'approve', 'file': promoted['name']}]
        data = {'family': 'release', 'files': files, 'notes': notes}
        from .ui2_oracle import release_answer
        answer = release_answer(data)
        below = {f['name'] for f in files[8:]}
        plain = release_answer(data, ignore_notes=True)
        if answer and below & set(answer) and plain != answer and len(answer) >= 3:
            break
    lines = ['Review notes (newest last)', '',
             '2026-11-18  Release manager: only approved revisions may ship.',
             f'2026-11-21  Security review: the approval of {withdrawn["name"]} is withdrawn; treat it as not approved.',
             f'2026-11-22  QA lead: {promoted["name"]} passed review and is now approved, although the file list still says draft.',
             '2026-11-23  Release manager: publish one file per document; skip documents with nothing approved.']
    data['note_text'] = '\n'.join(lines)
    widgets = [table('files', 'files', [('File', 330), ('Revision', 160), ('State', 200), ('Updated', 220)],
                     [[f['name'], str(f['rev']), f['state'], f['updated']] for f in files], check=True),
               button('files', 'publish', 'Publish selection', 'publish', TOP + 10 + ROW * 9 + 20),
               {'kind': 'status', 'tab': 'files', 'id': 'status', 'x': 400, 'y': TOP + 10 + ROW * 9 + 34},
               text('notes', 'notes', data['note_text'], h=360)]
    goal = ('In the Release desktop application, tick exactly one file per document in the Files tab: the highest '
            'revision of that document that is approved, after applying the Review notes tab (a withdrawn approval no '
            'longer counts; a note can also approve a revision). Documents with no approved revision get no file. The file '
            'list scrolls. Then click Publish selection. The last publish counts and the ticks must still match it.')
    spec = {'title': 'Release manager', 'tabs': tab_bar(['Files', 'Review notes']), 'tab_ids': ['files', 'notes'],
            'widgets': widgets}
    return data, spec, goal


def ledger(seed):
    rng = random.Random(f'ui2-ledger-{seed}')
    accounts = ['Ash', 'Birch', 'Cedar', 'Dune']
    while True:
        opening = {a: rng.randrange(20, 160, 5) for a in accounts}
        rows = []
        numbers = rng.sample(range(10, 99), 14)
        for i in range(13):
            src, dst = rng.sample(accounts, 2)
            rows.append({'id': f'T{numbers[i]}', 'from': src, 'to': dst, 'amount': rng.randrange(10, 120, 5), 'note': ''})
        dup = rng.randrange(2, 9)
        rows.insert(rng.randrange(dup + 1, 13), dict(rows[dup]))
        target = rng.randrange(0, 6)
        reversal = {'id': f'T{numbers[13]}', 'from': rows[target]['to'], 'to': rows[target]['from'],
                    'amount': rows[target]['amount'], 'note': f'reversal of {rows[target]["id"]}'}
        rows.insert(rng.randrange(target + 2, len(rows) + 1), reversal)
        data = {'family': 'ledger', 'accounts': accounts, 'opening': opening, 'rows': rows}
        from .ui2_oracle import ledger_answer
        answer = ledger_answer(data)
        wrong = [ledger_answer(data, apply_duplicates=True), ledger_answer(data, ignore_funds=True),
                 ledger_answer(data, visible_only=8)]
        rejected = ledger_answer(data, count_rejections=True)
        if all(w != answer for w in wrong) and 1 <= rejected <= 3:
            break
    rules = ['Opening balances: ' + ', '.join(f'{a} {opening[a]}' for a in accounts), '',
             'Process the transfers from top to bottom, one at a time.',
             'A row whose ID already appeared above it is a duplicate: ignore it.',
             'If the sender\'s current balance is lower than the amount, reject the row: nothing changes.',
             'A row noted "reversal of T.." is an ordinary transfer (same funds rule), except that it is ignored when the',
             'transfer it reverses was rejected or never appeared above it.',
             'Balances are whole numbers and never negative.']
    data['rules_text'] = '\n'.join(rules)
    widgets = [table('transfers', 'transfers', [('ID', 140), ('From', 180), ('To', 180), ('Amount', 160), ('Note', 300)],
                     [[r['id'], r['from'], r['to'], str(r['amount']), r['note']] for r in rows]),
               text('rules', 'rules', data['rules_text'], h=360)]
    widgets += [entry('close', 'balance-' + a.lower(), a + ' closing', '', TOP + 30 + i * 80) for i, a in enumerate(accounts)]
    widgets += [button('close', 'post', 'Post balances', 'post', TOP + 30 + len(accounts) * 80 + 20),
                {'kind': 'status', 'tab': 'close', 'id': 'status', 'x': 400, 'y': TOP + 44 + len(accounts) * 80 + 20}]
    goal = ('In the Ledger desktop application, compute each account\'s closing balance by replaying the Transfers tab '
            'under the Rules tab (the transfer list scrolls). Enter each closing balance as a whole number without '
            'separators in the Close books tab and click Post balances. The last post counts and the fields must still '
            'match it.')
    spec = {'title': 'Ledger', 'tabs': tab_bar(['Transfers', 'Rules', 'Close books']),
            'tab_ids': ['transfers', 'rules', 'close'], 'widgets': widgets}
    return data, spec, goal


def memo(seed):
    rng = random.Random(f'ui2-memo-{seed}')
    lists = ['Engineering', 'Sales', 'Legal', 'Support']
    levels = ['Public', 'Internal', 'Confidential']
    while True:
        initial = {'title': rng.choice(['Q4 vendor plan', 'Data retention memo', 'Pilot rollout notes']),
                   'owner': rng.choice(PEOPLE), 'due': f'2026-12-{rng.randrange(10, 20)}', 'reviewer': rng.choice(ENGINEERS),
                   'classification': rng.choice(levels[:2]), 'distribution': sorted(rng.sample(lists, 2), key=lists.index)}
        options = {'title': ['Q4 vendor plan v2', 'Retention policy update', 'Rollout plan (final)', 'Vendor shortlist'],
                   'owner': PEOPLE, 'due': [f'2026-12-{d}' for d in range(14, 28)], 'reviewer': ENGINEERS,
                   'classification': levels}
        requests = []
        for number in range(1, rng.randrange(7, 9)):
            field = rng.choice(['title', 'owner', 'due', 'reviewer', 'classification', 'distribution', 'distribution'])
            if field == 'distribution':
                group = rng.choice(lists)
                change = ('add ' if group not in initial['distribution'] or rng.random() < .3 else 'remove ') + group
            else:
                change = rng.choice([o for o in options[field] if o != initial[field]])
            requests.append({'number': number, 'field': field, 'change': change,
                             'status': rng.choice(['Approved', 'Approved', 'Rejected', 'Pending']),
                             'by': rng.choice(PEOPLE)})
        data = {'family': 'memo', 'initial': initial, 'requests': requests, 'lists': lists, 'levels': levels}
        from .ui2_oracle import memo_answer
        answer = memo_answer(data)
        wrong = [memo_answer(data, include_pending=True), memo_answer(data, first_wins=True)]
        text_changes = sum(answer[k] != initial[k] for k in ('title', 'owner', 'due', 'reviewer'))
        if (all(w != answer for w in wrong) and text_changes >= 2 and answer['distribution'] != initial['distribution']
                and answer != initial):
            break
    labels = {'title': 'Title', 'owner': 'Owner', 'due': 'Due date', 'reviewer': 'Reviewer'}
    widgets = [table('requests', 'requests', [('#', 70), ('Field', 200), ('Requested change', 420), ('Status', 180), ('By', 200)],
                     [[str(r['number']), r['field'], r['change'], r['status'], r['by']] for r in requests])]
    widgets += [entry('document', k, v, initial[k], TOP + 20 + i * 76) for i, (k, v) in enumerate(labels.items())]
    widgets += [choice('radio', 'document', 'classification', 'Classification', levels, initial['classification'], TOP + 20 + 4 * 76),
                choice('checks', 'document', 'distribution', 'Distribution', lists, initial['distribution'], TOP + 20 + 5 * 76),
                button('document', 'save', 'Save document', 'save', TOP + 20 + 6 * 76 + 10),
                {'kind': 'status', 'tab': 'document', 'id': 'status', 'x': 400, 'y': TOP + 34 + 6 * 76 + 10}]
    goal = ('In the Document desktop application, apply the Change requests tab to the Document properties tab. Apply '
            'only Approved requests, in request-number order; a later approved request for the same field overrides an '
            'earlier one, and distribution requests add or remove one list. Ignore Rejected and Pending requests and keep '
            'every other value as it is. Replace field text completely (no leftover old text). Then click Save document. '
            'The last save counts and the fields must still match it.')
    spec = {'title': 'Document properties', 'tabs': tab_bar(['Change requests', 'Document properties']),
            'tab_ids': ['requests', 'document'], 'widgets': widgets}
    return data, spec, goal


def export(seed):
    rng = random.Random(f'ui2-export-{seed}')
    regions = ['North', 'South', 'East', 'West']
    products = ['Bolts', 'Cable', 'Drill', 'Gloves', 'Ladder', 'Paint', 'Rope', 'Tape']
    rows = [{'region': rng.choice(regions), 'product': rng.choice(products), 'units': rng.randrange(2, 40),
             'price': rng.randrange(3, 60)} for _ in range(rng.randrange(11, 14))]
    region = rng.choice(regions)
    while sum(r['region'] == region for r in rows) < 3 or sum(r['region'] == region for r in rows[8:]) < 1:
        rows[rng.randrange(len(rows))]['region'] = region
    columns = ['Region', 'Product', 'Units', 'Unit price', 'Revenue']
    wanted = sorted(rng.sample(['Product', 'Units', 'Unit price', 'Revenue'], 3), key=columns.index)
    if 'Revenue' not in wanted:
        wanted = sorted(wanted[:2] + ['Revenue'], key=columns.index)
    initial_columns = sorted(rng.sample(columns, 3), key=columns.index)
    filename = f'{region.lower()}-{rng.choice(["q4", "dec", "week49"])}-{rng.randrange(10, 99)}'
    data = {'family': 'export', 'rows': rows, 'region': region, 'columns': wanted, 'filename': filename,
            'all_columns': columns, 'regions': ['All'] + regions,
            'initial': {'region': 'All', 'columns': initial_columns, 'total': ['Include total row'] if rng.random() < .5 else [],
                        'formats': ['CSV'], 'filename': 'report', 'checked': ''}}
    widgets = [table('sales', 'sales', [('Region', 200), ('Product', 220), ('Units', 160), ('Unit price', 180)],
                     [[r['region'], r['product'], str(r['units']), str(r['price'])] for r in rows]),
               choice('radio', 'export', 'region', 'Region', data['regions'], 'All', TOP + 20),
               {**choice('checks', 'export', 'columns', 'Columns', columns, initial_columns, TOP + 96), 'option_w': 210},
               choice('checks', 'export', 'total', 'Totals', ['Include total row'], data['initial']['total'], TOP + 172),
               choice('checks', 'export', 'formats', 'Formats', ['CSV', 'Text'], ['CSV'], TOP + 248),
               entry('export', 'filename', 'File name', 'report', TOP + 324),
               entry('export', 'checked', 'Checked total', '', TOP + 400),
               button('export', 'export', 'Export', 'export', TOP + 486),
               {'kind': 'status', 'tab': 'export', 'id': 'status', 'x': 400, 'y': TOP + 500}]
    goal = (f'In the Reports desktop application, export only the {region} rows with exactly the columns '
            f'{", ".join(wanted)} (no other column), include the total row, and produce both CSV and Text formats with '
            f'file name {filename} (no extension; the application adds it). Before exporting, type the {region} total '
            'revenue (sum of units times unit price over its rows, a whole number) into Checked total. Revenue is computed '
            'by the application. The sales table scrolls. Then click Export. The last export counts and the options must '
            'still match it.')
    spec = {'title': 'Reports', 'tabs': tab_bar(['Sales', 'Export']), 'tab_ids': ['sales', 'export'],
            'widgets': widgets}
    return data, spec, goal


BROWSER = {'invoices': invoices, 'shop': shop, 'calendar': calendar, 'tickets': tickets}
DESKTOP = {'release': release, 'ledger': ledger, 'memo': memo, 'export': export}


def task_id(domain, family, seed):
    return f'{"b2" if domain == "browser" else "d2"}-{family}-{seed}'


def build():
    from . import ui2_oracle
    tasks = {}
    for family, make in BROWSER.items():
        for seed in SEEDS:
            data, goal = make(seed)
            name = task_id('browser', family, seed)
            spec = {'suite': VERSION, 'family': family, 'instance': name, 'data': data}
            tasks[name] = Task(name, 'browser', goal + COMMON, initial=spec,
                               expected=ui2_oracle.expected(spec), suite=VERSION)
            twin = 'b2v-' + name.removeprefix('b2-')
            tasks[twin] = Task(twin, 'browser', goal + COMMON + BROWSER_VISUAL + DESKTOP_MEMORY,
                               initial={**spec, 'instance': twin, 'modality': 'browser-visual'},
                               expected=ui2_oracle.expected(spec), suite=VISUAL_VERSION)
    for family, make in DESKTOP.items():
        for seed in SEEDS:
            data, layout, goal = make(seed)
            name = task_id('desktop', family, seed)
            spec = {'suite': VERSION, 'family': family, 'instance': name, 'data': data, 'layout': layout}
            tasks[name] = Task(name, 'desktop', goal + COMMON + DESKTOP_MEMORY, initial=spec,
                               expected=ui2_oracle.expected(spec), suite=VERSION)
    return tasks


def register():
    TASKS.update(build())


def measurement_ids(domain=None):
    return tuple(t.id for t in TASKS.values() if t.suite == VERSION and not t.id.endswith('-cal')
                 and (domain is None or t.domain == domain))


def visual_ids(calibration=False):
    return tuple(t.id for t in TASKS.values() if t.suite == VISUAL_VERSION and t.id.endswith('-cal') == calibration)


def calibration_ids(domain=None):
    return tuple(t.id for t in TASKS.values() if t.suite == VERSION and t.id.endswith('-cal')
                 and (domain is None or t.domain == domain))


register()
