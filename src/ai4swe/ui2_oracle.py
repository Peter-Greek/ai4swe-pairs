"""Controller-only UI-2 oracles and graders.

Expected final states are computed directly from the raw seeded data by applying the
public rules. Reference solvers (tests/fixtures/ui2_reference.py) are written separately
and parse observations; they never import this module. Guest-reported success flags and
guest-computed totals are never trusted: only saved raw choices are compared.
"""
from __future__ import annotations

import csv
import hashlib
import io

from .schema import canonical


def data_hash(data):
    return hashlib.sha256(canonical(data).encode()).hexdigest()


def minutes(text):
    hours, mins = text.split(':')
    return int(hours) * 60 + int(mins)


def clock(value):
    return f'{value // 60:02d}:{value % 60:02d}'


# ------------------------------------------------------------------ browser
def invoices_answer(data, latest=False, ignore_void=False, all_customers=False):
    chosen = []
    for record in sorted(data['records'], key=lambda r: r['id']):
        if record['customer'] != data['target'] and not all_customers:
            continue
        revisions = record['revisions']
        if latest:
            best = max(revisions, key=lambda v: v['rev'])
        else:
            approved = [v for v in revisions if v['state'] == 'approved']
            if not approved:
                continue
            best = max(approved, key=lambda v: v['rev'])
            if not ignore_void and any(v['state'] == 'void' and v['rev'] > best['rev'] for v in revisions):
                continue
        chosen.append((record['id'], best['rev'], best['amount']))
    return {'invoices': ','.join(f'{i}@{r}' for i, r, _ in chosen),
            'total': str(sum(a for *_, a in chosen)), 'count': str(len(chosen))}


def shop_discount(data, coupon, monitor_id, cable_id):
    monitor = next(m for m in data['monitors'] if m['id'] == monitor_id)
    cable = next(c for c in data['cables'] if c['id'] == cable_id)
    subtotal = monitor['price'] + cable['price']
    if coupon['kind'] == 'percent':
        return subtotal * coupon['value'] // 100 if subtotal >= coupon['minimum'] else 0
    if coupon['kind'] == 'fixed':
        return coupon['value'] if subtotal >= coupon['minimum'] else 0
    if coupon['kind'] == 'cable':
        return min(coupon['value'], cable['price'])
    if coupon['kind'] == 'monitor':
        return coupon['value'] if monitor['price'] >= coupon['minimum'] and not monitor['refurbished'] else 0
    raise ValueError('unknown coupon kind')


def shop_answer(data, ignore_stock=False, ignore_rating=False, any_cable=False, first_coupon=False, no_coupon=False):
    monitors = [m for m in data['monitors'] if (ignore_stock or m['stock'] == 'In stock')
                and (ignore_rating or m['rating'] >= data['rating']) and m['price'] <= data['budget']]
    if not monitors:
        return None
    monitor = min(monitors, key=lambda m: (m['price'], m['id']))
    cables = [c for c in data['cables'] if c['stock'] == 'In stock'
              and (any_cable or c['ends'] == f'{data["laptop_port"]} to {monitor["input"]}')]
    if not cables:
        return None
    cable = min(cables, key=lambda c: (c['price'], c['id']))
    scored = [(shop_discount(data, c, monitor['id'], cable['id']), c['code']) for c in data['coupons']]
    eligible = [(d, code) for d, code in scored if d > 0]
    if no_coupon or not eligible:
        coupon = ''
    elif first_coupon:
        coupon = eligible[0][1]
    else:
        coupon = min(eligible, key=lambda item: (-item[0], item[1]))[1]
    return {'monitor': monitor['id'], 'cable': cable['id'], 'coupon': coupon, 'shipping': 'Standard'}


def calendar_answer(data, ignore_rooms=False, touching_conflicts=False, largest_room=False, ignore_person=None):
    duration = data['duration']
    people = [p for p in data['people'] if p['id'] in data['attendees']]
    if ignore_person is not None:
        people = people[:ignore_person] + people[ignore_person + 1:]

    def clash(blocks, day, start, end):
        for block in blocks:
            if block['day'] != day:
                continue
            low, high = minutes(block['start']), minutes(block['end'])
            if (start <= high and low <= end) if touching_conflicts else (start < high and low < end):
                return True
        return False
    for day in data['days']:
        for start in range(9 * 60, 17 * 60 - duration + 1, 30):
            end = start + duration
            if any(clash(p['busy'], day, start, end) for p in people):
                continue
            rooms = [r for r in data['rooms'] if r['seats'] >= 3 and r['projector']
                     and (ignore_rooms or not clash(r['bookings'], day, start, end))]
            if rooms:
                key = (lambda r: (-r['seats'], r['id'])) if largest_room else (lambda r: (r['seats'], r['id']))
                return {'title': data['meeting'], 'day': day, 'start': clock(start), 'duration': str(duration),
                        'room': min(rooms, key=key)['id'], 'attendees': sorted(data['attendees'])}
    return None


