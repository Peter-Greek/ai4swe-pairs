from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import os
import socket
import socketserver
import threading
import time
from pathlib import Path

import pytest

from ai4swe import vm, vm_proxy
from ai4swe.schema import canonical
from ai4swe.vm_mux import DATA, HEADER, HELLO, Peer, frame, low_latency, start_gateway
from ai4swe.vm_worker import authenticate, configure_pointer


@pytest.mark.parametrize("mode", ("offline", "provision", "login"))
@pytest.mark.parametrize("visible", (False, True))
@pytest.mark.parametrize("profile,backend", (("baseline", "tcg"), ("interactive", "tcg"), ("power", "whpx")))
def test_vm_launch_has_no_host_shares_devices_clipboard_or_qmp_listener(tmp_path, mode, visible, profile, backend):
    disk, run = tmp_path / 'images/disk.qcow2', tmp_path / 'runs/id'
    args = vm.qemu_args(tmp_path, disk, run, mode, ssh_port=22001, proxy_port=22002,
                        visible=visible, profile=profile, accelerator=backend)
    assert args[args.index('-qmp') + 1] == 'stdio'
    assert args[args.index('-monitor') + 1] == 'none'
    assert args[args.index('-display') + 1] == ('gtk,grab-on-hover=off,clipboard=off' if visible else 'none')
    assert 'virtio-tablet-pci,id=pointer' in args
    assert args[args.index('-smp') + 1] == {'baseline': '2', 'interactive': '4', 'power': '16'}[profile]
    assert args[args.index('-m') + 1] == ('8192' if profile == 'power' else '4096')
    if backend == 'whpx':
        assert args[args.index('-accel') + 1] == 'whpx'
        assert args[args.index('-cpu') + 1] == 'host'
        assert not any('tcg,' in value for value in args)
    assert '-nodefaults' in args and '-S' in args
    assert all(flag not in args for flag in ('-virtfs', '-fsdev', '-usbdevice', '-spice', '-vnc', '-smb', '-incoming'))
    assert not any('host_device' in s or 'usb-host' in s or 'qmp:tcp' in s for s in args)
    if mode == 'offline':
        assert args[args.index('-nic') + 1] == 'none'
        assert '-netdev' not in args
    else:
        network = args[args.index('-netdev') + 1]
        assert 'restrict=on' in network and 'hostfwd=tcp:127.0.0.1:' in network
        assert 'guestfwd=tcp:10.0.2.100:3128-chardev:vmproxy' in network
        assert 'socket,id=vmproxy,host=127.0.0.1,port=22002,reconnect-ms=1000,nodelay=on' in args
        assert 'smb=' not in network and 'tftp=' not in network and 'cmd:' not in network


def test_vm_defaults_keep_benchmark_profile_explicit_and_reject_unbounded_profiles(tmp_path):
    assert vm.vm_profile('login')['vcpus'] == 4
    assert vm.vm_profile('login')['cpu_percent'] == 20
    assert vm.vm_profile('offline')['name'] == 'baseline'
    assert vm.vm_profile('provision')['name'] == 'baseline'
    assert vm.vm_profile('login', 'baseline')['cpu_percent'] == 10
    with pytest.raises(ValueError, match='profile'):
        vm.start(tmp_path, 'login', profile='unlimited')


@pytest.mark.parametrize('available', (False, True))
def test_login_auto_selects_native_only_when_ready_and_benchmarks_keep_explicit_tcg(available, monkeypatch):
    monkeypatch.setattr(vm, 'acceleration_status', lambda: {'whpx_available': available})
    backend = vm.select_accelerator('login')
    assert backend == ('whpx' if available else 'tcg')
    assert vm.vm_profile('login', accelerator=backend)['name'] == ('power' if available else 'interactive')
    assert vm.select_accelerator('offline') == 'tcg'
    assert vm.select_accelerator('login', 'tcg') == 'tcg'


def test_explicit_hardware_and_power_requests_cannot_silently_fall_back(monkeypatch):
    monkeypatch.setattr(vm, 'acceleration_status', lambda: {'whpx_available': False})
    with pytest.raises(ValueError, match='not active'):
        vm.select_accelerator('login', 'whpx')
    with pytest.raises(ValueError, match='requires active WHPX'):
        vm.vm_profile('login', 'power', 'tcg')


