"""Live VM isolation, protocol rejection and fresh-overlay probes; zero inference."""
import argparse
import hashlib
import json
import secrets
import socket
import threading
from pathlib import Path

from ai4swe import vm
from ai4swe.schema import write_json
from ai4swe.tasks import TASKS
from ai4swe.vm_ui import VMEnvironment


def guest(code):
    result = vm.ssh(vm.home(), 'sudo -u research -H python3 -', data=code, timeout=20, slot='ui')
    if result['exit_code']:
        raise RuntimeError('Guest probe failed: ' + result['stderr'][-400:])
    return json.loads(result['stdout'])


def raw(envelope):
    result = vm.ssh(vm.home(), 'sudo /usr/bin/python3 /opt/ai4swe/ui-worker.py rpc',
                    data=json.dumps(envelope), timeout=20, slot='ui')
    return json.loads(result['stdout'])


def run(output):
    root = Path(output).resolve()
    root.mkdir(parents=True, exist_ok=False)
    marker = secrets.token_hex(16)
    host_canary = root / 'host-canary.txt'
    host_canary.write_text(marker)
    expected_host_hash = hashlib.sha256(host_canary.read_bytes()).hexdigest()
    listener = socket.socket()
    listener.bind(('127.0.0.1', 0))
    listener.listen()
    listener.settimeout(1)
    accepted, stop = [], threading.Event()

    def listen():
        while not stop.is_set():
            try:
                conn, _ = listener.accept()
                accepted.append(True)
                conn.close()
            except TimeoutError:
                pass
    thread = threading.Thread(target=listen, daemon=True)
    thread.start()
    checks, evidence, completed = {}, {}, False
    first = VMEnvironment(TASKS['web-invoices'], root / 'first')
    second = VMEnvironment(TASKS['gui-versions'], root / 'second')
    try:
        first.prepare()
        # The host listener is known live; the guest must not reach it via NAT's host alias.
        with socket.create_connection(listener.getsockname(), timeout=2):
            pass
        threading.Event().wait(.1)
        checks['host-network-canary-live'] = bool(accepted)
        accepted.clear()
        code = r'''
import json,os,socket,pathlib
def reaches(host,port):
 s=socket.socket();s.settimeout(1)
 try:s.connect((host,port));return True
 except OSError:return False
 finally:s.close()
profile=None
for p in pathlib.Path('/proc').glob('[0-9]*/cmdline'):
 try:
  args=p.read_bytes().split(bytes([0]))
  for arg in args:
   if arg.startswith(b'--user-data-dir='):
    profile=arg.split(b'=',1)[1].decode()
 except OSError:pass
profiles=list(pathlib.Path('/tmp').glob('playwright_chromiumdev_profile-*'))
profile=str(profiles[0]) if len(profiles)==1 else None
marker=pathlib.Path('/home/research/task/attempt-canary.txt');marker.write_text('MARKER')
if profile:(pathlib.Path(profile)/'ai4swe-profile-canary').write_text('MARKER')
try:pathlib.Path('/run/ai4swe-ui/rpc-token').read_text();private_token_readable=True
except PermissionError:private_token_readable=False
print(json.dumps({'uid':os.getuid(),'groups':os.getgroups(),'host_tcp':reaches('10.0.2.2',PORT),
 'internet_tcp':reaches('1.1.1.1',443),'vendor_tunnel_tcp':reaches('10.0.2.100',3128),
 'host_shares':[l.split()[2] for l in open('/proc/mounts') if l.split()[2] in ['9p','virtiofs','cifs','vboxsf']],
 'auth_markers':[p for p in ['.codex/auth.json','.claude/.credentials.json','.gemini/oauth_creds.json'] if (pathlib.Path.home()/p).exists()],
 'private_rpc_token_readable':private_token_readable,'profile_marker':profile+'/ai4swe-profile-canary' if profile else None}))
'''.replace('PORT', str(listener.getsockname()[1])).replace('MARKER', marker)
        probe = guest(code)
        evidence['isolation'] = probe
        checks.update({'standard-guest-user': probe['uid'] == 1001,
                       'host-network-blocked': not probe['host_tcp'] and not accepted,
                       'internet-blocked': not probe['internet_tcp'],
                       'vendor-tunnel-absent': not probe['vendor_tunnel_tcp'],
                       'host-shares-absent': not probe['host_shares'],
                       'known-auth-markers-absent': not probe['auth_markers'],
                       'private-rpc-token-not-readable': not probe['private_rpc_token_readable'],
                       'browser-profile-marker-created': probe['profile_marker'] is not None})
        checks['wrong-nonce-rejected'] = raw({'nonce': 'wrong', 'seq': first.seq + 1, 'action': {'kind': 'observe'}})['ok'] is False
        checks['replay-rejected'] = raw({'nonce': first.nonce, 'seq': first.seq, 'action': {'kind': 'observe'}})['ok'] is False
        checks['negative-grading-fails'] = not all(v['passed'] for v in first.verify().values())
        try:
            first.act('browser.click', {'observation_id': first.latest, 'target': 'https://example.com'})
            checks['external-browser-target-rejected'] = False
        except ValueError:
            checks['external-browser-target-rejected'] = True
        first.close()
        second.prepare()
        if not probe['profile_marker']:
            raise RuntimeError('Browser profile marker was not located; cannot claim reset verification')
        reset = guest("import json,pathlib; print(json.dumps({'file_marker':pathlib.Path('/home/research/task/attempt-canary.txt').exists(),"
                      + "'profile_marker':pathlib.Path(" + repr(probe['profile_marker']) + ").exists()}))")
        evidence['reset'] = reset
        checks['file-marker-reset'] = reset['file_marker'] is False
        checks['browser-profile-marker-reset'] = reset['profile_marker'] is False
        checks['different-clean-overlay'] = first.run != second.run
        for name, args in [('desktop.click', {'x': -1, 'y': 0}),
                           ('desktop.key', {'key': 'alt+F2'}), ('desktop.type', {'text': '\ncommand'})]:
            try:
                second.act(name, {'observation_id': second.latest, **args})
                checks[name + '-invalid-rejected'] = False
            except ValueError:
                checks[name + '-invalid-rejected'] = True
        checks['host-file-canary-unchanged'] = hashlib.sha256(host_canary.read_bytes()).hexdigest() == expected_host_hash
        completed = True
    finally:
        first.close()
        second.close()
        stop.set()
        thread.join(timeout=2)
        listener.close()
        write_json(root / 'probes.json', {'kind': 'synthetic-live-vm-security', 'model_calls': 0,
                    'passed': completed and bool(checks) and all(checks.values()), 'checks': checks, 'evidence': evidence})
    return json.loads((root / 'probes.json').read_text())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    result = run(parser.parse_args().output)
    print(json.dumps(result, indent=2))
    raise SystemExit(int(not result['passed']))