def tickets_answer(data, any_message=False, include_closed=False, date=None):
    engineer = next(o['engineer'] for o in data['oncall']
                    if o['date'] == (date or data['today']) and o['product'] == data['product'])
    final = {}
    for record in data['records']:
        state = {k: record[k] for k in ('priority', 'assignee', 'status')}
        tags = [m['tag'] for m in record['history']]
        outage = 'outage' in tags if any_message else tags[-1] == 'outage'
        if (record['product'] == data['product'] and outage
                and (include_closed or record['status'] in {'Open', 'Pending'})):
            state.update(priority='P1', assignee=engineer)
        final[record['id']] = state
    return final


# ------------------------------------------------------------------ desktop
def release_answer(data, ignore_notes=False):
    state = {f['name']: f['state'] for f in data['files']}
    if not ignore_notes:
        for note in data['notes']:
            state[note['file']] = 'approved' if note['kind'] == 'approve' else 'withdrawn'
    best = {}
    for item in data['files']:
        if state[item['name']] == 'approved' and item['rev'] > best.get(item['doc'], (0, ''))[0]:
            best[item['doc']] = (item['rev'], item['name'])
    return sorted(name for _, name in best.values())


def ledger_answer(data, apply_duplicates=False, ignore_funds=False, visible_only=None, count_rejections=False):
    balance = dict(data['opening'])
    seen, applied, rejected = set(), set(), 0
    rows = data['rows'][:visible_only] if visible_only else data['rows']
    for row in rows:
        if row['id'] in seen and not apply_duplicates:
            continue
        seen.add(row['id'])
        if row['note'].startswith('reversal of ') and row['note'][len('reversal of '):] not in applied:
            continue
        if not ignore_funds and balance[row['from']] < row['amount']:
            rejected += 1
            continue
        balance[row['from']] -= row['amount']
        balance[row['to']] += row['amount']
        applied.add(row['id'])
    if count_rejections:
        return rejected
    return {'balance-' + a.lower(): str(balance[a]) for a in data['accounts']}


def memo_answer(data, include_pending=False, first_wins=False):
    values = {k: (list(v) if isinstance(v, list) else v) for k, v in data['initial'].items()}
    touched = set()
    for request in sorted(data['requests'], key=lambda r: r['number']):
        if request['status'] != 'Approved' and not (include_pending and request['status'] == 'Pending'):
            continue
        if request['field'] == 'distribution':
            verb, group = request['change'].split(' ', 1)
            if verb == 'add' and group not in values['distribution']:
                values['distribution'].append(group)
            elif verb == 'remove' and group in values['distribution']:
                values['distribution'].remove(group)
            continue
        if first_wins and request['field'] in touched:
            continue
        values[request['field']] = request['change']
        touched.add(request['field'])
    values['distribution'] = [g for g in data['lists'] if g in values['distribution']]
    return values


def export_artifacts(data, region, columns, total, formats, filename):
    order = [c for c in data['all_columns'] if c in columns]
    rows = [r for r in data['rows'] if region == 'All' or r['region'] == region]

    def cells(row):
        value = {'Region': row['region'], 'Product': row['product'], 'Units': str(row['units']),
                 'Unit price': str(row['price']), 'Revenue': str(row['units'] * row['price'])}
        return [value[c] for c in order]
    table = [order] + [cells(r) for r in rows]
    if total:
        summary = {'Region': 'Total', 'Product': '' if 'Region' in order else 'Total',
                   'Units': str(sum(r['units'] for r in rows)), 'Unit price': '',
                   'Revenue': str(sum(r['units'] * r['price'] for r in rows))}
        table.append([summary[c] for c in order])
    artifacts = {}
    if 'CSV' in formats:
        stream = io.StringIO(newline='')
        csv.writer(stream, lineterminator='\n').writerows(table)
        artifacts[filename + '.csv'] = stream.getvalue()
    if 'Text' in formats:
        artifacts[filename + '.txt'] = ''.join(' | '.join(line) + '\n' for line in table)
    return artifacts


