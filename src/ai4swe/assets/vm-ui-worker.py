"""Trusted synthetic UI server. Runs only in a clean, no-egress action VM."""
import base64
import csv
import hashlib
import hmac
import html
import io
import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer
from pathlib import Path
from urllib.request import ProxyHandler, Request, build_opener

ROOT = Path('/run/ai4swe-ui')
WIDTH, HEIGHT = 1920, 1080
KEYS = {'Tab', 'Return', 'BackSpace', 'Delete', 'Home', 'End', 'Left', 'Right', 'Up', 'Down', 'ctrl+a', 'space'}


def exports(values):
    stream = io.StringIO(newline='')
    csv.writer(stream, lineterminator='\n').writerows([['field', 'value'], *values.items()])
    return {'report.csv': stream.getvalue(), 'report.txt': '\n'.join(k + ': ' + v for k, v in values.items()) + '\n'}


class Fixture:
    def __init__(self, spec):
        self.spec, self.saved, self.last_saved = spec, False, {}
        self.sequence, self.observation = 0, None
        self.source_hash = hashlib.sha256(spec['source'].encode()).hexdigest()
        self.env = {**os.environ, 'DISPLAY': ':99'}
        self.entries = {}
        self.values = {k: '' for k in spec['fields']}

    def gtk(self):
        import gi
        gi.require_version('Gtk', '3.0')
        from gi.repository import GLib, Gtk
        self.GLib = GLib
        win = Gtk.Window(title='AI4SWE synthetic desktop')
        win.set_decorated(False)
        win.set_default_size(WIDTH, HEIGHT)
        win.move(0, 0)
        fixed = Gtk.Fixed()
        win.add(fixed)
        title = Gtk.Label(label=self.spec['title'] + '  |  Synthetic desktop fixture')
        title.set_name('fixture-title')
        fixed.put(title, 35, 22)
        text = Gtk.TextView(editable=False, cursor_visible=False, monospace=True)
        text.get_buffer().set_text('SOURCE (read only)\n\n' + self.spec['source'])
        scroll = Gtk.ScrolledWindow()
        scroll.set_size_request(1210, 345)
        scroll.add(text)
        fixed.put(scroll, 35, 65)
        for i, name in enumerate(self.spec['fields']):
            label = Gtk.Label(label=name)
            fixed.put(label, 40, 445 + i * 70)
            entry = Gtk.Entry()
            entry.set_size_request(890, 40)
            entry.set_max_length(256)
            fixed.put(entry, 260, 432 + i * 70)
            self.entries[name] = entry
        button = Gtk.Button(label='Save')
        button.set_size_request(180, 48)
        fixed.put(button, 40, 700)
        self.status = Gtk.Label(label='Not saved')
        fixed.put(self.status, 260, 715)

        def save(_):
            self.values = {k: v.get_text() for k, v in self.entries.items()}
            self.last_saved, self.saved = dict(self.values), True
            self.status.set_text('Saved. CSV and text exports are ready.')
        button.connect('clicked', save)
        css = Gtk.CssProvider()
        css.load_from_data(b'* { font-size: 18px; } textview { font-size: 18px; } #fixture-title { font-size: 25px; font-weight: bold; }')
        from gi.repository import Gdk
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        win.connect('destroy', Gtk.main_quit)
        win.show_all()
        self.window = win
        return Gtk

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

    def browser(self):
        os.environ['PLAYWRIGHT_BROWSERS_PATH'] = '/opt/ai4swe/browsers'
        sys.path.insert(0, '/opt/ai4swe/browser/lib/python3.12/site-packages')
        from playwright.sync_api import sync_playwright
        self.pw = sync_playwright().start()
        self.browser_process = self.pw.chromium.launch(headless=False,
            env=self.env, args=['--kiosk', '--window-position=0,0', f'--window-size={WIDTH},{HEIGHT}'],
            chromium_sandbox=True)
        context = self.browser_process.new_context(viewport={'width': WIDTH, 'height': HEIGHT},
            service_workers='block', accept_downloads=False, permissions=[])
        self.page = context.new_page()
        fields = ''.join(f'<label>{html.escape(k)}<input name="{html.escape(k)}" autocomplete="off"></label>'
                         for k in self.spec['fields'])
        document = ('<!doctype html><html><meta charset="utf-8"><title>Synthetic browser fixture</title>'
            '<style>body{font:20px sans-serif;padding:24px;background:#f5f7fb}pre{font:19px monospace;'
            'background:white;padding:20px}label{display:block;margin:12px}input{font:22px monospace;'
            'width:750px;margin-left:20px}button{font:22px sans-serif;padding:12px 28px;margin:8px}'
            '#form{display:none}</style><h1>' + html.escape(self.spec['title']) + '</h1>'
            '<button onclick="show(\'source\')">Source</button><button onclick="show(\'form\')">Form</button>'
            '<section id="source"><pre>' + html.escape(self.spec['source']) + '</pre></section>'
            '<section id="form">' + fields + '<button onclick="save()">Save</button><p id="status">Not saved</p></section>'
            '<script>function show(id){for(const s of document.querySelectorAll("section"))s.style.display=s.id===id?"block":"none"}'
            'async function save(){const data=Object.fromEntries([...document.querySelectorAll("input")].map(e=>[e.name,e.value]));'
            'await fetch("/save",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)});'
            'document.querySelector("#status").textContent="Saved. Exports ready."}</script></html>')
        owner = self

        class Site(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                if self.path not in {'/', '/favicon.ico'}:
                    self.send_error(404)
                    return
                data = document.encode() if self.path == '/' else b''
                self.send_response(200)
                self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.send_header('Content-Length', str(len(data)))
                self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'unsafe-inline'; frame-src 'none'; object-src 'none'; base-uri 'none'")
                self.end_headers()
                self.wfile.write(data)

            def do_POST(self):
                if self.path != '/save' or int(self.headers.get('Content-Length', '0')) > 4000:
                    self.send_error(400)
                    return
                values = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                if set(values) != set(owner.spec['fields']) or any(not isinstance(v, str) or len(v) > 256 for v in values.values()):
                    self.send_error(400)
                    return
                owner.last_saved, owner.saved = values, True
                self.send_response(204)
                self.end_headers()
        self.site = ThreadingHTTPServer(('127.0.0.1', 0), Site)
        threading.Thread(target=self.site.serve_forever, daemon=True).start()
        self.origin = 'http://127.0.0.1:' + str(self.site.server_port)
        self.denied = []

        def route(request):
            if request.request.url.split('?', 1)[0] in {self.origin + '/', self.origin + '/save', self.origin + '/favicon.ico'}:
                request.continue_()
            else:
                self.denied.append(request.request.url.split(':', 1)[0])
                request.abort()
        context.route('**/*', route)
        context.on('page', lambda p: p.close() if p != self.page else None)
        self.page.goto(self.origin + '/', wait_until='networkidle')

    def snapshot(self):
        path = ROOT / 'work/screen.png'
        subprocess.run(['scrot', '-z', '-o', str(path)], env=self.env, check=True,
                       capture_output=True, timeout=8)
        data = path.read_bytes()
        if len(data) > 700000 or data[:8] != b'\x89PNG\r\n\x1a\n':
            raise RuntimeError('Screenshot exceeds protocol bounds')
        return base64.b64encode(data).decode()

    def observe(self):
        import uuid
        self.observation = uuid.uuid4().hex
        result = {'observation_id': self.observation, 'width': WIDTH, 'height': HEIGHT,
                  'modality': self.spec['modality'], 'png': self.snapshot()}
        if self.spec['modality'] == 'browser-semantic':
            result['text'] = self.page.locator('body').inner_text(timeout=3000)
            result['fields'] = {k: self.page.locator('input[name="' + k + '"]').input_value() for k in self.spec['fields']}
        return result

    def action(self, action):
        kind = action['kind']
        if kind == 'observe':
            return self.observe()
        if kind == 'export':
            values = ({k: v.get_text() for k, v in self.entries.items()} if self.spec['modality'] == 'desktop-visual'
                      else {k: self.page.locator('input[name="' + k + '"]').input_value() for k in self.spec['fields']})
            return {'saved': self.saved, 'values': values, 'last_saved': self.last_saved,
                    'source_sha256': self.source_hash, 'artifacts': exports(self.last_saved)}
        if action.get('observation_id') != self.observation or not self.observation:
            raise ValueError('Stale observation; observe before acting')
        if self.spec['modality'] == 'browser-semantic':
            if kind == 'fill' and action.get('field') in self.spec['fields']:
                value = action['value']
                if not isinstance(value, str) or len(value) > 256:
                    raise ValueError('Text bound exceeded')
                self.page.locator('input[name="' + action['field'] + '"]').fill(value, timeout=3000)
            elif kind == 'click' and action.get('target') in {'Source', 'Form', 'Save'}:
                self.page.get_by_role('button', name=action['target'], exact=True).click(timeout=3000)
                self.page.wait_for_timeout(100)
            else:
                raise ValueError('Unknown browser action/target')
        elif kind == 'click':
            x, y = action.get('x'), action.get('y')
            if type(x) is not int or type(y) is not int or not 0 <= x < WIDTH or not 0 <= y < HEIGHT:
                raise ValueError('Coordinates outside virtual display')
            subprocess.run(['xdotool', 'mousemove', str(x), str(y), 'click', '1'], env=self.env, check=True, timeout=5)
        elif kind == 'type':
            text = action['text']
            if not isinstance(text, str) or len(text) > 256 or any(ord(c) < 32 for c in text):
                raise ValueError('Invalid text bound or control characters')
            subprocess.run(['xdotool', 'type', '--clearmodifiers', '--delay', '0', '--', text], env=self.env, check=True, timeout=5)
        elif kind == 'key' and action.get('key') in KEYS:
            subprocess.run(['xdotool', 'key', '--clearmodifiers', action['key']], env=self.env, check=True, timeout=5)
        else:
            raise ValueError('Unknown virtual-desktop action')
        time.sleep(.12)
        return self.observe()


def serve():
    spec = json.loads((ROOT / 'public.json').read_text())
    fixture = Fixture(spec)
    subprocess.Popen(['Xvfb', ':99', '-screen', '0', f'{WIDTH}x{HEIGHT}x24', '-nolisten', 'tcp', '-noreset'],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(50):
        if Path('/tmp/.X11-unix/X99').exists():
            break
        time.sleep(.1)
    token = os.environ['AI4SWE_UI_TOKEN']

    class RPC(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            result = {}
            try:
                if not hmac.compare_digest(self.headers.get('X-Fixture-Token', ''), token):
                    raise ValueError('Invalid fixture identity')
                size = int(self.headers.get('Content-Length', '0'))
                if not 0 < size <= 8192:
                    raise ValueError('Request bound exceeded')
                packet = json.loads(self.rfile.read(size))
                if packet['nonce'] != spec['nonce'] or packet['seq'] != fixture.sequence + 1:
                    raise ValueError('Wrong trial identity or replay')
                fixture.sequence += 1
                action = packet['action']
                if spec['modality'] == 'desktop-visual' and action.get('kind') == 'export':
                    value = fixture.on_gtk(lambda: fixture.action(action))
                else:
                    value = fixture.action(action)
                result = {'ok': True, 'value': value, 'seq': fixture.sequence}
            except Exception as exc:
                result = {'ok': False, 'error': type(exc).__name__ + ': ' + str(exc)[:300]}
            data = json.dumps(result).encode()
            self.send_response(200)
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)
    server = HTTPServer(('127.0.0.1', 8766), RPC)
    if spec['modality'] == 'desktop-visual':
        gtk = fixture.gtk()
        threading.Thread(target=server.serve_forever, daemon=True).start()
        gtk.main()
    else:
        fixture.browser()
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