def test_power_profile_preserves_full_job_memory_plus_host_reserve(tmp_path, monkeypatch):
    from types import SimpleNamespace

    import psutil

    monkeypatch.setattr(vm, 'select_accelerator', lambda *a: 'whpx')
    monkeypatch.setattr(vm, 'read_lock', lambda *a: None)
    monkeypatch.setattr(vm, 'active', lambda *a: None)
    monkeypatch.setattr(psutil, 'virtual_memory', lambda: SimpleNamespace(available=18 * 1024**3))
    monkeypatch.setattr(vm.shutil, 'disk_usage', lambda *a: SimpleNamespace(free=100 * 1024**3))
    with pytest.raises(ValueError, match='19 GiB'):
        vm.start(tmp_path, 'login', profile='power', accelerator='whpx')


def test_host_feature_script_requests_no_restart_and_only_the_required_feature():
    script = (Path(__file__).parents[1] / 'scripts/enable-whpx.ps1').read_text()
    assert 'Enable-WindowsOptionalFeature -Online -FeatureName HypervisorPlatform -All -NoRestart' in script
    assert 'Restart-Computer' not in script and 'shutdown.exe' not in script
    assert 'bcdedit' not in script and 'Microsoft-Hyper-V-All' not in script


@pytest.mark.parametrize('has_boot_record', (False, True))
def test_previous_host_boot_state_does_not_block_launch_or_reuse_pids(tmp_path, monkeypatch, has_boot_record):
    import psutil
    state = {'running': True, 'pid': 123, 'mode': 'login'}
    if has_boot_record:
        state['host_boot_epoch'] = 100
    path = tmp_path / 'active.json'
    path.write_text(json.dumps(state))
    os.utime(path, (110, 110))
    monkeypatch.setattr(psutil, 'boot_time', lambda: 200)
    current = vm.active(tmp_path)
    assert current['running'] is False and current['unclean_after_host_restart'] is True
    assert current['exit_code'] is None
    assert json.loads(path.read_text()) == state  # Preserve the original evidence.


def test_transport_disables_nagle_for_tcp_without_assuming_unix_sockets_are_tcp():
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        listener.listen(1)
        with socket.create_connection(listener.getsockname()) as client:
            server, _ = listener.accept()
            with server:
                low_latency(client)
                low_latency(server)
                assert client.getsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY) == 1
                assert server.getsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY) == 1
    left, right = socket.socketpair()
    try:
        low_latency(left)
    finally:
        left.close()
        right.close()


def test_login_auth_hosts_do_not_open_general_google_or_youtube_access():
    for host in ('www.google.com', 'accounts.youtube.com', 'claude.com', 'platform.claude.com', 'sso.claude.com'):
        assert vm_proxy.allowed_host(host, vm_proxy.LOGIN_HOSTS)
    for host in ('maps.google.com', 'www.youtube.com', 'www.google.com.evil.test', 'claude.com.evil.test', '127.0.0.1'):
        assert not vm_proxy.allowed_host(host, vm_proxy.LOGIN_HOSTS)


def test_vm_paths_and_mode_cannot_target_host_files(tmp_path):
    with pytest.raises(ValueError, match='data root'):
        vm.qemu_args(tmp_path, tmp_path.parent / 'host.qcow2', tmp_path / 'run', 'offline')
    with pytest.raises(ValueError, match='mode'):
        vm.qemu_args(tmp_path, tmp_path / 'disk', tmp_path / 'run', 'unrestricted')
    with pytest.raises(ValueError, match='ports'):
        vm.qemu_args(tmp_path, tmp_path / 'disk', tmp_path / 'run', 'login')
    path = tmp_path / 'comma,disk.qcow2'
    args = vm.qemu_args(tmp_path, path, tmp_path / 'run', 'offline')
    assert 'comma,,disk.qcow2' in args[args.index('-drive') + 1]


@pytest.mark.parametrize('has_tablet', (False, True))
def test_vm_refuses_to_proceed_with_a_missing_or_inactive_absolute_pointer(has_tablet):
    class Control:
        def call(self, operation, args=None):
            if operation == 'query-mice':
                return ([{'index': 3, 'absolute': True, 'current': False}] if has_tablet else
                        [{'index': 2, 'absolute': False, 'current': True}])
            assert operation == 'human-monitor-command'
            assert args == {'command-line': 'mouse_set 3'}
    with pytest.raises(RuntimeError, match='absolute pointer'):
        configure_pointer(Control())