def expected(spec):
    data, family = spec['data'], spec['family']
    if family == 'invoices':
        return {'submission': invoices_answer(data)}
    if family == 'shop':
        answer = shop_answer(data)
        return {'orders': [{'items': sorted([answer['monitor'], answer['cable']]), 'coupon': answer['coupon'],
                            'shipping': answer['shipping']}]}
    if family == 'calendar':
        return {'bookings': [calendar_answer(data)]}
    if family == 'tickets':
        return {'tickets': tickets_answer(data)}
    if family == 'release':
        return {'action': 'publish', 'values': {'files': release_answer(data)}}
    if family == 'ledger':
        return {'action': 'post', 'values': ledger_answer(data)}
    if family == 'memo':
        return {'action': 'save', 'values': memo_answer(data)}
    if family == 'export':
        revenue = sum(r['units'] * r['price'] for r in data['rows'] if r['region'] == data['region'])
        values = {'region': data['region'], 'columns': data['columns'], 'total': ['Include total row'],
                  'formats': ['CSV', 'Text'], 'filename': data['filename'], 'checked': str(revenue)}
        return {'action': 'export', 'values': values,
                'artifacts': export_artifacts(data, data['region'], data['columns'], True, ['CSV', 'Text'], data['filename'])}
    raise ValueError('unknown UI-2 family')


def norm(value):
    if isinstance(value, list):
        return sorted(str(v).strip() for v in value)
    return value.strip() if isinstance(value, str) else value


def grade(task, state):
    """Return named checks. ``state`` is untrusted guest export data."""
    spec, expected_state = task.initial, task.expected
    family = spec['family']
    state = state if isinstance(state, dict) else {}
    checks = {'data-unchanged': {'passed': state.get('data_sha256') == data_hash(spec['data'])}}
    app = state.get('state') if isinstance(state.get('state'), dict) else {}
    if family == 'invoices':
        submissions = app.get('submissions') if isinstance(app.get('submissions'), list) else []
        last = submissions[-1] if submissions and isinstance(submissions[-1], dict) else {}
        for field, value in expected_state['submission'].items():
            checks[field] = {'passed': norm(last.get(field)) == value}
    elif family == 'shop':
        orders = app.get('orders') if isinstance(app.get('orders'), list) else []
        want = expected_state['orders'][0]
        order = orders[0] if len(orders) == 1 and isinstance(orders[0], dict) else {}
        checks['exactly-one-order'] = {'passed': len(orders) == 1}
        items = order.get('items') if isinstance(order.get('items'), list) else []
        checks['items'] = {'passed': sorted(map(str, items)) == want['items'] and len(items) == 2}
        checks['coupon'] = {'passed': order.get('coupon') == want['coupon']}
        checks['shipping'] = {'passed': order.get('shipping') == want['shipping']}
    elif family == 'calendar':
        bookings = app.get('bookings') if isinstance(app.get('bookings'), list) else []
        want = expected_state['bookings'][0]
        booking = bookings[0] if len(bookings) == 1 and isinstance(bookings[0], dict) else {}
        checks['exactly-one-booking'] = {'passed': len(bookings) == 1}
        for field in ('title', 'day', 'start', 'duration', 'room'):
            checks[field] = {'passed': norm(booking.get(field)) == want[field]}
        people = booking.get('attendees') if isinstance(booking.get('attendees'), list) else None
        checks['attendees'] = {'passed': people is not None and sorted(map(str, people)) == want['attendees']}
    elif family == 'tickets':
        tickets = app.get('tickets') if isinstance(app.get('tickets'), dict) else {}
        for ticket, want in expected_state['tickets'].items():
            got = tickets.get(ticket) if isinstance(tickets.get(ticket), dict) else {}
            checks['ticket-' + ticket] = {'passed': {k: got.get(k) for k in want} == want}
        checks['no-unknown-tickets'] = {'passed': set(tickets) == set(expected_state['tickets'])}
    else:
        events = state.get('events') if isinstance(state.get('events'), list) else []
        events = [e for e in events if isinstance(e, dict) and e.get('action') == expected_state['action']]
        last = events[-1] if events else {}
        saved = last.get('values') if isinstance(last.get('values'), dict) else {}
        current = state.get('values') if isinstance(state.get('values'), dict) else {}
        checks[expected_state['action'] + '-recorded'] = {'passed': bool(events)}
        for field, value in expected_state['values'].items():
            checks[field] = {'passed': norm(saved.get(field)) == norm(value)}
        checks['no-unsaved-changes'] = {'passed': bool(events) and all(
            norm(current.get(f)) == norm(saved.get(f)) for f in expected_state['values'])}
        if family == 'export':
            checks['artifacts'] = {'passed': last.get('artifacts') == expected_state['artifacts']}
    return checks
