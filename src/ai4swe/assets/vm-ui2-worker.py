"""Trusted UI-2 synthetic fixtures. Runs only in a clean, no-egress action VM.

Browser: a server-rendered multi-page site on guest loopback driven by Playwright through
element IDs (browser-semantic) or, in the screenshot-only browser-visual modality, through
pixels and coordinates on the real Chromium window. Desktop: a multi-view native GTK
application driven by pixels and coordinates.
The Site and app-state logic import only the standard library so host tests can exercise it.
"""
import base64
import csv
import hashlib
import hmac
import html
import io
import json
import os
import re
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit
from urllib.request import ProxyHandler, Request, build_opener

ROOT = Path('/run/ai4swe-ui')
WIDTH, HEIGHT = 1920, 1080
KEYS = {'Tab', 'shift+Tab', 'Return', 'BackSpace', 'Delete', 'Home', 'End', 'Left', 'Right', 'Up', 'Down',
        'ctrl+a', 'space', 'Page_Up', 'Page_Down', 'Escape'}
ELEMENT_ID = re.compile(r'[a-z0-9][a-z0-9-]{0,63}')
CSS = ('body{font:19px sans-serif;margin:0;background:#f4f6f9;color:#111}nav{background:#1f3a5f;padding:12px 24px}'
       'nav a{color:white;margin-right:28px;font-weight:bold}main{padding:18px 28px}table{border-collapse:collapse;'
       'background:white;margin:10px 0}td,th{border:1px solid #c5ccd6;padding:6px 14px;text-align:left}'
       'label{display:block;margin:10px 0}input[type=text]{font:19px monospace;width:560px;margin-left:12px}'
       'select{font:19px sans-serif;margin-left:12px}button{font:19px sans-serif;padding:8px 22px;margin:8px 8px 8px 0}'
       '.msg{background:#fff4c2;padding:8px}.inline label{display:inline-block;margin-right:22px}')


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'))


def esc(value):
    return html.escape(str(value), quote=True)


def slug(value):
    return re.sub(r'[^a-z0-9]+', '-', str(value).lower()).strip('-')


def link(href, did, label):
    return f'<a href="{esc(href)}" data-id="{esc(did)}">{esc(label)}</a>'


def button(did, label, name='', value=''):
    extra = f' name="{esc(name)}" value="{esc(value)}"' if name else ''
    return f'<button type="submit" data-id="{esc(did)}"{extra}>{esc(label)}</button>'


def text_input(name, label, value=''):
    return (f'<label>{esc(label)} <input type="text" name="{esc(name)}" data-id="field-{esc(name)}" '
            f'data-label="{esc(label)}" value="{esc(value)}" maxlength="256" autocomplete="off"></label>')


def select(name, label, options, value):
    body = ''.join(f'<option{" selected" if o == value else ""}>{esc(o)}</option>' for o in options)
    return f'<label>{esc(label)} <select name="{esc(name)}" data-id="field-{esc(name)}" data-label="{esc(label)}">{body}</select></label>'


def tick(kind, name, value, did, label, checked=False):
    return (f'<label><input type="{kind}" name="{esc(name)}" value="{esc(value)}" data-id="{esc(did)}" '
            f'data-label="{esc(label)}"{" checked" if checked else ""}> {esc(label)}</label>')


def table(headers, rows):
    head = '<tr>' + ''.join(f'<th>{esc(h)}</th>' for h in headers) + '</tr>'
    return '<table>' + head + ''.join('<tr>' + ''.join(f'<td>{c}</td>' for c in row) + '</tr>' for row in rows) + '</table>'


def para(text, raw=False):
    return f'<p>{text if raw else esc(text)}</p>'


def form(action, body, method='post'):
    return f'<form method="{method}" action="{esc(action)}">{body}</form>'


def first(form_values, key, default=''):
    values = form_values.get(key) or [default]
    value = values[0]
    if not isinstance(value, str) or len(value) > 256 or any(ord(c) < 32 for c in value):
        raise ValueError('Form value outside bounds')
    return value


class Redirect(Exception):
    pass