@pytest.mark.parametrize('host', ('localhost', '127.0.0.1', '::1', '10.0.0.1', 'archive.ubuntu.com.evil.test',
                                 'evilarchive.ubuntu.com', 'archive.ubuntu.com.'))
def test_proxy_denies_private_and_lookalike_destinations(host):
    assert not vm_proxy.allowed_host(host, vm_proxy.INSTALL_HOSTS)


@pytest.mark.parametrize('address', ('127.0.0.1', '10.2.3.4', '192.168.1.1', '169.254.169.254', '::1', 'fc00::1'))
def test_proxy_denies_dns_to_private_addresses_and_rebinding(address, monkeypatch):
    monkeypatch.setattr(socket, 'getaddrinfo', lambda *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, '', (address, 443))])
    assert not ipaddress.ip_address(address).is_global
    with pytest.raises(ValueError, match='non-public'):
        vm_proxy.addresses('registry.npmjs.org', 443, vm_proxy.INSTALL_HOSTS)


def test_proxy_accepts_valid_vendor_and_pins_the_resolved_ip(monkeypatch):
    resolved = [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('1.1.1.1', 443))]
    monkeypatch.setattr(socket, 'getaddrinfo', lambda *a, **k: resolved)
    assert vm_proxy.addresses('registry.npmjs.org', 443, vm_proxy.INSTALL_HOSTS) == resolved
    for port in (22, 8080, 3389):
        with pytest.raises(ValueError):
            vm_proxy.addresses('registry.npmjs.org', port, vm_proxy.INSTALL_HOSTS)


@pytest.mark.parametrize('address', ('224.0.0.1', '240.0.0.1'))
def test_proxy_rejects_multicast_and_reserved_dns(address, monkeypatch):
    monkeypatch.setattr(socket, 'getaddrinfo', lambda *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, '', (address, 443))])
    with pytest.raises(ValueError, match='non-public'):
        vm_proxy.addresses('registry.npmjs.org', 443, vm_proxy.INSTALL_HOSTS)


def signed_packet(control, **changes):
    packet = {'id': 'a' * 32, 'op': 'status', 'args': {}, 'nonce': control['nonce'], 'time': time.time(), **changes}
    packet['auth'] = hmac.new(bytes.fromhex(control['key']), canonical(packet).encode(), hashlib.sha256).hexdigest()
    return packet


def test_vm_control_authentication_requires_nonce_signature_and_freshness():
    control = {'key': 'a1' * 32, 'nonce': 'trial-specific-nonce'}
    packet = signed_packet(control)
    assert authenticate(packet, control)
    changed = {**packet, 'op': 'capture'}
    assert not authenticate(changed, control)
    for changes in ({'nonce': 'other-trial'}, {'time': time.time() - 120}, {'time': float('nan')},
                    {'time': True}, {'id': '../escape'}):
        assert not authenticate(signed_packet(control, **changes), control)
    assert not authenticate(None, control)
    assert not authenticate({'untrusted': True}, control)


def test_seed_uses_a_readonly_iso_with_exact_nocloud_filenames(tmp_path):
    import pycdlib
    target = tmp_path / 'seed.iso'
    vm.seed_iso(target, {'user-data': '#cloud-config\n{}', 'meta-data': '{"instance-id":"test"}'})
    iso = pycdlib.PyCdlib()
    iso.open(str(target))
    names = [p for _, _, files in iso.walk(rr_path='/') for p in files]
    assert set(names) == {'user-data', 'meta-data'}
    iso.close()


def test_stopped_vm_rejects_control_without_waiting_or_starting_processes(tmp_path, monkeypatch):
    (tmp_path / 'active.json').write_text(json.dumps({'running': False}))
    monkeypatch.setattr(vm.subprocess, 'Popen', lambda *a, **k: pytest.fail('No process should start'))
    with pytest.raises(ValueError, match='No running'):
        vm.request(tmp_path, 'capture')


def test_guest_bootstrap_never_starts_models_or_copies_host_credentials():
    script = (Path(vm.__file__).parent / 'assets/vm-bootstrap.sh').read_text()
    assert 'No model request or account sign-in' in script
    assert 'ai4swe-screen' in script and 'scrot "$target"' in script
    assert 'autologin-user=research' in script
    assert 'sudo' not in script.split('chown -R research:research /home/research')[0].split('START-HERE.txt')[0]
    assert '--no-sandbox' not in script
    assert 'codex exec' not in script and 'claude --print' not in script and 'agy --print' not in script


