"""Disposable guest UI environments. No host UI/input/screenshot APIs exist here."""
from __future__ import annotations

import base64
import hashlib
import json
import secrets
import time
from pathlib import Path

from . import vm
from .schema import write_json

WORKER = '/opt/ai4swe/ui-worker.py'
GEOMETRY = (1920, 1080)
KEYS = ['Tab', 'Return', 'BackSpace', 'Delete', 'Home', 'End', 'Left', 'Right', 'Up', 'Down', 'ctrl+a', 'space']


def worker_bytes():
    return (Path(__file__).parent / 'assets/vm-ui-worker.py').read_bytes()


def worker_hash():
    return hashlib.sha256(worker_bytes()).hexdigest()


def stop_owned(run):
    state = vm.active(vm.home(), 'ui')
    if state and state.get('running') and state['run'] == str(run):
        vm.request(vm.home(), 'stop', slot='ui')
        end = time.monotonic() + 50
        while time.monotonic() < end:
            if not vm.active(vm.home(), 'ui').get('running'):
                return
            time.sleep(.25)
        raise RuntimeError('Owned action VM did not stop; no later trial admitted')


class VMEnvironment:
    def __init__(self, task, root):
        if task.suite != 'ui-1' or task.domain not in {'browser', 'desktop'}:
            raise ValueError('Only versioned synthetic UI fixtures are admitted')
        self.task, self.root = task, Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.run = None
        self.seq = 0
        self.latest = None
        self.nonce = secrets.token_hex(24)
        self.modality = 'browser-semantic' if task.domain == 'browser' else 'desktop-visual'

    @property
    def tools(self):
        identity = {'observation_id': 'the latest observation_id returned by this task'}
        if self.task.domain == 'browser':
            return {'browser.observe': {}, 'browser.fill': {**identity, 'field': list(self.task.fields), 'value': 'text'},
                    'browser.click': {**identity, 'target': ['Source', 'Form', 'Save']}}
        return {'desktop.observe': {}, 'desktop.click': {**identity, 'x': f'integer 0..{GEOMETRY[0] - 1}',
                                                       'y': f'integer 0..{GEOMETRY[1] - 1}'},
                'desktop.type': {**identity, 'text': 'text <=256 characters'},
                'desktop.key': {**identity, 'key': KEYS}}

    def prepare(self):
        started = time.monotonic()
        from .ui_deps import stage
        packages = stage() if self.task.domain == 'desktop' else []
        state = vm.start(vm.home(), 'trial', minutes=12, profile='interactive', accelerator='whpx', slot='ui')
        self.run = state['run']
        write_json(self.root / 'vm.json', {'run': self.run, 'nonce': self.nonce, 'modality': self.modality,
            'worker_sha256': worker_hash(), 'geometry': GEOMETRY, 'network': state['network'],
            'baseline': json.loads((vm.home() / 'baseline.json').read_text())['sha256']})
        spec = {**self.task.initial, 'modality': self.modality, 'nonce': self.nonce}
        # Expected values, reference code, private cases and histories never enter this packet.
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
                "'--unit=ai4swe-ui','--collect','-p','RuntimeMaxSec=660','-p','KillMode=control-group',"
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
                        raise RuntimeError('UI fixture installation failed: ' + report['error'])
                    installed = True
                    break
            except (TimeoutError, OSError):
                pass  # No model delivery exists; only wait for SSH boot.
            time.sleep(.5)
        if not installed:
            raise RuntimeError('Action VM did not boot its trusted fixture')
        ready_code = ('import socket,time\nend=time.monotonic()+25\n'
                      'while time.monotonic()<end:\n'
                      ' s=socket.socket(); result=s.connect_ex(("127.0.0.1",8766)); s.close()\n'
                      ' if result==0: break\n'
                      ' time.sleep(.2)\n'
                      'else: raise RuntimeError("UI service did not become ready")\n'
                      'time.sleep(.5)\n')
        ready = vm.ssh(vm.home(), 'sudo python3 -', data=ready_code, timeout=30, slot='ui')
        if ready['exit_code']:
            raise RuntimeError('Native browser/desktop fixture did not become ready')
        self.initial_observation = self.rpc({'kind': 'observe'})
        self.setup_seconds = time.monotonic() - started
        write_json(self.root / 'setup.json', {'seconds': self.setup_seconds, 'modality': self.modality,
                                             'geometry': GEOMETRY, 'worker_sha256': worker_hash()})

    def rpc(self, action):
        state = vm.active(vm.home(), 'ui')
        if not state or not state.get('running') or state['run'] != self.run or state['mode'] != 'trial':
            raise RuntimeError('Bound action VM unavailable; host fallback is forbidden')
        self.seq += 1
        packet = {'nonce': self.nonce, 'seq': self.seq, 'action': action}
        result = vm.ssh(vm.home(), 'sudo /usr/bin/python3 ' + WORKER + ' rpc', data=json.dumps(packet),
                        timeout=25, output_limit=2_000_000, slot='ui')
        if result['exit_code']:
            raise RuntimeError('Guest action delivery failed; preserved without automatic retry')
        envelope = json.loads(result['stdout'])
        if not envelope.get('ok'):
            raise ValueError(envelope.get('error', 'Guest rejected action'))
        if envelope['seq'] != self.seq:
            raise ValueError('Action sequence mismatch')
        value = envelope['value']
        if 'png' in value:
            data = base64.b64decode(value.pop('png'), validate=True)
            if len(data) > 700000 or data[:8] != b'\x89PNG\r\n\x1a\n':
                raise ValueError('Invalid virtual display image')
            self.latest = value['observation_id']
            path = self.root / 'screens' / f'{self.seq:04d}.png'
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(data)
            value['screenshot_sha256'] = hashlib.sha256(data).hexdigest()
            value['screenshot_path'] = str(path)
            value['image_input'] = self.modality == 'desktop-visual'
        return value

    def act(self, name, arguments, timeout=15):
        if name not in self.tools or set(arguments) != set(self.tools[name]):
            raise ValueError('Action or arguments outside the fixed guest tool schema')
        if name.endswith('.observe'):
            return self.rpc({'kind': 'observe'})
        if arguments.get('observation_id') != self.latest:
            raise ValueError('Stale observation; observe again before acting')
        return self.rpc({'kind': name.split('.')[1], **arguments})

    def verify(self, timeout=20):
        state = self.rpc({'kind': 'export'})
        write_json(self.root / 'export.json', state)
        expected = self.task.expected
        checks = {field: {'passed': state.get('saved') is True and state.get('values', {}).get(field) == value
                          and state.get('last_saved', {}).get(field) == value} for field, value in expected.items()}
        checks['source-preserved'] = {'passed': state.get('source_sha256') == hashlib.sha256(self.task.initial['source'].encode()).hexdigest()}
        # Export serialization is reconstructed independently by the controller.
        import csv
        import io
        stream = io.StringIO(newline='')
        csv.writer(stream, lineterminator='\n').writerows([['field', 'value'], *expected.items()])
        checks['csv-export'] = {'passed': state.get('artifacts', {}).get('report.csv') == stream.getvalue()}
        text = '\n'.join(k + ': ' + v for k, v in expected.items()) + '\n'
        checks['text-export'] = {'passed': state.get('artifacts', {}).get('report.txt') == text}
        return checks

    def close(self):
        if self.run:
            stop_owned(self.run)


def visible(value):
    """Drop controller-only evidence (UI-2 ``_evidence``); UI-1 observations have none and are unchanged."""
    if isinstance(value, dict):
        return {k: visible(v) for k, v in value.items() if k != '_evidence'}
    if isinstance(value, list):
        return [visible(v) for v in value]
    return value


def observation_message(observation):
    """Image payloads are delivered natively; traces retain only paths and hashes."""
    from .schema import canonical
    result = {'role': 'user', 'content': canonical(visible(observation))}
    value = observation.get('result') or observation.get('worker_observation', {}).get('result') or {}
    if not isinstance(value, dict):
        value = {}
    if isinstance(value.get('_evidence'), dict):
        value = value['_evidence']
    if value.get('image_input') and value.get('screenshot_path'):
        result['images'] = [value['screenshot_path']]
    return result