class Site:
    """Pure-Python state machine for the browser fixture."""
    def __init__(self, spec):
        self.spec, self.family, self.data = spec, spec['family'], spec['data']
        self.message = ''
        if self.family == 'invoices':
            self.state = {'submissions': []}
        elif self.family == 'shop':
            self.state = {'cart': [], 'coupon': '', 'orders': []}
        elif self.family == 'calendar':
            self.state = {'bookings': []}
        elif self.family == 'tickets':
            self.state = {'tickets': {r['id']: {k: r[k] for k in ('priority', 'assignee', 'status')}
                                      for r in self.data['records']}, 'saves': 0}
        else:
            raise ValueError('Unknown UI-2 browser family')

    # -------------------------------------------------- shared rendering
    def nav(self):
        items = {'invoices': [('/', 'Home'), ('/invoices', 'Invoices'), ('/reconcile', 'Reconcile')],
                 'shop': [('/', 'Home'), ('/category/monitors', 'Monitors'), ('/category/cables', 'Cables'),
                          ('/promotions', 'Promotions'), ('/cart', 'Cart')],
                 'calendar': [('/', 'Home'), ('/people', 'People'), ('/rooms', 'Rooms'), ('/book', 'New booking'),
                              ('/bookings', 'Bookings')],
                 'tickets': [('/', 'Home'), ('/tickets', 'Tickets'), ('/oncall', 'On-call')]}[self.family]
        return ''.join(link(href, 'nav-' + slug(label), label) for href, label in items)

    def document(self, path):
        parts = urlsplit(path)
        query = {k: v[0] for k, v in parse_qs(parts.query).items()}
        title, body = self.page(parts.path, query)
        note = f'<p class="msg">{esc(self.message)}</p>' if self.message else ''
        self.message = ''
        return ('<!doctype html><html lang="en"><head><meta charset="utf-8"><title>' + esc(title) + ' - '
                + esc(self.data['title']) + '</title><style>' + CSS + '</style></head><body><nav>' + self.nav()
                + '</nav><main><h1>' + esc(title) + '</h1>' + note + body + '</main></body></html>')

    def page(self, path, query):
        handler = getattr(self, 'get_' + self.family)
        result = handler(path, query)
        if result is None:
            return 'Not found', para('This page does not exist. Use the navigation links.')
        return result

    def post(self, path, form_values):
        """Apply a form submission; return the redirect location."""
        return getattr(self, 'post_' + self.family)(urlsplit(path).path, form_values, path)

    def export(self):
        return {'state': json.loads(json.dumps(self.state)),
                'data_sha256': hashlib.sha256(canonical(self.data).encode()).hexdigest()}

    def pager(self, rows, query, base, size):
        pages = max(1, (len(rows) + size - 1) // size)
        try:
            number = min(max(1, int(query.get('page', '1'))), pages)
        except ValueError:
            number = 1
        extra = {k: v for k, v in query.items() if k != 'page'}
        suffix = ''.join(f'&{k}={quote(v)}' for k, v in sorted(extra.items()))
        links = []
        if number > 1:
            links.append(link(f'{base}?page={number - 1}{suffix}', 'page-prev', 'Previous page'))
        if number < pages:
            links.append(link(f'{base}?page={number + 1}{suffix}', 'page-next', 'Next page'))
        footer = para(f'Page {number} of {pages}. ' + ' '.join(links), raw=True)
        return rows[(number - 1) * size:number * size], footer, number

    def neighbours(self, ids, current, href):
        index = ids.index(current) if current in ids else -1
        out = []
        if index > 0:
            out.append(link(href(ids[index - 1]), 'prev-item', 'Previous: ' + ids[index - 1]))
        if 0 <= index < len(ids) - 1:
            out.append(link(href(ids[index + 1]), 'next-item', 'Next: ' + ids[index + 1]))
        return out

    # -------------------------------------------------- invoices
    def get_invoices(self, path, query):
        data = self.data
        customer = query.get('customer', 'All')
        if customer not in ['All'] + data['customers']:
            customer = 'All'
        rows = [r for r in sorted(data['records'], key=lambda r: r['id']) if customer == 'All' or r['customer'] == customer]
        if path == '/':
            return 'Invoices home', para('Synthetic invoice ledger. Browse invoices, open an invoice for its revision '
                                         'history, and submit results on the Reconcile page.')
        if path == '/invoices':
            shown, footer, number = self.pager(rows, {**query, 'customer': customer}, '/invoices', data['page_size'])
            filt = form('/invoices', select('customer', 'Customer', ['All'] + data['customers'], customer)
                        + button('btn-apply', 'Apply filter'), method='get')
            body = table(['Invoice', 'Customer', 'Revisions', 'Latest revision state'],
                         [[link(f'/invoice/{r["id"]}?customer={quote(customer)}', 'inv-' + slug(r['id'][4:]), r['id']),
                           esc(r['customer']), str(len(r['revisions'])), esc(r['revisions'][-1]['state'])] for r in shown])
            return 'Invoices', filt + para(f'{len(rows)} invoices match the filter.') + body + footer
        if path.startswith('/invoice/'):
            record = next((r for r in data['records'] if r['id'] == path[9:]), None)
            if record is None:
                return None
            ids = [r['id'] for r in rows]
            page = ids.index(record['id']) // data['page_size'] + 1 if record['id'] in ids else 1
            links = [link(f'/invoices?customer={quote(customer)}&page={page}', 'back', 'Back to invoices')]
            links += self.neighbours(ids, record['id'], lambda i: f'/invoice/{i}?customer={quote(customer)}')
            body = para(f'Customer: {record["customer"]}') + table(
                ['Revision', 'Amount ($)', 'State', 'Updated'],
                [[str(v['rev']), str(v['amount']), esc(v['state']), esc(v['updated'])] for v in record['revisions']])
            return 'Invoice ' + record['id'], body + para(' '.join(links), raw=True)
        if path == '/reconcile':
            last = self.state['submissions'][-1] if self.state['submissions'] else {}
            fields = ''.join(text_input(k, k, last.get(k, '')) for k in ('invoices', 'total', 'count'))
            status = para(f'Submissions so far: {len(self.state["submissions"])}.')
            return 'Reconcile', status + form('/reconcile', fields + button('btn-submit', 'Submit reconciliation'))
        return None

    def post_invoices(self, path, values, full):
        if path != '/reconcile':
            raise ValueError('Unknown form')
        self.state['submissions'].append({k: first(values, k) for k in ('invoices', 'total', 'count')})
        self.message = f'Saved submission {len(self.state["submissions"])}.'
        return '/reconcile'

    # -------------------------------------------------- shop
    def product(self, pid):
        return next((p for p in self.data['monitors'] + self.data['cables'] if p['id'] == pid), None)

    def discount(self, code):
        coupon = next((c for c in self.data['coupons'] if c['code'] == code), None)
        items = [self.product(p) for p in self.state['cart']]
        subtotal = sum(p['price'] for p in items)
        if coupon is None:
            return 0
        kind = coupon['kind']
        if kind == 'percent':
            return (subtotal * coupon['value']) // 100 if subtotal >= coupon['minimum'] else 0
        if kind == 'fixed':
            return coupon['value'] if subtotal >= coupon['minimum'] else 0
        cables = [p for p in items if p['id'].startswith('C-')]
        if kind == 'cable':
            return min(coupon['value'], cables[0]['price']) if cables else 0
        new = [p for p in items if p['id'].startswith('M-') and not p['refurbished'] and p['price'] >= coupon['minimum']]
        return coupon['value'] if new else 0

    def get_shop(self, path, query):
        data = self.data
        if path == '/':
            return 'Store home', para('Synthetic hardware store. Browse Monitors and Cables, read Promotions, '
                                      'then use the Cart to check out.')
        if path == '/category/monitors':
            return 'Monitors', table(['Product', 'Name', 'Price ($)', 'Rating', 'Availability'],
                [[link('/product/' + m['id'], 'prod-' + slug(m['id']), m['id']), esc(m['name']), str(m['price']),
                  f'{m["rating"]:.1f}', esc(m['stock'])] for m in data['monitors']])
        if path == '/category/cables':
            return 'Cables', table(['Product', 'Cable', 'Price ($)', 'Availability'],
                [[link('/product/' + c['id'], 'prod-' + slug(c['id']), c['id']), esc(c['ends']), str(c['price']),
                  esc(c['stock'])] for c in data['cables']])
        if path.startswith('/product/'):
            item = self.product(path[9:])
            if item is None:
                return None
            monitor = item['id'].startswith('M-')
            rows = [['Product ID', item['id']], ['Price ($)', str(item['price'])], ['Availability', item['stock']]]
            if monitor:
                rows[1:1] = [['Name', item['name']], ['Rating', f'{item["rating"]:.1f}']]
                rows += [['Video input', item['input']], ['Condition', 'Refurbished' if item['refurbished'] else 'New']]
            else:
                rows.insert(1, ['Connects', item['ends']])
            back = link('/category/' + ('monitors' if monitor else 'cables'), 'back',
                        'Back to ' + ('monitors' if monitor else 'cables'))
            add = form('/cart/add', f'<input type="hidden" name="product" value="{esc(item["id"])}">'
                       + button('btn-add', 'Add to cart'))
            return (item['name'] if monitor else item['ends']) + ' (' + item['id'] + ')', (
                table(['Detail', 'Value'], [[esc(a), esc(b)] for a, b in rows]) + add + para(back, raw=True))
        if path == '/promotions':
            lines = []
            for c in data['coupons']:
                text = {'percent': f'{c["code"]}: {c["value"]}% off the subtotal, rounded down to whole dollars, when the '
                                   f'subtotal is at least ${c["minimum"]}.',
                        'fixed': f'{c["code"]}: ${c["value"]} off when the subtotal is at least ${c["minimum"]}.',
                        'cable': f'{c["code"]}: ${c["value"]} off a cable in the cart (never more than that cable\'s price).',
                        'monitor': f'{c["code"]}: ${c["value"]} off when the cart contains a new (not refurbished) monitor '
                                   f'priced at least ${c["minimum"]}.'}[c['kind']]
                lines.append(f'<li>{esc(text)}</li>')
            return 'Promotions', para('Only one coupon can be applied to an order; applying another replaces it. '
                                      'The subtotal is the sum of item prices before any discount.') + '<ul>' + ''.join(lines) + '</ul>'
        if path == '/cart':
            items = [self.product(p) for p in self.state['cart']]
            rows = [[esc(p['id']), esc(p.get('name') or p.get('ends')), str(p['price']),
                     form('/cart/remove', f'<input type="hidden" name="index" value="{i}">'
                          + button(f'remove-{i + 1}', 'Remove ' + p['id']))] for i, p in enumerate(items)]
            subtotal = sum(p['price'] for p in items)
            discount = self.discount(self.state['coupon']) if self.state['coupon'] else 0
            summary = para(f'Subtotal: ${subtotal}. Coupon: {self.state["coupon"] or "none"} (-${discount}). '
                           f'Total before shipping: ${subtotal - discount}.')
            coupon = form('/cart/coupon', text_input('coupon', 'Coupon code', '') + button('btn-coupon', 'Apply coupon'))
            body = (table(['Product', 'Item', 'Price ($)', 'Action'], rows) if rows else para('Your cart is empty.'))
            return 'Cart', body + summary + coupon + para(link('/checkout', 'checkout', 'Proceed to checkout'), raw=True)
        if path == '/checkout':
            if not self.state['cart']:
                return 'Checkout', para('Your cart is empty.')
            options = (tick('radio', 'shipping', 'Standard', 'ship-standard', 'Standard (free, 5 days)')
                       + tick('radio', 'shipping', 'Express', 'ship-express', 'Express ($15, 1 day)'))
            return 'Checkout', (para('Items: ' + ', '.join(self.state['cart']) + f'. Coupon: {self.state["coupon"] or "none"}.')
                                + form('/checkout', '<div class="inline">' + options + '</div>' + button('btn-order', 'Place order')))
        if path.startswith('/order/'):
            try:
                order = self.state['orders'][int(path[7:]) - 1]
            except (ValueError, IndexError):
                return None
            return 'Order ' + path[7:] + ' placed', para(
                f'Items: {", ".join(order["items"])}. Coupon: {order["coupon"] or "none"}. Shipping: {order["shipping"]}. '
                f'Charged: ${order["charged"]}.')
        return None

    def post_shop(self, path, values, full):
        if path == '/cart/add':
            item = self.product(first(values, 'product'))
            if item is None:
                raise ValueError('Unknown product')
            if item['stock'] != 'In stock':
                self.message = f'{item["id"]} is not available ({item["stock"]}); it was not added.'
            else:
                self.state['cart'].append(item['id'])
                self.message = f'Added {item["id"]} to the cart.'
            return '/cart'
        if path == '/cart/remove':
            index = int(first(values, 'index', '-1'))
            if 0 <= index < len(self.state['cart']):
                self.message = f'Removed {self.state["cart"].pop(index)}.'
            if self.state['coupon'] and not self.discount(self.state['coupon']):
                self.state['coupon'] = ''
            return '/cart'
        if path == '/cart/coupon':
            code = first(values, 'coupon').strip().upper()
            if not code:
                self.state['coupon'], self.message = '', 'Coupon removed.'
            elif all(c['code'] != code for c in self.data['coupons']):
                self.message = 'Unknown coupon code.'
            elif not self.discount(code):
                self.message = f'{code}: this cart does not meet the coupon conditions.'
            else:
                self.state['coupon'], self.message = code, f'Coupon {code} applied.'
            return '/cart'
        if path == '/checkout':
            shipping = first(values, 'shipping')
            if not self.state['cart']:
                self.message = 'Your cart is empty.'
                return '/cart'
            if shipping not in {'Standard', 'Express'}:
                self.message = 'Choose a shipping option.'
                return '/checkout'
            coupon = self.state['coupon'] if self.state['coupon'] and self.discount(self.state['coupon']) else ''
            subtotal = sum(self.product(p)['price'] for p in self.state['cart'])
            charged = subtotal - (self.discount(coupon) if coupon else 0) + (15 if shipping == 'Express' else 0)
            self.state['orders'].append({'items': list(self.state['cart']), 'coupon': coupon, 'shipping': shipping,
                                         'charged': charged})
            self.state['cart'], self.state['coupon'] = [], ''
            return f'/order/{len(self.state["orders"])}'
        raise ValueError('Unknown form')

    # -------------------------------------------------- calendar
    def get_calendar(self, path, query):
        data = self.data
        people = {p['id']: p for p in data['people']}
        rooms = {r['id']: r for r in data['rooms']}
        if path == '/':
            return 'Room booking home', para('Synthetic team calendar. People pages show busy blocks; room pages show '
                                             'existing bookings. Create meetings with New booking.')
        if path == '/people':
            return 'People', table(['Person', 'Profile'], [[esc(p['name']), link('/person/' + p['id'], 'person-' + p['id'],
                                                                                 'Open ' + p['name'])] for p in data['people']])
        if path.startswith('/person/') and path[8:] in people:
            person = people[path[8:]]
            links = [link('/people', 'back', 'Back to people')] + self.neighbours(
                list(people), person['id'], lambda i: '/person/' + i)
            rows = [[esc(b['day']), esc(b['start']), esc(b['end']), esc(b['what'])] for b in person['busy']]
            return person['name'], (para('Busy blocks (all times local):') + table(['Day', 'From', 'To', 'What'], rows)
                                    + para(' '.join(links), raw=True))
        if path == '/rooms':
            return 'Rooms', table(['Room', 'Name', 'Seats', 'Projector'], [[link('/room/' + r['id'], 'room-' + slug(r['id']), r['id']),
                esc(r['name']), str(r['seats']), 'Yes' if r['projector'] else 'No'] for r in data['rooms']])
        if path.startswith('/room/') and path[6:] in rooms:
            room = rooms[path[6:]]
            links = [link('/rooms', 'back', 'Back to rooms')] + self.neighbours(list(rooms), room['id'], lambda i: '/room/' + i)
            rows = [[esc(b['day']), esc(b['start']), esc(b['end'])] for b in room['bookings']]
            return f'Room {room["id"]} ({room["name"]})', (
                para(f'Seats: {room["seats"]}. Projector: {"yes" if room["projector"] else "no"}.')
                + para('Existing bookings:') + table(['Day', 'From', 'To'], rows) + para(' '.join(links), raw=True))
        if path == '/book':
            starts = [f'{m // 60:02d}:{m % 60:02d}' for m in range(9 * 60, 17 * 60, 30)]
            body = (text_input('title', 'Title') + select('day', 'Day', data['days'], data['days'][0])
                    + select('start', 'Start', starts, starts[0]) + select('duration', 'Duration (minutes)',
                                                                           ['30', '60', '90', '120'], '30')
                    + select('room', 'Room', list(rooms), list(rooms)[0]) + para('Attendees:')
                    + '<div class="inline">' + ''.join(tick('checkbox', 'attendee', p['id'], 'check-' + p['id'], p['name'])
                                                       for p in data['people']) + '</div>'
                    + button('btn-book', 'Create booking'))
            return 'New booking', form('/book', body)
        if path == '/bookings':
            rows = [[esc(b['title']), esc(b['day']), esc(b['start']), esc(b['duration']), esc(b['room']),
                     esc(', '.join(people[p]['name'] for p in b['attendees'])),
                     form('/bookings/cancel', f'<input type="hidden" name="index" value="{i}">'
                          + button(f'cancel-{i + 1}', f'Cancel booking {i + 1}'))]
                    for i, b in enumerate(self.state['bookings'])]
            return 'Bookings', (table(['Title', 'Day', 'Start', 'Minutes', 'Room', 'Attendees', 'Action'], rows)
                                if rows else para('No bookings created yet.'))
        return None

    def post_calendar(self, path, values, full):
        if path == '/book':
            booking = {k: first(values, k) for k in ('title', 'day', 'start', 'duration', 'room')}
            attendees = values.get('attendee', [])
            ids = {p['id'] for p in self.data['people']}
            if (len(booking['title']) > 80 or booking['day'] not in self.data['days']
                    or booking['room'] not in {r['id'] for r in self.data['rooms']}
                    or booking['duration'] not in {'30', '60', '90', '120'} or not re.fullmatch(r'\d\d:[03]0', booking['start'])
                    or not set(attendees) <= ids or len(attendees) != len(set(attendees))):
                self.message = 'Booking rejected: invalid form values.'
                return '/book'
            booking['attendees'] = sorted(attendees)
            self.state['bookings'].append(booking)
            self.message = f'Created booking {len(self.state["bookings"])}.'
            return '/bookings'
        if path == '/bookings/cancel':
            index = int(first(values, 'index', '-1'))
            if 0 <= index < len(self.state['bookings']):
                self.state['bookings'].pop(index)
                self.message = f'Cancelled booking {index + 1}.'
            return '/bookings'
        raise ValueError('Unknown form')

    # -------------------------------------------------- tickets
    def get_tickets(self, path, query):
        data = self.data
        product = query.get('product', 'All')
        if product not in ['All'] + list(dict.fromkeys(r['product'] for r in data['records'])):
            product = 'All'
        products = sorted({r['product'] for r in data['records']})
        rows = [r for r in data['records'] if product == 'All' or r['product'] == product]
        if path == '/':
            return 'Support home', para(f'Synthetic support queue. Today is {data["today"]}.')
        if path == '/tickets':
            shown, footer, number = self.pager(rows, {**query, 'product': product}, '/tickets', data['page_size'])
            filt = form('/tickets', select('product', 'Product', ['All'] + products, product)
                        + button('btn-apply', 'Apply filter'), method='get')
            state = self.state['tickets']
            body = table(['Ticket', 'Subject', 'Product', 'Status', 'Priority', 'Assignee'],
                         [[link(f'/ticket/{r["id"]}?product={quote(product)}', 'ticket-' + slug(r['id'][2:]), r['id']),
                           esc(r['subject']), esc(r['product']), esc(state[r['id']]['status']),
                           esc(state[r['id']]['priority']), esc(state[r['id']]['assignee'])] for r in shown])
            return 'Tickets', filt + para(f'{len(rows)} tickets match the filter.') + body + footer
        if path.startswith('/ticket/'):
            record = next((r for r in data['records'] if r['id'] == path[8:]), None)
            if record is None:
                return None
            state = self.state['tickets'][record['id']]
            ids = [r['id'] for r in rows]
            page = ids.index(record['id']) // data['page_size'] + 1 if record['id'] in ids else 1
            links = [link(f'/tickets?product={quote(product)}&page={page}', 'back', 'Back to tickets')]
            links += self.neighbours(ids, record['id'], lambda i: f'/ticket/{i}?product={quote(product)}')
            history = table(['Time', 'From', 'Tag', 'Message'], [[esc(m['time']), esc(m['sender']), esc(m['tag']), esc(m['text'])]
                                                                 for m in record['history']])
            edit = form(f'/ticket/{record["id"]}?product={quote(product)}',
                        select('priority', 'Priority', ['P1', 'P2', 'P3', 'P4'], state['priority'])
                        + select('assignee', 'Assignee', ['Unassigned'] + data['engineers'], state['assignee'])
                        + select('status', 'Status', ['Open', 'Pending', 'Closed'], state['status'])
                        + button('btn-save', 'Save ticket'))
            return f'{record["id"]}: {record["subject"]}', (
                para(f'Product: {record["product"]}. Status: {state["status"]}. Priority: {state["priority"]}. '
                     f'Assignee: {state["assignee"]}.') + para('History (oldest first):') + history + edit
                + para(' '.join(links), raw=True))
        if path == '/oncall':
            return 'On-call rota', table(['Date', 'Product', 'Engineer'], [[esc(o['date']), esc(o['product']), esc(o['engineer'])]
                                                                       for o in data['oncall']])
        return None

    def post_tickets(self, path, values, full):
        if not path.startswith('/ticket/') or path[8:] not in self.state['tickets']:
            raise ValueError('Unknown form')
        update = {k: first(values, k) for k in ('priority', 'assignee', 'status')}
        if (update['priority'] not in {'P1', 'P2', 'P3', 'P4'} or update['status'] not in {'Open', 'Pending', 'Closed'}
                or update['assignee'] not in ['Unassigned'] + self.data['engineers']):
            self.message = 'Rejected: invalid ticket values.'
        else:
            self.state['tickets'][path[8:]] = update
            self.state['saves'] += 1
            self.message = f'Saved {path[8:]}.'
        query = urlsplit(full).query
        return path + ('?' + query if query else '')


class Site3:
    """Generic UI-3 site (browser frontier tier): info pages, paged lists with item pages, and edit forms.

    The public view is data: ``nav``, ``pages`` (blocks and an optional sheet form), ``collections`` (paged
    lists, optional filter), ``items`` (detail pages, optional form) and ``forms`` (fields with initial values).
    Saved values live in ``state['forms']``; the controller grades them.
    """
    def __init__(self, spec):
        self.spec, self.family, self.data = spec, spec['family'], spec['data']
        self.message = ''
        self.state = {'forms': {key: {f['name']: (list(f['initial']) if isinstance(f['initial'], list) else f['initial'])
                                      for f in form['fields']} for key, form in self.data['forms'].items()},
                      'saves': []}

    def nav(self):
        return ''.join(link(href, 'nav-' + slug(label), label) for href, label in self.data['nav'])

    document = Site.document
    pager = Site.pager
    neighbours = Site.neighbours
    export = Site.export

    def blocks(self, items):
        out = []
        for block in items:
            if 'p' in block:
                out.append(para(block['p']))
            elif 'h2' in block:
                out.append(f'<h2>{esc(block["h2"])}</h2>')
            else:
                out.append(table(block['table'][0], [[esc(c) for c in row] for row in block['table'][1]]))
        return ''.join(out)

    def render_form(self, key, action):
        form_spec, values = self.data['forms'][key], self.state['forms'][key]
        body = []
        for field in form_spec['fields']:
            name, value = field['name'], values[field['name']]
            if field['kind'] == 'select':
                body.append(select(name, field['label'], field['options'], value))
            elif field['kind'] == 'text':
                body.append(text_input(name, field['label'], value))
            else:
                ticks = ''.join(tick('checkbox', name, option, f'{name}-{slug(option)}', option, option in value)
                                for option in field['options'])
                body.append(f'<p>{esc(field["label"])}</p><div class="inline">{ticks}</div>')
        return form(action, ''.join(body) + button('btn-save', form_spec['button']))

    def filtered(self, collection, query):
        rows = collection['rows']
        spec = collection.get('filter')
        if not spec:
            return rows, None, {}
        options = ['All'] + sorted({r['cells'][spec['column']] for r in rows})
        chosen = query.get(spec['name'], 'All')
        if chosen not in options:
            chosen = 'All'
        if chosen != 'All':
            rows = [r for r in rows if r['cells'][spec['column']] == chosen]
        return rows, (spec, options, chosen), {spec['name']: chosen}

    def page(self, path, query):
        data = self.data
        if path == '/':
            return data['title'], para(data['home'])
        if path in data['pages']:
            page = data['pages'][path]
            body = self.blocks(page['blocks'])
            if page.get('form'):
                body += self.render_form(page['form'], path)
            return page['title'], body
        if path in data['collections']:
            collection = data['collections'][path]
            rows, filt, keep = self.filtered(collection, query)
            shown, footer, _ = self.pager(rows, {**query, **keep}, path, collection['page_size'])
            suffix = ''.join(f'?{k}={quote(v)}' for k, v in keep.items())
            head = ''
            if filt:
                spec, options, chosen = filt
                head = form(path, select(spec['name'], spec['label'], options, chosen)
                            + button('btn-apply', 'Apply filter'), method='get')
            body = table(collection['columns'],
                         [[link(f'/item/{r["id"]}{suffix}', collection['prefix'] + slug(r['id']), r['id'])]
                          + [esc(c) for c in r['cells'][1:]] for r in shown])
            return collection['title'], head + para(f'{len(rows)} rows match.') + body + footer
        if path.startswith('/item/') and path[6:] in data['items']:
            item = data['items'][path[6:]]
            collection = data['collections'][item['collection']]
            rows, _, keep = self.filtered(collection, query)
            suffix = ''.join(f'?{k}={quote(v)}' for k, v in keep.items())
            ids = [r['id'] for r in rows]
            page = ids.index(path[6:]) // collection['page_size'] + 1 if path[6:] in ids else 1
            sep = '&' if suffix else '?'
            links = [link(f'{item["collection"]}{suffix}{sep}page={page}', 'back', 'Back to ' + collection['title'])]
            links += self.neighbours(ids, path[6:], lambda i: f'/item/{i}{suffix}')
            body = self.blocks(item['blocks'])
            if item.get('form'):
                body += self.render_form(item['form'], f'/item/{path[6:]}{suffix}')
            return item['title'], body + para(' '.join(links), raw=True)
        return 'Not found', para('This page does not exist. Use the navigation links.')

    def post(self, path, values):
        parts = urlsplit(path)
        route = parts.path
        if route in self.data['pages'] and self.data['pages'][route].get('form'):
            key = self.data['pages'][route]['form']
        elif route.startswith('/item/') and self.data['items'].get(route[6:], {}).get('form'):
            key = self.data['items'][route[6:]]['form']
        else:
            raise ValueError('Unknown form')
        update = {}
        for field in self.data['forms'][key]['fields']:
            name = field['name']
            if field['kind'] == 'checks':
                chosen = values.get(name) or []
                if not isinstance(chosen, list) or any(c not in field['options'] for c in chosen):
                    self.message = 'Rejected: invalid selection.'
                    return path
                update[name] = [o for o in field['options'] if o in chosen]
            else:
                value = first(values, name)
                if field['kind'] == 'select' and value not in field['options']:
                    self.message = 'Rejected: invalid selection.'
                    return path
                update[name] = value
        self.state['forms'][key] = update
        self.state['saves'].append(key)
        self.message = f'Saved {self.data["forms"][key]["title"]}.'
        return path


def make_site(spec):
    return Site3(spec) if spec.get('suite') in ('ui-3', 'ui-4') else Site(spec)


EXTRACT = '''() => {
  const clean = t => (t || '').replace(/\\s+/g, ' ').trim();
  const main = document.querySelector('main');
  const lines = [];
  if (main) for (const el of main.querySelectorAll('h1,h2,p,li,tr')) {
    const t = el.tagName === 'TR' ? [...el.cells].map(c => clean(c.textContent)).join(' | ') : clean(el.textContent);
    if (t) lines.push(t);
  }
  const elements = [];
  for (const el of document.querySelectorAll('[data-id]')) {
    const tag = el.tagName.toLowerCase();
    const kind = tag === 'a' ? 'link' : tag === 'button' ? 'button' : tag === 'select' ? 'select' : el.type;
    const item = {id: el.dataset.id};
    item[kind] = el.dataset.label || clean(el.textContent);
    if (kind === 'text') item.value = el.value;
    if (kind === 'select') { item.value = el.selectedIndex >= 0 ? el.options[el.selectedIndex].text : '';
                             item.options = [...el.options].map(o => o.text); }
    if (kind === 'checkbox' || kind === 'radio') item.checked = el.checked;
    elements.push(item);
  }
  return {text: lines.join('\\n'), elements};
}'''

# Controller-only element boxes (viewport pixels) for the zero-inference browser-visual self-test.
# Element boxes in screen pixels (the page viewport sits below Chromium's tab strip and address bar), plus the
# viewport rectangle; controller-only, for the scripted self-test solver.
BOXES = '''() => {
  const dx = window.screenX + (window.outerWidth - window.innerWidth);
  const dy = window.screenY + (window.outerHeight - window.innerHeight);
  const out = {};
  for (const el of document.querySelectorAll('[data-id]')) {
    const r = el.getBoundingClientRect();
    out[el.dataset.id] = [Math.round(r.left + dx), Math.round(r.top + dy), Math.round(r.width), Math.round(r.height)];
  }
  return {boxes: out, viewport: [dx, dy, window.innerWidth, window.innerHeight]};
}'''


def pointer_action(action, env):
    """Coordinate input on the virtual display, shared by desktop-visual and browser-visual."""
    kind = action['kind']

    def point():
        x, y = action.get('x'), action.get('y')
        if type(x) is not int or type(y) is not int or not 0 <= x < WIDTH or not 0 <= y < HEIGHT:
            raise ValueError('Coordinates outside virtual display')
        return str(x), str(y)
    if kind == 'click':
        subprocess.run(['xdotool', 'mousemove', *point(), 'click', '1'], env=env, check=True, timeout=5)
    elif kind == 'type':
        text = action.get('text')
        if not isinstance(text, str) or not 0 < len(text) <= 256 or any(ord(c) < 32 for c in text):
            raise ValueError('Invalid text bound or control characters')
        subprocess.run(['xdotool', 'type', '--clearmodifiers', '--delay', '8', '--', text], env=env,
                       check=True, timeout=10)
    elif kind == 'key':
        if action.get('key') not in KEYS:
            raise ValueError('Key outside the allowlist')
        subprocess.run(['xdotool', 'key', '--clearmodifiers', action['key']], env=env, check=True, timeout=5)
    elif kind == 'scroll':
        clicks, direction = action.get('clicks'), action.get('direction')
        if type(clicks) is not int or not 1 <= clicks <= 10 or direction not in {'up', 'down'}:
            raise ValueError('Scroll needs direction up/down and clicks 1..10')
        subprocess.run(['xdotool', 'mousemove', *point(), 'click', '--repeat', str(clicks), '--delay', '40',
                        '4' if direction == 'up' else '5'], env=env, check=True, timeout=8)
        time.sleep(.3)
    else:
        raise ValueError('Unknown virtual-desktop action')


class Browser:
    def __init__(self, spec):
        self.spec, self.site = spec, make_site(spec)
        self.env = {**os.environ, 'DISPLAY': ':99'}
        self.observation, self.elements = None, {}
        self.visual = spec.get('modality') == 'browser-visual'
        # Element boxes for the controller's scripted self-test only; never set for model trials.
        self.controller_view = self.visual and spec.get('controller_view') is True

    def start(self):
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def respond(self, status, body=b'', location=None):
                self.send_response(status)
                if location:
                    self.send_header('Location', location)
                self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.send_header('Content-Length', str(len(body)))
                self.send_header('Cache-Control', 'no-store')
                self.send_header('Content-Security-Policy', "default-src 'none'; style-src 'unsafe-inline'; "
                                 "form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path == '/favicon.ico':
                    self.respond(404)
                    return
                self.respond(200, owner.site.document(self.path).encode())

            def do_POST(self):
                size = int(self.headers.get('Content-Length', '0'))
                if size > 8000:
                    self.respond(400)
                    return
                try:
                    values = parse_qs(self.rfile.read(size).decode(), keep_blank_values=True)
                    location = owner.site.post(self.path, values)
                except (ValueError, KeyError, TypeError):
                    self.respond(400, b'Rejected form')
                    return
                self.respond(303, location=location)
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.origin = 'http://127.0.0.1:' + str(self.server.server_port)
        os.environ['PLAYWRIGHT_BROWSERS_PATH'] = '/opt/ai4swe/browsers'
        sys.path.insert(0, '/opt/ai4swe/browser/lib/python3.12/site-packages')
        from playwright.sync_api import sync_playwright
        self.pw = sync_playwright().start()
        self.process = self.pw.chromium.launch(headless=False, env=self.env, chromium_sandbox=True,
                                               args=['--kiosk', '--window-position=0,0', f'--window-size={WIDTH},{HEIGHT}'])
        context = self.process.new_context(viewport={'width': WIDTH, 'height': HEIGHT}, service_workers='block',
                                           accept_downloads=False, permissions=[])
        self.denied = []

        def route(request):
            url = request.request.url
            if url == self.origin or url.startswith(self.origin + '/'):
                request.continue_()
            else:
                self.denied.append(url.split(':', 1)[0])
                request.abort()
        context.route('**/*', route)
        self.page = context.new_page()
        context.on('page', lambda p: p.close() if p != self.page else None)
        self.page.goto(self.origin + '/', wait_until='load')

    def observe(self, snapshot):
        import uuid
        if self.visual:
            self.observation = uuid.uuid4().hex
            result = {'observation_id': self.observation, 'width': WIDTH, 'height': HEIGHT,
                      'modality': 'browser-visual'}
            if self.controller_view:
                value, geometry = self.settled(EXTRACT), self.settled(BOXES)
                boxes = geometry['boxes']
                url = urlsplit(self.page.url)
                result['controller_view'] = {
                    'page': url.path + ('?' + url.query if url.query else ''), 'text': value['text'][:6000],
                    'viewport': geometry['viewport'],
                    'elements': [{**e, 'box': boxes.get(e['id'])} for e in value['elements'][:120]]}
            result['png'] = snapshot()
            return result
        value = self.page.evaluate(EXTRACT)
        self.observation = uuid.uuid4().hex
        self.elements = {e['id']: e for e in value['elements']}
        url = urlsplit(self.page.url)
        result = {'observation_id': self.observation, 'page': url.path + ('?' + url.query if url.query else ''),
                  'text': value['text'][:6000], 'elements': value['elements'][:120]}
        result['png'] = snapshot()
        return result

    def settled(self, script='document.readyState', attempts=12):
        """Evaluate once the page is loaded; a click can start a navigation that destroys the context mid-call."""
        for _ in range(attempts - 1):
            try:
                self.page.wait_for_load_state('load', timeout=6000)
                if script == 'document.readyState':
                    if self.page.evaluate(script) == 'complete':
                        return 'complete'
                else:
                    return self.page.evaluate(script)
            except Exception:  # navigation in progress; retry on the new document
                pass
            time.sleep(.25)
        self.page.wait_for_load_state('load', timeout=6000)
        return self.page.evaluate(script)

    def act(self, action, snapshot):
        kind = action['kind']
        if self.visual:
            pointer_action(action, self.env)
            # A click may start a navigation or a form post and redirect; let it settle before the screenshot.
            time.sleep(.35)
            try:
                self.settled()
                time.sleep(.2)
                self.settled()
            except Exception:  # a slow page still yields a screenshot of its current state
                pass
            return self.observe(snapshot)
        if kind == 'click':
            target = action.get('target')
            item = self.elements.get(target) if isinstance(target, str) and ELEMENT_ID.fullmatch(target) else None
            if item is None or not ({'link', 'button', 'checkbox', 'radio'} & set(item)):
                raise ValueError('Unknown clickable element; use an id from the latest observation')
            self.page.locator(f'[data-id="{target}"]').first.click(timeout=4000)
        elif kind == 'fill':
            field, value = action.get('field'), action.get('value')
            item = self.elements.get(field) if isinstance(field, str) and ELEMENT_ID.fullmatch(field) else None
            if item is None or not ({'text', 'select'} & set(item)):
                raise ValueError('Unknown fillable field; use an id from the latest observation')
            if not isinstance(value, str) or len(value) > 256 or any(ord(c) < 32 for c in value):
                raise ValueError('Text bound exceeded or control characters')
            locator = self.page.locator(f'[data-id="{field}"]').first
            if 'select' in item:
                if value not in item['options']:
                    raise ValueError('Value is not one of this select field\'s options')
                locator.select_option(label=value, timeout=4000)
            else:
                locator.fill(value, timeout=4000)
        else:
            raise ValueError('Unknown browser action')
        self.page.wait_for_load_state('load', timeout=6000)
        time.sleep(.15)
        return self.observe(snapshot)

    def export(self):
        return self.site.export()


# ---------------------------------------------------------------- desktop
def desktop_artifacts(data, values):
    """Application export feature. The controller recomputes expected files separately."""
    columns = [c for c in data['all_columns'] if c in values['columns']]
    chosen = [row for row in data['rows'] if values['region'] in ('All', row['region'])]
    records = []
    for row in chosen:
        full = {'Region': row['region'], 'Product': row['product'], 'Units': row['units'], 'Unit price': row['price'],
                'Revenue': row['units'] * row['price']}
        records.append([str(full[c]) for c in columns])
    if 'Include total row' in values['total']:
        label_done = False
        totals = []
        for column in columns:
            if column == 'Units':
                totals.append(str(sum(r['units'] for r in chosen)))
            elif column == 'Revenue':
                totals.append(str(sum(r['units'] * r['price'] for r in chosen)))
            elif column in ('Region', 'Product') and not label_done:
                totals.append('Total')
                label_done = True
            else:
                totals.append('')
        records.append(totals)
    name = values['filename'].strip()
    files = {}
    if not name or len(name) > 64 or not re.fullmatch(r'[A-Za-z0-9._-]+', name):
        return files
    if 'CSV' in values['formats']:
        out = io.StringIO(newline='')
        writer = csv.writer(out, lineterminator='\n')
        writer.writerow(columns)
        writer.writerows(records)
        files[name + '.csv'] = out.getvalue()
    if 'Text' in values['formats']:
        files[name + '.txt'] = '\n'.join(' | '.join(r) for r in [columns] + records) + '\n'
    return files


class Desk:
    def __init__(self, spec):
        self.spec, self.layout, self.data = spec, spec['layout'], spec['data']
        self.env = {**os.environ, 'DISPLAY': ':99'}
        self.events, self.inputs, self.pages = [], {}, {}
        self.observation = None

    def build(self):
        import gi
        gi.require_version('Gtk', '3.0')
        gi.require_version('Gdk', '3.0')
        from gi.repository import Gdk, GLib, Gtk
        self.GLib, self.Gtk = GLib, Gtk
        css = Gtk.CssProvider()
        css.load_from_data(b'* { font-family: DejaVu Sans; font-size: 20px; } #title { font-size: 27px; font-weight: bold; }'
                           b' .active { background: #1f3a5f; color: white; } .head { font-weight: bold; }'
                           b' .cell { border-bottom: 1px solid #c5ccd6; }')
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        win = Gtk.Window(title='AI4SWE synthetic desktop')
        win.set_decorated(False)
        win.set_default_size(WIDTH, HEIGHT)
        win.move(0, 0)
        fixed = Gtk.Fixed()
        win.add(fixed)
        title = Gtk.Label(label=self.layout['title'] + '  |  Synthetic desktop application')
        title.set_name('title')
        fixed.put(title, 30, 14)
        self.tab_buttons = []
        for index, tab in enumerate(self.layout['tabs']):
            widget = Gtk.Button(label=tab['label'])
            widget.set_size_request(tab['w'], tab['h'])
            widget.connect('clicked', lambda _, key=self.layout['tab_ids'][index]: self.show(key))
            fixed.put(widget, tab['x'], tab['y'])
            self.tab_buttons.append(widget)
        for spec in self.layout['widgets']:
            for widget, x, y in self.make(spec):
                fixed.put(widget, x, y)
                self.pages.setdefault(spec['tab'], []).append(widget)
        win.connect('destroy', Gtk.main_quit)
        win.show_all()
        self.show(self.layout['tab_ids'][0])
        return Gtk

    def make(self, spec):
        Gtk, kind = self.Gtk, spec['kind']
        if kind == 'table':
            head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
            offset = 0
            for name, width in spec['columns']:
                label = Gtk.Label(label=name, xalign=0)
                label.get_style_context().add_class('head')
                label.set_size_request(width, spec['row_h'])
                head.pack_start(label, False, False, 0)
                offset += width
            grid = Gtk.Grid(row_spacing=0, column_spacing=0, row_homogeneous=True)
            checks = []
            for r, row in enumerate(spec['rows']):
                for c, (cell, (_, width)) in enumerate(zip(row, spec['columns'], strict=True)):
                    if c == 0 and spec['check']:
                        widget = Gtk.CheckButton(label=cell)
                        checks.append((cell, widget))
                    else:
                        widget = Gtk.Label(label=cell, xalign=0)
                        widget.get_style_context().add_class('cell')
                    widget.set_size_request(width, spec['row_h'])
                    grid.attach(widget, c, r, 1, 1)
            scroll = Gtk.ScrolledWindow()
            scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.ALWAYS)
            scroll.set_overlay_scrolling(False)
            scroll.set_shadow_type(Gtk.ShadowType.NONE)
            scroll.set_size_request(offset + 24, spec['visible'] * spec['row_h'])
            scroll.add(grid)
            if spec['check']:
                self.inputs[spec['id']] = ('table', checks)
            return [(head, spec['x'], spec['y']), (scroll, spec['x'], spec['y'] + spec['row_h'])]
        if kind == 'text':
            view = Gtk.TextView(editable=False, cursor_visible=False, wrap_mode=Gtk.WrapMode.WORD)
            view.get_buffer().set_text(spec['text'])
            scroll = Gtk.ScrolledWindow()
            scroll.set_size_request(spec['w'], spec['h'])
            scroll.add(view)
            return [(scroll, spec['x'], spec['y'])]
        if kind == 'status':
            label = Gtk.Label(label='Not saved yet', xalign=0)
            self.status = label
            return [(label, spec['x'], spec['y'])]
        if kind == 'button':
            widget = Gtk.Button(label=spec['label'])
            widget.set_size_request(spec['w'], spec['h'])
            widget.connect('clicked', lambda _, action=spec['action']: self.record(action))
            return [(widget, spec['x'], spec['y'])]
        label = Gtk.Label(label=spec['label'], xalign=0)
        label.set_size_request(spec['label_w'], spec['h'])
        placed = [(label, spec['x'], spec['y'])]
        if kind == 'entry':
            widget = Gtk.Entry()
            widget.set_max_length(256)
            widget.set_text(spec['value'])
            widget.set_size_request(spec['w'], spec['h'])
            self.inputs[spec['id']] = ('entry', widget)
            return placed + [(widget, spec['x'] + spec['label_w'], spec['y'])]
        group, buttons = None, []
        for index, option in enumerate(spec['options']):
            if kind == 'radio':
                widget = Gtk.RadioButton.new_with_label_from_widget(group, option)
                group = group or widget
                widget.set_active(option == spec['value'])
            else:
                widget = Gtk.CheckButton(label=option)
                widget.set_active(option in spec['value'])
            widget.set_size_request(spec['option_w'] - 10, spec['h'])
            buttons.append((option, widget))
            placed.append((widget, spec['x'] + spec['label_w'] + index * spec['option_w'], spec['y']))
        self.inputs[spec['id']] = (kind, buttons)
        return placed

    def show(self, key):
        for tab, widgets in self.pages.items():
            for widget in widgets:
                widget.set_visible(tab == key)
        for index, widget in enumerate(self.tab_buttons):
            context = widget.get_style_context()
            if self.layout['tab_ids'][index] == key:
                context.add_class('active')
            else:
                context.remove_class('active')

    def values(self):
        result = {}
        for key, (kind, item) in self.inputs.items():
            if kind == 'entry':
                result[key] = item.get_text()
            elif kind == 'radio':
                result[key] = next((o for o, w in item if w.get_active()), '')
            else:
                result[key] = [o for o, w in item if w.get_active()]
        return result

    def record(self, action):
        values = self.values()
        event = {'action': action, 'values': values, 'number': len(self.events) + 1}
        if self.data['family'] == 'export':
            event['artifacts'] = desktop_artifacts(self.data, values)
        self.events.append(event)
        label = {'publish': 'Published', 'post': 'Posted', 'save': 'Saved', 'export': 'Exported'}[action]
        self.status.set_text(f'{label} ({len(self.events)}).')

    def on_gtk(self, operation):
        done, result = threading.Event(), {}

        def invoke():
            try:
                result['value'] = operation()
            except Exception as exc:
                result['error'] = type(exc).__name__
            done.set()
            return False
        self.GLib.idle_add(invoke)
        if not done.wait(8) or 'error' in result:
            raise RuntimeError('Desktop application stopped responding')
        return result.get('value')

    def export(self):
        return self.on_gtk(lambda: {'values': self.values(), 'events': json.loads(json.dumps(self.events)),
                                    'data_sha256': hashlib.sha256(canonical(self.data).encode()).hexdigest()})

    def observe(self, snapshot):
        import uuid
        self.observation = uuid.uuid4().hex
        return {'observation_id': self.observation, 'width': WIDTH, 'height': HEIGHT,
                'modality': 'desktop-visual', 'png': snapshot()}

    def act(self, action, snapshot):
        pointer_action(action, self.env)
        time.sleep(.25)
        return self.observe(snapshot)


def snapshot():
    path = ROOT / 'work/screen.png'
    subprocess.run(['scrot', '-z', '-o', str(path)], env={**os.environ, 'DISPLAY': ':99'}, check=True,
                   capture_output=True, timeout=8)
    data = path.read_bytes()
    if len(data) > 700000 or data[:8] != b'\x89PNG\r\n\x1a\n':
        raise RuntimeError('Screenshot exceeds protocol bounds')
    return base64.b64encode(data).decode()


def serve():
    spec = json.loads((ROOT / 'public.json').read_text())
    subprocess.Popen(['Xvfb', ':99', '-screen', '0', f'{WIDTH}x{HEIGHT}x24', '-nolisten', 'tcp', '-noreset'],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(50):
        if Path('/tmp/.X11-unix/X99').exists():
            break
        time.sleep(.1)
    token = os.environ['AI4SWE_UI_TOKEN']
    visual = spec['modality'] == 'desktop-visual'
    fixture = Desk(spec) if visual else Browser(spec)
    lock = threading.Lock()
    sequence = [0]

    class RPC(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            try:
                if not hmac.compare_digest(self.headers.get('X-Fixture-Token', ''), token):
                    raise ValueError('Invalid fixture identity')
                size = int(self.headers.get('Content-Length', '0'))
                if not 0 < size <= 8192:
                    raise ValueError('Request bound exceeded')
                packet = json.loads(self.rfile.read(size))
                with lock:
                    if packet['nonce'] != spec['nonce'] or packet['seq'] != sequence[0] + 1:
                        raise ValueError('Wrong trial identity or replay')
                    sequence[0] += 1
                    action = packet['action']
                    kind = action.get('kind')
                    if kind == 'export':
                        value = fixture.export()
                    elif kind == 'observe':
                        value = fixture.observe(snapshot)
                    else:
                        if not fixture.observation or action.get('observation_id') != fixture.observation:
                            raise ValueError('Stale observation; observe before acting')
                        value = fixture.act(action, snapshot)
                    result = {'ok': True, 'value': value, 'seq': sequence[0]}
            except Exception as exc:
                result = {'ok': False, 'error': type(exc).__name__ + ': ' + str(exc)[:300]}
            data = json.dumps(result).encode()
            self.send_response(200)
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)
    server = HTTPServer(('127.0.0.1', 8766), RPC)
    if visual:
        gtk = fixture.build()
        threading.Thread(target=server.serve_forever, daemon=True).start()
        gtk.main()
    else:
        fixture.start()
        server.serve_forever()


def rpc():
    packet = json.load(sys.stdin)
    token = (ROOT / 'rpc-token').read_text()
    request = Request('http://127.0.0.1:8766/', data=json.dumps(packet).encode(),
                      headers={'X-Fixture-Token': token, 'Content-Type': 'application/json'})
    with build_opener(ProxyHandler({})).open(request, timeout=20) as response:
        data = response.read(1_500_001)
        if len(data) > 1_500_000:
            raise ValueError('Fixture output bound exceeded')
        print(data.decode())


if __name__ == '__main__':
    {'serve': serve, 'rpc': rpc}[sys.argv[1]]()