def test_guest_claude_signin_uses_subscription_without_starting_a_model():
    helper = (Path(vm.__file__).parent / 'assets/vm-claude-login.sh').read_text()
    assert 'claude auth login --claudeai' in helper
    assert 'unset ANTHROPIC_API_KEY ANTHROPIC_AUTH_TOKEN CLAUDE_CODE_OAUTH_TOKEN' in helper
    assert 'BROWSER=/usr/local/bin/ai4swe-browser' in helper
    assert 'exec bash --noprofile --norc -i' in helper
    assert '--console' not in helper and '--dangerously-skip-permissions' not in helper
    assert 'claude -p' not in helper and 'tee ' not in helper


def test_multiplexed_download_bridge_preserves_independent_connections():
    class Echo(socketserver.BaseRequestHandler):
        def handle(self):
            self.request.sendall(self.request.recv(10000).upper())
    server = socketserver.ThreadingTCPServer(('127.0.0.1', 0), Echo)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    token = 'test-token'
    gateway = start_gateway(server.server_address[1], token)
    connection = socket.create_connection(gateway.server_address)
    peer = Peer(connection)
    peer.send(HELLO, 0, token.encode())
    assert frame(connection) == (HELLO, 0, b'ready')
    thread = threading.Thread(target=peer.run, daemon=True)
    thread.start()
    sockets = []
    try:
        for index in range(8):
            left, right = socket.socketpair()
            left.settimeout(5)
            peer.accepted(right)
            left.sendall(f'connection-{index}'.encode())
            sockets.append((index, left))
        for index, left in sockets:
            assert left.recv(1000) == f'CONNECTION-{index}'.encode()
    finally:
        for _, left in sockets:
            left.close()
        connection.close()
        gateway.shutdown()
        gateway.server_close()
        server.shutdown()
        server.server_close()


def test_tunnel_rejects_oversized_frame_before_reading_payload():
    left, right = socket.socketpair()
    try:
        left.sendall(HEADER.pack(DATA, 1, 65537))
        with pytest.raises(ValueError, match='frame'):
            frame(right)
    finally:
        left.close()
        right.close()


def test_vendor_proxy_denies_private_hosts_without_exposing_paths_or_secrets(tmp_path):
    proxy = vm_proxy.start_proxy('provision', tmp_path / 'proxy.log')
    try:
        for target in ('http://127.0.0.1:8080/private',
                       'http://user:SECRET@registry.npmjs.org/private?token=SECRET'):
            with socket.create_connection(proxy.server_address, timeout=3) as sock:
                sock.sendall(f'GET {target} HTTP/1.1\r\nHost: ignored\r\nConnection: close\r\n\r\n'.encode())
                assert b'403' in sock.recv(1000)
        log = (tmp_path / 'proxy.log').read_text()
        assert 'SECRET' not in log and '/private' not in log and 'token=' not in log
    finally:
        proxy.shutdown()
        proxy.server_close()


def test_tunnel_survives_guest_service_reauthentication_without_weakening_token():
    # apt can restart guest Python services; QEMU keeps the same chardev stream.
    gateway = start_gateway(9, 'token')
    try:
        with socket.create_connection(gateway.server_address, timeout=3) as stream:
            for _ in range(2):
                stream.sendall(HEADER.pack(HELLO, 0, 5) + b'token')
                assert frame(stream) == (HELLO, 0, b'ready')
        with socket.create_connection(gateway.server_address, timeout=3) as stream:
            stream.sendall(HEADER.pack(HELLO, 0, 5) + b'wrong')
            assert stream.recv(1) == b''
    finally:
        gateway.shutdown()
        gateway.server_close()


def test_sealing_rejects_an_unclean_or_wrong_mode_shutdown(tmp_path):
    for state in ({'running': True}, {'running': False, 'exit_code': 1, 'mode': 'provision'},
                  {'running': False, 'exit_code': 0, 'mode': 'login'},
                  {'running': False, 'exit_code': 0, 'mode': 'provision', 'stop_reason': 'deadline or stop switch'},
                  {'running': False, 'exit_code': 0, 'mode': 'provision', 'stop_reason': 'guest shutdown hard timeout'}):
        (tmp_path / 'active.json').write_text(json.dumps(state))
        with pytest.raises(ValueError, match='clean'):
            vm.seal(tmp_path)
