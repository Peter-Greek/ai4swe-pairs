"""Disposable guest environments for UI-2 fixtures. No host UI/input/screenshot APIs exist here.

Browser observations are DOM text plus element IDs (browser-semantic) or, for the opt-in
``ui-2-visual`` tasks, only PNG pixels of the real Chromium window (browser-visual); desktop
observations are PNG pixels of a native GTK application. Screenshot paths and hashes are controller evidence under ``_evidence``
and are stripped from the model-visible message by ``vm_ui.observation_message``.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import secrets
import time
from pathlib import Path

from . import ui2_oracle, ui3_oracle, ui4_oracle, vm
from .schema import write_json
from .vm_ui import GEOMETRY, stop_owned

WORKER = '/opt/ai4swe/ui2-worker.py'
KEYS = ['Tab', 'shift+Tab', 'Return', 'BackSpace', 'Delete', 'Home', 'End', 'Left', 'Right', 'Up', 'Down',
        'ctrl+a', 'space', 'Page_Up', 'Page_Down', 'Escape']
ELEMENT_ID = re.compile(r'[a-z0-9][a-z0-9-]{0,63}')
SUITES = {'ui-2', 'ui-2-visual', 'ui-3', 'ui-4'}
VISUAL = {'desktop-visual', 'browser-visual'}
# Set only by `suite self-test` for its scripted solver; model trials refuse to start with it set.
CONTROLLER_VIEW = 'AI4SWE_UI2_CONTROLLER_VIEW'
# Guest VM window (minutes) and worker lifetime (seconds): screenshot-only trials run up to 1,500 s.
MINUTES, VISUAL_MINUTES = 17, 28
# UI-3 (browser frontier tier) workflows run up to 1,800 s.
UI3_MINUTES = 34
# UI-4 (second browser frontier design) workflows run up to 3,000 s.
UI4_MINUTES = 54


def worker_bytes():
    return (Path(__file__).parent / 'assets/vm-ui2-worker.py').read_bytes()


def worker_hash():
    return hashlib.sha256(worker_bytes()).hexdigest()


class VM2Environment:
    def __init__(self, task, root):
        if task.suite not in SUITES or task.domain not in {'browser', 'desktop'}:
            raise ValueError('Only versioned UI-2 synthetic fixtures are admitted')
        if task.suite in {'ui-3', 'ui-4'} and (task.domain != 'browser' or task.initial.get('modality')):
            raise ValueError(f'{task.suite} admits only semantic browser tasks')
        if task.suite == 'ui-2-visual' and (task.domain != 'browser' or task.initial.get('modality') != 'browser-visual'):
            raise ValueError('ui-2-visual admits only screenshot-only browser tasks')
        self.task, self.root = task, Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.run, self.seq, self.latest, self.elements = None, 0, None, {}
        self.nonce = secrets.token_hex(24)
        if task.suite == 'ui-2-visual':
            self.modality = 'browser-visual'
        else:
            self.modality = 'browser-semantic' if task.domain == 'browser' else 'desktop-visual'
        self.controller_view = self.modality == 'browser-visual' and os.environ.get(CONTROLLER_VIEW) == '1'

    @property
    def tools(self):
        identity = {'observation_id': 'the observation_id of the latest observation'}
        if self.modality == 'browser-semantic':
            return {'browser.observe': {},
                    'browser.click': {**identity, 'target': 'id of a link, button, checkbox or radio listed in the latest '
                                      'observation elements'},
                    'browser.fill': {**identity, 'field': 'id of a text field or select listed in the latest observation',
                                     'value': 'text (<=256 characters); for a select, exactly one of its options'}}
        point = {'x': f'integer 0..{GEOMETRY[0] - 1}', 'y': f'integer 0..{GEOMETRY[1] - 1}'}
        return {'desktop.observe': {},
                'desktop.click': {**identity, **point},
                'desktop.type': {**identity, 'text': 'text typed at the keyboard focus (1..256 characters)'},
                'desktop.key': {**identity, 'key': KEYS},
                'desktop.scroll': {**identity, **point, 'direction': ['up', 'down'], 'clicks': 'integer 1..10 wheel steps'},
                'desktop.note': {'text': 'facts to remember (1..1000 characters); stays in your conversation, changes '
                                 'nothing on screen; only the newest screenshot is shown to you'}}

    def prepare(self):
        started = time.monotonic()
        from .ui_deps import stage
        packages = stage() if self.modality in VISUAL else []
        minutes = (VISUAL_MINUTES if self.modality == 'browser-visual'
                   else UI3_MINUTES if self.task.suite == 'ui-3'
                   else UI4_MINUTES if self.task.suite == 'ui-4' else MINUTES)
        state = vm.start(vm.home(), 'trial', minutes=minutes, profile='interactive', accelerator='whpx', slot='ui')
        self.run = state['run']
        write_json(self.root / 'vm.json', {'run': self.run, 'nonce': self.nonce, 'modality': self.modality,
            'controller_view': self.controller_view,
            'worker_sha256': worker_hash(), 'geometry': GEOMETRY, 'network': state['network'], 'suite': self.task.suite,
            'baseline': json.loads((vm.home() / 'baseline.json').read_text())['sha256']})
        spec = {**self.task.initial, 'modality': self.modality, 'nonce': self.nonce}
        if self.controller_view:
            spec['controller_view'] = True
        # Expected values, oracle code, references and other attempts never enter this packet.
        code = ('from pathlib import Path\nimport json,os,pwd,subprocess,base64,hashlib\n'
                "root=Path('/run/ai4swe-ui'); root.mkdir(mode=0o755,exist_ok=True)\n"
                "work=root/'work'; work.mkdir(mode=0o700,exist_ok=True)\n"
                "account=pwd.getpwnam('research'); os.chown(work,account.pw_uid,account.pw_gid)\n"
                f"Path({WORKER!r}).write_bytes({worker_bytes()!r})\n"
                f"Path({WORKER!r}).chmod(0o755)\n"
                f"(root/'public.json').write_text({json.dumps(spec)!r})\n"
                "token=__import__('secrets').token_hex(32); (root/'rpc-token').write_text(token)\n"
                "(root/'rpc-token').chmod(0o600)\n"
                f'packages={packages!r}\n'
                "for package in packages:\n"
                " data=base64.b64decode(package['data']); assert hashlib.sha256(data).hexdigest()==package['sha256']\n"
                " path=root/package['name']; path.write_bytes(data)\n"
                " subprocess.run(['dpkg-deb','--extract',str(path),'/'],check=True,capture_output=True,timeout=15)\n"
                "args=['sudo','-u','research','env','XDG_RUNTIME_DIR=/run/user/1001',"
                "'DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1001/bus','systemd-run','--user','--quiet',"
                f"'--unit=ai4swe-ui','--collect','-p','RuntimeMaxSec={minutes * 60 - 60}','-p','KillMode=control-group',"
                "'-p','MemoryMax=2147483648','-p','CPUQuota=200%','-p','TasksMax=128',"
                "'/usr/bin/env','AI4SWE_UI_TOKEN='+token,'DISPLAY=:99','/usr/bin/python3',"
                f"{WORKER!r},'serve']\n"
                "r=subprocess.run(args,capture_output=True,text=True,timeout=15); print(json.dumps({'exit':r.returncode,'error':r.stderr[-1000:]}))\n")
        deadline = time.monotonic() + 90
        installed = False
        while time.monotonic() < deadline:
            try:
                result = vm.ssh(vm.home(), 'sudo python3 -', data=code, timeout=25, slot='ui', input_limit=2_000_000)
                if result['exit_code'] == 0:
                    report = json.loads(result['stdout'])
                    if report['exit']:
                        raise RuntimeError('UI-2 fixture installation failed: ' + report['error'])
                    installed = True
                    break
            except (TimeoutError, OSError):
                pass  # No model delivery exists; only wait for SSH boot.
            time.sleep(.5)
        if not installed:
            raise RuntimeError('Action VM did not boot its trusted fixture')
        ready_code = ('import socket,time\nend=time.monotonic()+30\n'
                      'while time.monotonic()<end:\n'
                      ' s=socket.socket(); result=s.connect_ex(("127.0.0.1",8766)); s.close()\n'
                      ' if result==0: break\n'
                      ' time.sleep(.2)\n'
                      'else: raise RuntimeError("UI service did not become ready")\n'
                      'time.sleep(1.0)\n')
        ready = vm.ssh(vm.home(), 'sudo python3 -', data=ready_code, timeout=35, slot='ui')
        if ready['exit_code']:
            raise RuntimeError('Native browser/desktop fixture did not become ready')
        self.initial_observation = self.rpc({'kind': 'observe'})
        self.setup_seconds = time.monotonic() - started
        write_json(self.root / 'setup.json', {'seconds': self.setup_seconds, 'modality': self.modality,
                                             'geometry': GEOMETRY, 'worker_sha256': worker_hash(), 'suite': self.task.suite})

    def rpc(self, action):
        state = vm.active(vm.home(), 'ui')
        if not state or not state.get('running') or state['run'] != self.run or state['mode'] != 'trial':
            raise RuntimeError('Bound action VM unavailable; host fallback is forbidden')
        self.seq += 1
        packet = {'nonce': self.nonce, 'seq': self.seq, 'action': action}
        result = vm.ssh(vm.home(), 'sudo /usr/bin/python3 ' + WORKER + ' rpc', data=json.dumps(packet),
                        timeout=30, output_limit=2_000_000, slot='ui')
        if result['exit_code']:
            raise RuntimeError('Guest action delivery failed; preserved without automatic retry')
        envelope = json.loads(result['stdout'])
        if not envelope.get('ok'):
            raise ValueError(envelope.get('error', 'Guest rejected action'))
        if envelope['seq'] != self.seq:
            raise ValueError('Action sequence mismatch')
        value = envelope['value']
        if 'controller_view' in value and not self.controller_view:
            raise ValueError('Controller-only view returned to a model trial')
        if 'png' in value:
            data = base64.b64decode(value.pop('png'), validate=True)
            if len(data) > 700000 or data[:8] != b'\x89PNG\r\n\x1a\n':
                raise ValueError('Invalid virtual display image')
            self.latest = value['observation_id']
            self.elements = {e['id']: e for e in value.get('elements', []) if isinstance(e, dict) and 'id' in e}
            path = self.root / 'screens' / f'{self.seq:04d}.png'
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(data)
            value['_evidence'] = {'screenshot_sha256': hashlib.sha256(data).hexdigest(), 'screenshot_path': str(path),
                                  'image_input': self.modality in VISUAL}
        return value

    def act(self, name, arguments, timeout=15):
        if name not in self.tools or not isinstance(arguments, dict) or set(arguments) != set(self.tools[name]):
            raise ValueError('Action or arguments outside the fixed guest tool schema')
        if name.endswith('.observe'):
            return self.rpc({'kind': 'observe'})
        if name == 'desktop.note':
            # Controller-local scratchpad: no guest action, no new screenshot; the latest one stays attached.
            text = arguments['text']
            if not isinstance(text, str) or not 0 < len(text) <= 1000:
                raise ValueError('A note must be 1..1000 characters of text')
            return {'noted': True, 'observation_id': self.latest}
        if arguments.get('observation_id') != self.latest:
            raise ValueError('Stale observation; use the latest observation_id or observe again')
        kind = name.split('.')[1]
        if self.modality == 'browser-semantic':
            key = arguments['target' if kind == 'click' else 'field']
            if not isinstance(key, str) or not ELEMENT_ID.fullmatch(key) or key not in self.elements:
                raise ValueError('Unknown element id; use an id listed in the latest observation')
            if kind == 'fill' and (not isinstance(arguments['value'], str) or len(arguments['value']) > 256):
                raise ValueError('Value must be text of at most 256 characters')
        elif kind in {'click', 'scroll'}:
            x, y = arguments['x'], arguments['y']
            if type(x) is not int or type(y) is not int or not (0 <= x < GEOMETRY[0] and 0 <= y < GEOMETRY[1]):
                raise ValueError('Coordinates outside virtual display')
        return self.rpc({'kind': kind, **arguments})

    def verify(self, timeout=20):
        state = self.rpc({'kind': 'export'})
        write_json(self.root / 'export.json', state)
        module = {'ui-3': ui3_oracle, 'ui-4': ui4_oracle}.get(self.task.suite, ui2_oracle)
        return module.grade(self.task, state)

    def close(self):
        if self.run:
            stop_owned(self.run)
