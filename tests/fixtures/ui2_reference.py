"""Reference and deliberately wrong UI-2 solvers. Synthetic infrastructure evidence only.

Browser solvers read only the public goal and their observations (page text and element ids).
Desktop solvers cannot read pixels, so they use the public layout/data that the application
renders (the same values a person sees) and fixed widget coordinates. Answers are derived here
with logic written separately from ``ai4swe.ui2_oracle``, which this module never imports.

``OfflineBrowser`` and ``DesktopSim`` are host-only simulators for fast tests; the real guest
paths (Chromium/Playwright and GTK/Xvfb) are exercised by ``suite self-test`` in action VMs.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlencode

WORKER_PATH = Path(__file__).resolve().parents[2] / 'src/ai4swe/assets/vm-ui2-worker.py'
WRONG = {'invoices': 'latest', 'shop': 'first-coupon', 'calendar': 'ignore-rooms', 'tickets': 'any-message',
         'release': 'ignore-notes', 'ledger': 'apply-duplicates', 'memo': 'append', 'export': 'no-total'}


def worker_module():
    spec = importlib.util.spec_from_file_location('ai4swe_ui2_worker_offline', WORKER_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ------------------------------------------------------------------ observation helpers
def table_rows(text, header):
    out, active = [], False
    for line in text.split('\n'):
        if line == header:
            active = True
            continue
        if active:
            if ' | ' not in line:
                break
            out.append(line.split(' | '))
    return out


def has(observation, element_id):
    return any(e['id'] == element_id for e in observation['elements'])


def click(target):
    return ('click', {'target': target})


def fill(field, value):
    return ('fill', {'field': field, 'value': value})


# ------------------------------------------------------------------ browser solvers
def solve_invoices(goal, policy):
    customer = re.search(r'reconcile customer (.+?)\. For each', goal).group(1)
    obs = yield click('nav-invoices')
    obs = yield fill('field-customer', customer)
    obs = yield click('btn-apply')
    first = next(e['id'] for e in obs['elements'] if e['id'].startswith('inv-'))
    obs = yield click(first)
    found = {}
    while True:
        invoice = obs['text'].split('\n')[0].split()[-1]
        found[invoice] = [(int(r[0]), int(r[1]), r[2]) for r in table_rows(obs['text'], 'Revision | Amount ($) | State | Updated')]
        if not has(obs, 'next-item'):
            break
        obs = yield click('next-item')
    picks = []
    for invoice in sorted(found):
        pick = None
        for revision, amount, state in sorted(found[invoice], reverse=True):
            if policy == 'latest':
                pick = (revision, amount)
                break
            if state == 'void':
                break
            if state == 'approved':
                pick = (revision, amount)
                break
        if pick:
            picks.append((invoice, *pick))
    answer = {'invoices': ','.join(f'{i}@{r}' for i, r, _ in picks), 'total': str(sum(p[2] for p in picks)),
              'count': str(len(picks))}
    obs = yield click('nav-reconcile')
    for key in ('invoices', 'total', 'count'):
        obs = yield fill('field-' + key, answer[key])
    obs = yield click('btn-submit')


COUPON_PATTERNS = [
    ('percent', r'^(\w+): (\d+)% off the subtotal, rounded down to whole dollars, when the subtotal is at least \$(\d+)\.$'),
    ('fixed', r'^(\w+): \$(\d+) off when the subtotal is at least \$(\d+)\.$'),
    ('cable', r"^(\w+): \$(\d+) off a cable in the cart \(never more than that cable's price\)\.$"),
    ('monitor', r'^(\w+): \$(\d+) off when the cart contains a new \(not refurbished\) monitor priced at least \$(\d+)\.$')]


def solve_shop(goal, policy):
    rating = float(re.search(r'rated at least ([\d.]+)', goal).group(1))
    budget = int(re.search(r'priced at most \$(\d+)', goal).group(1))
    port = re.search(r'only video port is (\S+?)\.', goal).group(1)
    obs = yield click('nav-monitors')
    monitors = table_rows(obs['text'], 'Product | Name | Price ($) | Rating | Availability')
    choices = sorted((int(p), pid) for pid, _, p, r, stock in monitors
                     if stock == 'In stock' and float(r) >= rating and int(p) <= budget)
    monitor_price, monitor = choices[0]
    obs = yield click('prod-' + monitor.lower())
    detail = dict(table_rows(obs['text'], 'Detail | Value'))
    video, condition = detail['Video input'], detail['Condition']
    obs = yield click('btn-add')
    obs = yield click('nav-cables')
    cables = table_rows(obs['text'], 'Product | Cable | Price ($) | Availability')
    cable_price, cable = min((int(p), cid) for cid, ends, p, stock in cables
                             if stock == 'In stock' and ends == f'{port} to {video}')
    obs = yield click('prod-' + cable.lower())
    obs = yield click('btn-add')
    obs = yield click('nav-promotions')
    subtotal = monitor_price + cable_price
    offers = []
    for line in obs['text'].split('\n'):
        for kind, pattern in COUPON_PATTERNS:
            match = re.match(pattern, line)
            if not match:
                continue
            code, value = match.group(1), int(match.group(2))
            floor = int(match.group(3)) if kind in {'percent', 'fixed', 'monitor'} else 0
            saving = {'percent': subtotal * value // 100 if subtotal >= floor else 0,
                      'fixed': value if subtotal >= floor else 0,
                      'cable': min(value, cable_price),
                      'monitor': value if condition == 'New' and monitor_price >= floor else 0}[kind]
            offers.append((saving, code))
    valid = [o for o in offers if o[0] > 0]
    code = ''
    if valid:
        code = valid[0][1] if policy == 'first-coupon' else sorted(valid, key=lambda o: (-o[0], o[1]))[0][1]
    obs = yield click('nav-cart')
    if code:
        obs = yield fill('field-coupon', code)
        obs = yield click('btn-coupon')
    obs = yield click('checkout')
    obs = yield click('ship-standard')
    obs = yield click('btn-order')


def occupied(blocks, day):
    taken = set()
    for block in blocks:
        if block[0] == day:
            start = int(block[1][:2]) * 60 + int(block[1][3:])
            end = int(block[2][:2]) * 60 + int(block[2][3:])
            taken.update(range(start, end))
    return taken


def solve_calendar(goal, policy):
    match = re.search(r'Book a (\d+)-minute meeting titled "(.+?)" for (.+?)\. It may be on Monday (\S+) or Tuesday (\S+), ', goal)
    duration, title, names, days = int(match.group(1)), match.group(2), match.group(3).split(', '), [match.group(4), match.group(5)]
    obs = yield click('nav-people')
    links = {e['link'].removeprefix('Open '): e['id'] for e in obs['elements'] if e['id'].startswith('person-')}
    busy = {}
    for name in names:
        obs = yield click(links[name])
        busy[name] = table_rows(obs['text'], 'Day | From | To | What')
        obs = yield click('back')
    obs = yield click('nav-rooms')
    rooms = [(rid, int(seats)) for rid, _, seats, projector in table_rows(obs['text'], 'Room | Name | Seats | Projector')
             if projector == 'Yes' and int(seats) >= 3]
    bookings = {}
    for rid, _ in rooms:
        if policy == 'ignore-rooms':
            break
        obs = yield click('room-' + rid.lower())
        bookings[rid] = table_rows(obs['text'], 'Day | From | To')
        obs = yield click('back')
    choice = None
    for day in days:
        for start in range(9 * 60, 17 * 60 - duration + 1, 30):
            need = set(range(start, start + duration))
            if any(need & occupied(busy[n], day) for n in names):
                continue
            fits = sorted((seats, rid) for rid, seats in rooms if not need & occupied(bookings.get(rid, []), day))
            if fits:
                choice = (day, f'{start // 60:02d}:{start % 60:02d}', fits[0][1])
                break
        if choice:
            break
    obs = yield click('nav-new-booking')
    checks = {e['checkbox']: e['id'] for e in obs['elements'] if 'checkbox' in e}
    obs = yield fill('field-title', title)
    obs = yield fill('field-day', choice[0])
    obs = yield fill('field-start', choice[1])
    obs = yield fill('field-duration', str(duration))
    obs = yield fill('field-room', choice[2])
    for name in names:
        obs = yield click(checks[name])
    obs = yield click('btn-book')


def solve_tickets(goal, policy):
    product = re.search(r'Triage product (\w+)', goal).group(1)
    today = re.search(r'Today is (\S+?)\. ', goal).group(1)
    obs = yield click('nav-on-call')
    engineer = next(e for d, p, e in table_rows(obs['text'], 'Date | Product | Engineer') if d == today and p == product)
    obs = yield click('nav-tickets')
    obs = yield fill('field-product', product)
    obs = yield click('btn-apply')
    obs = yield click(next(e['id'] for e in obs['elements'] if e['id'].startswith('ticket-')))
    while True:
        status = re.search(r'Status: (\w+)\.', obs['text']).group(1)
        tags = [r[2] for r in table_rows(obs['text'], 'Time | From | Tag | Message')]
        outage = 'outage' in tags if policy == 'any-message' else tags[-1] == 'outage'
        if status in {'Open', 'Pending'} and outage:
            obs = yield fill('field-priority', 'P1')
            obs = yield fill('field-assignee', engineer)
            obs = yield click('btn-save')
        if not has(obs, 'next-item'):
            break
        obs = yield click('next-item')


BROWSER = {'invoices': solve_invoices, 'shop': solve_shop, 'calendar': solve_calendar, 'tickets': solve_tickets}


# ------------------------------------------------------------------ desktop solvers
def widget(layout, wid):
    return next(w for w in layout['widgets'] if w.get('id') == wid)


def tab_point(layout, key):
    tab = layout['tabs'][layout['tab_ids'].index(key)]
    return tab['x'] + tab['w'] // 2, tab['y'] + tab['h'] // 2


def row_point(table, index, offset_rows=0):
    return table['x'] + table['columns'][0][1] // 2, table['y'] + table['row_h'] * (1 + index - offset_rows) + table['row_h'] // 2


def entry_point(item):
    return item['x'] + item['label_w'] + item['w'] // 2, item['y'] + item['h'] // 2


def option_point(item, option):
    index = item['options'].index(option)
    return item['x'] + item['label_w'] + index * item['option_w'] + 40, item['y'] + item['h'] // 2


def button_point(item):
    return item['x'] + item['w'] // 2, item['y'] + item['h'] // 2


def tap(point):
    return ('click', {'x': point[0], 'y': point[1]})


def replace_text(item, text, select_all=True):
    actions = [tap(entry_point(item))]
    if select_all:
        actions.append(('key', {'key': 'ctrl+a'}))
    return actions + [('type', {'text': text})]


def solve_release(layout, goal, policy):
    files = widget(layout, 'files')
    notes = widget(layout, 'notes')['text']
    state = {row[0]: row[2] for row in files['rows']}
    if policy != 'ignore-notes':
        for name in re.findall(r'approval of (\S+) is withdrawn', notes):
            state[name] = 'withdrawn'
        for name in re.findall(r': (\S+) passed review and is now approved', notes):
            state[name] = 'approved'
    best = {}
    for name, revision, _, _ in files['rows']:
        document = name.rsplit('-r', 1)[0]
        if state[name] == 'approved' and int(revision) > best.get(document, (0, ''))[0]:
            best[document] = (int(revision), name)
    targets = {name for _, name in best.values()}
    actions = [tap(tab_point(layout, 'notes')), tap(tab_point(layout, 'files'))]
    visible, total = files['visible'], len(files['rows'])
    actions += [tap(row_point(files, i)) for i, row in enumerate(files['rows'][:visible]) if row[0] in targets]
    later = [i for i in range(visible, total) if files['rows'][i][0] in targets]
    if later:
        x, y = row_point(files, visible // 2)
        actions.append(('scroll', {'x': x, 'y': y, 'direction': 'down', 'clicks': 10}))
        actions += [tap(row_point(files, i, total - visible)) for i in later]
    return actions + [tap(button_point(widget(layout, 'publish')))]


def solve_ledger(layout, goal, policy):
    rules = widget(layout, 'rules')['text']
    opening = dict((name, int(value)) for name, value in re.findall(r'(\w+) (\d+)', rules.split('\n')[0].split(': ', 1)[1]))
    balance, seen, applied = dict(opening), set(), set()
    for tid, sender, receiver, amount, note in widget(layout, 'transfers')['rows']:
        if tid in seen and policy != 'apply-duplicates':
            continue
        seen.add(tid)
        reverses = re.fullmatch(r'reversal of (T\d+)', note)
        if reverses and reverses.group(1) not in applied:
            continue
        if balance[sender] >= int(amount):
            balance[sender] -= int(amount)
            balance[receiver] += int(amount)
            applied.add(tid)
    actions = [tap(tab_point(layout, 'rules')), tap(tab_point(layout, 'close'))]
    for name, value in balance.items():
        actions += replace_text(widget(layout, 'balance-' + name.lower()), str(value))
    return actions + [tap(button_point(widget(layout, 'post')))]


def solve_memo(layout, goal, policy):
    fields = {w['id']: w for w in layout['widgets'] if w.get('tab') == 'document' and w['kind'] in {'entry', 'radio', 'checks'}}
    values = {k: (list(w['value']) if isinstance(w['value'], list) else w['value']) for k, w in fields.items()}
    for _number, field, change, status, _ in sorted(widget(layout, 'requests')['rows'], key=lambda r: int(r[0])):
        if status != 'Approved':
            continue
        if field == 'distribution':
            verb, group = change.split(' ', 1)
            if verb == 'add' and group not in values['distribution']:
                values['distribution'].append(group)
            if verb == 'remove' and group in values['distribution']:
                values['distribution'].remove(group)
        else:
            values[field] = change
    actions = [tap(tab_point(layout, 'document'))]
    for key in ('title', 'owner', 'due', 'reviewer'):
        if values[key] != fields[key]['value']:
            actions += replace_text(fields[key], values[key], select_all=policy != 'append')
    if values['classification'] != fields['classification']['value']:
        actions.append(tap(option_point(fields['classification'], values['classification'])))
    for group in fields['distribution']['options']:
        if (group in values['distribution']) != (group in fields['distribution']['value']):
            actions.append(tap(option_point(fields['distribution'], group)))
    return actions + [tap(button_point(widget(layout, 'save')))]


def solve_export(layout, goal, policy):
    region = re.search(r'export only the (\w+) rows', goal).group(1)
    columns = re.search(r'with exactly the columns (.+?) \(no other column\)', goal).group(1).split(', ')
    filename = re.search(r'file name (\S+) \(no extension', goal).group(1)
    revenue = sum(int(units) * int(price) for r, _, units, price in widget(layout, 'sales')['rows'] if r == region)
    item = {w['id']: w for w in layout['widgets'] if w.get('tab') == 'export'}
    actions = [tap(tab_point(layout, 'export')), tap(option_point(item['region'], region))]
    for column in item['columns']['options']:
        if (column in columns) != (column in item['columns']['value']):
            actions.append(tap(option_point(item['columns'], column)))
    wanted_total = policy != 'no-total'
    if wanted_total != bool(item['total']['value']):
        actions.append(tap(option_point(item['total'], 'Include total row')))
    actions.append(tap(option_point(item['formats'], 'Text')))
    actions += replace_text(item['filename'], filename)
    actions += replace_text(item['checked'], str(revenue))
    return actions + [tap(button_point(item['export']))]


DESKTOP = {'release': solve_release, 'ledger': solve_ledger, 'memo': solve_memo, 'export': solve_export}


def desktop_actions(task, policy='reference'):
    return DESKTOP[task.initial['family']](task.initial['layout'], task.goal, policy)


def browser_solver(task, policy='reference'):
    return BROWSER[task.initial['family']](task.goal, policy)


# ------------------------------------------------------------------ offline browser
class Page(HTMLParser):
    BLOCKS = {'h1', 'h2', 'p', 'li', 'tr'}

    def __init__(self, text):
        super().__init__(convert_charrefs=True)
        self.lines, self.elements, self.forms = [], [], []
        self.block, self.cells, self.cell, self.open = None, None, None, []
        self.in_main = False
        self.form = None
        self.option_owner = None
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'main':
            self.in_main = True
        if tag == 'form':
            self.form = {'action': attrs['action'], 'method': attrs.get('method', 'get'), 'fields': []}
            self.forms.append(self.form)
        if self.in_main and tag in self.BLOCKS and self.block is None:
            self.block, self.buffer = tag, []
            if tag == 'tr':
                self.cells = []
        if self.block == 'tr' and tag in {'td', 'th'}:
            self.cell = []
        if tag == 'input':
            field = {'tag': 'input', 'type': attrs.get('type', 'text'), 'name': attrs.get('name'),
                     'value': attrs.get('value', ''), 'checked': 'checked' in attrs, 'id': attrs.get('data-id')}
            if self.form is not None:
                self.form['fields'].append(field)
            if field['id']:
                item = {'id': field['id'], field['type']: attrs.get('data-label', '')}
                if field['type'] == 'text':
                    item['value'] = field['value']
                else:
                    item['checked'] = field['checked']
                self.elements.append(item)
                field['element'] = item
        if tag == 'select':
            field = {'tag': 'select', 'name': attrs['name'], 'options': [], 'selected': None, 'id': attrs.get('data-id')}
            if self.form is not None:
                self.form['fields'].append(field)
            item = {'id': field['id'], 'select': attrs.get('data-label', ''), 'value': '', 'options': []}
            self.elements.append(item)
            field['element'] = item
            self.option_owner = field
        if tag == 'option' and self.option_owner is not None:
            self.option_owner['options'].append('')
            if 'selected' in attrs:
                self.option_owner['selected'] = len(self.option_owner['options']) - 1
        if tag in {'a', 'button'} and attrs.get('data-id'):
            item = {'id': attrs['data-id'], 'link' if tag == 'a' else 'button': ''}
            self.elements.append(item)
            self.open.append((tag, item, attrs.get('href'), self.form))

    def handle_endtag(self, tag):
        if tag == 'main':
            self.in_main = False
        if tag == 'form':
            self.form = None
        if tag == 'select' and self.option_owner is not None:
            field = self.option_owner
            field['element']['options'] = list(field['options'])
            index = field['selected'] if field['selected'] is not None else 0
            field['element']['value'] = field['options'][index] if field['options'] else ''
            field['value'] = field['element']['value']
            self.option_owner = None
        if self.block == 'tr' and tag in {'td', 'th'} and self.cell is not None:
            self.cells.append(' '.join(''.join(self.cell).split()))
            self.cell = None
        if tag in {'a', 'button'} and self.open and self.open[-1][0] == tag:
            _, item, href, form = self.open.pop()
            key = 'link' if tag == 'a' else 'button'
            item[key] = ' '.join(item[key].split())
            item['_href'], item['_form'] = href, form
        if tag == self.block:
            text = ' | '.join(self.cells) if tag == 'tr' else ' '.join(''.join(self.buffer).split())
            if text:
                self.lines.append(text)
            self.block = self.cells = None

    def handle_data(self, data):
        if self.option_owner is not None and self.option_owner['options']:
            self.option_owner['options'][-1] += data
        if self.block is not None:
            self.buffer.append(data)
            if self.cell is not None:
                self.cell.append(data)
        for _, item, _, _ in self.open:
            key = 'link' if 'link' in item else 'button'
            item[key] += data


class OfflineBrowser:
    """Navigates the worker's Site with the guest's link/form semantics; no JavaScript exists."""
    def __init__(self, spec):
        self.module = worker_module()
        self.site = self.module.Site(spec)
        self.go('/')

    def go(self, path):
        self.path = path
        self.page = Page(self.site.document(path))

    def observe(self):
        visible = [{k: v for k, v in e.items() if not k.startswith('_')} for e in self.page.elements]
        return {'page': self.path, 'text': '\n'.join(self.page.lines), 'elements': visible}

    def element(self, element_id):
        return next(e for e in self.page.elements if e['id'] == element_id)

    def act(self, kind, arguments):
        if kind == 'fill':
            item = self.element(arguments['field'])
            if 'select' in item:
                if arguments['value'] not in item['options']:
                    raise ValueError('not an option')
            item['value'] = arguments['value']
            return self.observe()
        item = self.element(arguments['target'])
        if 'checkbox' in item:
            item['checked'] = not item['checked']
        elif 'radio' in item:
            for form in self.page.forms:
                for field in form['fields']:
                    if field.get('element') is item:
                        for other in form['fields']:
                            if other.get('type') == 'radio' and other['name'] == field['name']:
                                other['element']['checked'] = False
            item['checked'] = True
        elif 'link' in item:
            self.go(item['_href'])
        else:
            form = item['_form']
            pairs = []
            for field in form['fields']:
                element = field.get('element')
                if field['tag'] == 'select':
                    pairs.append((field['name'], element['value']))
                elif field['type'] == 'hidden':
                    pairs.append((field['name'], field['value']))
                elif field['type'] == 'text':
                    pairs.append((field['name'], element['value']))
                elif element['checked']:
                    pairs.append((field['name'], field['value']))
            if form['method'] == 'get':
                self.go(form['action'] + '?' + urlencode(pairs))
            else:
                values = {}
                for name, value in pairs:
                    values.setdefault(name, []).append(value)
                self.go(self.site.post(form['action'], values))
        return self.observe()

    def export(self):
        return self.site.export()


def run_browser(task, policy='reference', limit=80):
    browser = OfflineBrowser(task.initial)
    solver = browser_solver(task, policy)
    observation = browser.observe()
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


# ------------------------------------------------------------------ offline desktop
class DesktopSim:
    """Coordinate-level model of the GTK fixture layout (no pixels) for fast host tests."""
    def __init__(self, spec):
        self.spec, self.layout, self.data = spec, spec['layout'], spec['data']
        self.tab = self.layout['tab_ids'][0]
        self.focus, self.selected, self.events = None, False, []
        self.values, self.offsets = {}, {}
        for item in self.layout['widgets']:
            if item['kind'] == 'entry':
                self.values[item['id']] = item['value']
            elif item['kind'] == 'radio':
                self.values[item['id']] = item['value']
            elif item['kind'] == 'checks':
                self.values[item['id']] = list(item['value'])
            elif item['kind'] == 'table' and item['check']:
                self.values[item['id']] = []
            if item['kind'] == 'table':
                self.offsets[item['id']] = 0.0
        self.worker = worker_module()

    def ordered(self, item, chosen):
        names = [r[0] for r in item['rows']] if item['kind'] == 'table' else item['options']
        return [n for n in names if n in chosen]

    def click(self, x, y):
        for key, tab in zip(self.layout['tab_ids'], self.layout['tabs'], strict=True):
            if tab['x'] <= x < tab['x'] + tab['w'] and tab['y'] <= y < tab['y'] + tab['h']:
                self.tab, self.focus = key, None
                return
        for item in self.layout['widgets']:
            if item['tab'] != self.tab:
                continue
            kind = item['kind']
            if kind == 'entry':
                left = item['x'] + item['label_w']
                if left <= x < left + item['w'] and item['y'] <= y < item['y'] + item['h']:
                    self.focus, self.selected = item['id'], False
                    return
            elif kind in {'radio', 'checks'}:
                for index, option in enumerate(item['options']):
                    left = item['x'] + item['label_w'] + index * item['option_w']
                    if left <= x < left + item['option_w'] - 10 and item['y'] <= y < item['y'] + item['h']:
                        if kind == 'radio':
                            self.values[item['id']] = option
                        else:
                            chosen = set(self.values[item['id']]) ^ {option}
                            self.values[item['id']] = self.ordered(item, chosen)
                        return
            elif kind == 'button':
                if item['x'] <= x < item['x'] + item['w'] and item['y'] <= y < item['y'] + item['h']:
                    self.record(item['action'])
                    return
            elif kind == 'table' and item['check']:
                top = item['y'] + item['row_h']
                width = item['columns'][0][1]
                if item['x'] <= x < item['x'] + width and top <= y < top + item['visible'] * item['row_h']:
                    index = int((y - top + self.offsets[item['id']]) // item['row_h'])
                    if index < len(item['rows']):
                        chosen = set(self.values[item['id']]) ^ {item['rows'][index][0]}
                        self.values[item['id']] = self.ordered(item, chosen)
                    return

    def record(self, action):
        values = json.loads(json.dumps(self.values))
        event = {'action': action, 'values': values, 'number': len(self.events) + 1}
        if self.data['family'] == 'export':
            event['artifacts'] = self.worker.desktop_artifacts(self.data, values)
        self.events.append(event)

    def act(self, kind, arguments):
        if kind == 'click':
            self.click(arguments['x'], arguments['y'])
        elif kind == 'key' and arguments['key'] == 'ctrl+a' and self.focus:
            self.selected = True
        elif kind == 'type' and self.focus:
            current = '' if self.selected else self.values[self.focus]
            self.values[self.focus], self.selected = (current + arguments['text'])[:256], False
        elif kind == 'scroll':
            for item in self.layout['widgets']:
                top = item['y'] + item.get('row_h', 0)
                if (item['kind'] == 'table' and item['tab'] == self.tab and top <= arguments['y']
                        < top + item['visible'] * item['row_h']):
                    page = item['visible'] * item['row_h']
                    step = page ** (2 / 3) * (1 if arguments['direction'] == 'down' else -1)
                    limit = max(0, (len(item['rows']) - item['visible']) * item['row_h'])
                    self.offsets[item['id']] = min(limit, max(0, self.offsets[item['id']] + step * arguments['clicks']))

    def export(self):
        from ai4swe.schema import canonical
        return {'values': json.loads(json.dumps(self.values)), 'events': json.loads(json.dumps(self.events)),
                'data_sha256': hashlib.sha256(canonical(self.data).encode()).hexdigest()}


def run_desktop(task, policy='reference', actions=None):
    sim = DesktopSim(task.initial)
    for kind, arguments in (desktop_actions(task, policy) if actions is None else actions):
        sim.act(kind, arguments)
    return sim.export()


# ------------------------------------------------------------------ scripted VM provider support
class VisualSolver:
    """Drives a browser solver through screenshot-only coordinate actions (``ui-2-visual``).

    A scripted solver cannot read pixels, so it uses the controller-only element boxes that the guest
    adds to observations during the zero-inference self-test. Model trials never receive them.
    """
    SCREEN = (1920, 1080)

    def __init__(self, task, policy='reference'):
        self.generator, self.started, self.step = browser_solver(task, policy), False, None

    @staticmethod
    def semantic(observation):
        view = observation.get('controller_view')
        if not isinstance(view, dict):
            raise ValueError('browser-visual self-test needs the controller-only view')
        return {'observation_id': observation.get('observation_id'), 'page': view['page'], 'text': view['text'],
                'elements': view['elements'], 'viewport': view.get('viewport') or [0, 0, *VisualSolver.SCREEN]}

    def locate(self, view, element_id):
        """Click the element's centre if it is inside the page viewport (screen pixels), else scroll toward it."""
        item = next(e for e in view['elements'] if e['id'] == element_id)
        x, y, w, h = item['box']
        vx, vy, vw, vh = view['viewport']
        cx, cy = x + w // 2, y + h // 2
        middle = (vx + vw // 2, vy + vh // 2)
        if cy >= vy + vh - 5:
            return item, ('desktop.scroll', {'x': middle[0], 'y': middle[1], 'direction': 'down', 'clicks': 3})
        if cy < vy + 5:
            return item, ('desktop.scroll', {'x': middle[0], 'y': middle[1], 'direction': 'up', 'clicks': 3})
        return item, ('desktop.click', {'x': min(max(cx, 0), self.SCREEN[0] - 1), 'y': cy})

    def plan(self, view):
        """The next coordinate action of the current semantic step, or None when that step is complete.

        The step's script is fixed when it starts (after any scrolling that brings the target into view),
        so a click that navigates away is complete without looking for its target on the new page.
        """
        kind, arguments, remaining = self.step
        if remaining is None:
            item, move = self.locate(view, arguments['target' if kind == 'click' else 'field'])
            if move[0] == 'desktop.scroll':
                return move
            value = arguments.get('value')
            if kind == 'click':
                remaining = [move]
            elif 'select' in item:
                remaining = [move, ('desktop.key', {'key': 'Home'})]
                remaining += [('desktop.key', {'key': 'Down'})] * item['options'].index(value)
                remaining += [('desktop.key', {'key': 'Return'})]
            else:
                remaining = [move, ('desktop.key', {'key': 'ctrl+a'}),
                             ('desktop.type', {'text': value}) if value else ('desktop.key', {'key': 'BackSpace'})]
            self.step[2] = remaining
        return remaining.pop(0) if remaining else None

    def next(self, observation):
        view = self.semantic(observation)
        while True:
            if self.step is None:
                try:
                    kind, arguments = next(self.generator) if not self.started else self.generator.send(view)
                except StopIteration:
                    return None
                self.started, self.step = True, [kind, arguments, None]
            action = self.plan(view)
            if action is not None:
                return action
            self.step = None


class ScriptedSolver:
    """Turns a solver into one JSON action per controller turn, using only the latest observation."""
    def __init__(self, task, policy='reference'):
        self.task, self.policy, self.domain = task, policy, task.domain
        self.started = False
        self.visual = VisualSolver(task, policy) if task.suite == 'ui-2-visual' else None
        if self.visual is None and self.domain == 'browser':
            self.generator = browser_solver(task, policy)
        elif self.visual is None:
            self.queue = list(desktop_actions(task, policy))

    def next(self, observation):
        """Return (tool, arguments) or None when finished. ``observation`` is the latest result."""
        if self.visual is not None:
            return self.visual.next(observation)
        if self.domain == 'browser':
            try:
                kind, arguments = next(self.generator) if not self.started else self.generator.send(observation)
            except StopIteration:
                return None
            self.started = True
            return 'browser.' + kind, arguments
        if not self.queue:
            return None
        kind, arguments = self.queue.pop(0)
        return 'desktop.' + kind, arguments
