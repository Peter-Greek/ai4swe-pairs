"""Portable, resource-bounded QEMU workstation and disposable offline VM controls.

VM launches never install host features/drivers, reboot Windows, share host
files or invoke models. Host acceleration setup is a separate explicit action.
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import io
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
import uuid
from pathlib import Path

from .schema import canonical, write_json

NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
PROFILES = {
    "baseline": {"vcpus": 2, "memory_mb": 4096, "job_memory_gib": 6, "translation_cache_mb": 128, "cpu_percent": 10},
    "interactive": {"vcpus": 4, "memory_mb": 4096, "job_memory_gib": 6, "translation_cache_mb": 512, "cpu_percent": 20},
    "power": {"vcpus": 16, "memory_mb": 8192, "job_memory_gib": 11, "translation_cache_mb": None, "cpu_percent": 50},
}
NODE_VERSION = "v24.22.3"
NODE_SHA256 = "4f2b175a6d53a5c617a80dba2676238a0688cef28c6da4eba35c7d844e66fcfb"
AGY_URL = "https://storage.googleapis.com/antigravity-public/antigravity-cli/1.5.9-4515810895593472/linux-x64/cli_linux_x64.tar.gz"
AGY_SHA512 = "d01eb13ba7750eed18907f1ae8860864371e0ad9064415e8d033d22b4bd7b9b4e4c7f962058520b452d67db1c33163d9a889d55a7dffa159596ec6cd91a87b79"
ARTIFACTS = (
    ("qemu-w64-setup-20260811.exe", "https://qemu.weilnetz.de/w64/qemu-w64-setup-20260811.exe", "sha512",
     "5bcf9eed634e8575a37b74f445af41a2fe4106da512d0c30c368301d4c105037fdfab40a5287367a28a957624cddebbc8c07e16c88ab6634f554cdf3d16bf543", 350_000_000),
    ("noble-server-cloudimg-amd64.img", "https://cloud-images.ubuntu.com/noble/20261017/noble-server-cloudimg-amd64.img", "sha256",
     "04e8f2461a16a44e78a370284471f29616cdd9baf1893df25807b71f985b6c94", 900_000_000),
    ("7z2606-x64.exe", "https://github.com/ip7z/7zip/releases/download/26.06/7z2606-x64.exe", "sha256",
     "9b697f65ecc2d9b0152f5ee96d72dde522a7827690349d9307935dacf40f42ec", 10_000_000),
    ("7zr.exe", "https://github.com/ip7z/7zip/releases/download/26.06/7zr.exe", "sha256",
     "e80db2dad715a6c5adabe292d31ed54e11f4e9b99ca349827b50573b175891bc", 5_000_000),
)


def home():
    return Path.home() / "AppData/Local/AI4SWE/vm"


def sha(path):
    with Path(path).open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def inside(root, path):
    root, path = Path(root).resolve(), Path(path).resolve()
    if path == root or not path.is_relative_to(root):
        raise ValueError("VM file must stay under its dedicated data root")
    return path


def private_directory(path):
    path.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        import win32api
        import win32con
        import win32security
        token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_QUERY)
        sid = win32security.GetTokenInformation(token, win32security.TokenUser)[0]
        token.Close()
        acl = win32security.ACL()
        for principal in (sid, win32security.CreateWellKnownSid(win32security.WinLocalSystemSid),
                          win32security.CreateWellKnownSid(win32security.WinBuiltinAdministratorsSid)):
            acl.AddAccessAllowedAceEx(win32security.ACL_REVISION, 3, win32con.GENERIC_ALL, principal)
        win32security.SetNamedSecurityInfo(str(path), win32security.SE_FILE_OBJECT,
            win32security.DACL_SECURITY_INFORMATION | win32security.PROTECTED_DACL_SECURITY_INFORMATION,
            None, None, acl, None)
    else:
        path.chmod(0o700)


def read_lock(root):
    value = json.loads((root / "runtime-lock.json").read_text(encoding="utf-8"))
    for item in value["runtime_files"]:
        path = inside(root, item["path"])
        if not path.is_file() or path.is_symlink() or sha(path) != item["sha256"]:
            raise ValueError("Portable VM runtime changed; launch refused")
    return value


def acceleration_status():
    """Read the native WHP capability; no feature/boot-setting changes."""
    result = {"whpx_available": False, "probe": "WHvCapabilityCodeHypervisorPresent"}
    if sys.platform != "win32":
        return {**result, "reason": "WHPX requires Windows"}
    import ctypes
    try:
        library = ctypes.WinDLL(str(Path(os.environ["SystemRoot"]) / "System32/WinHvPlatform.dll"))
        query = library.WHvGetCapability
        query.argtypes = [ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32)]
        query.restype = ctypes.c_int32
        present, written = ctypes.c_int32(), ctypes.c_uint32()
        status = query(0, ctypes.byref(present), ctypes.sizeof(present), ctypes.byref(written))
        result.update(whpx_available=status == 0 and written.value >= 4 and bool(present.value),
                      hresult=f"0x{status & 0xffffffff:08x}")
    except (OSError, AttributeError, KeyError) as exc:
        result["reason"] = str(exc)[:200]
    return result


def select_accelerator(mode, requested=None):
    requested = requested or ("auto" if mode == "login" else "tcg")
    if requested not in {"auto", "tcg", "whpx"}:
        raise ValueError("Unknown VM accelerator")
    if requested == "tcg":
        return "tcg"
    available = acceleration_status()["whpx_available"]
    if requested == "whpx" and not available:
        raise ValueError("WHPX is not active; enable Windows Hypervisor Platform and restart Windows when ready")
    return "whpx" if available else "tcg"


def vm_profile(mode, name=None, accelerator="tcg"):
    name = name or (("power" if accelerator == "whpx" else "interactive") if mode == "login" else "baseline")
    if name not in PROFILES:
        raise ValueError("Unknown VM performance profile")
    if name == "power" and accelerator != "whpx":
        raise ValueError("The power profile requires active WHPX hardware acceleration")
    return {"name": name, **PROFILES[name]}


def qemu_args(root, disk, run, mode, *, ssh_port=None, proxy_port=None, visible=False, profile=None, accelerator="tcg"):
    if mode not in {"provision", "login", "offline", "trial"}:
        raise ValueError("VM mode must be provision, login, offline or trial")
    disk, run = inside(root, disk), inside(root, run)
    if accelerator not in {"tcg", "whpx"}:
        raise ValueError("VM launch requires an explicit tcg/whpx accelerator")
    limits = vm_profile(mode, profile, accelerator)
    def escaped(path):
        return str(path).replace(",", ",,")
    argv = [str(root / "qemu-11.1.0/qemu-system-x86_64.exe"),
            "-name", "AI4SWE-" + run.name, "-machine", "pc-q35-11.1,vmport=off",
            "-accel", f"tcg,thread=multi,tb-size={limits['translation_cache_mb']}" if accelerator == "tcg" else "whpx",
            "-smp", str(limits["vcpus"]), "-m", str(limits["memory_mb"]),
            "-nodefaults", "-device", "virtio-vga",
            "-device", "virtio-tablet-pci,id=pointer",
            "-display", "gtk,grab-on-hover=off,clipboard=off" if visible else "none",
            "-drive", f"file={escaped(disk)},if=virtio,format=qcow2,cache=writeback,discard=unmap",
            "-serial", "file:" + str(run / "serial.log"), "-monitor", "none", "-qmp", "stdio", "-S"]
    argv += ["-cpu", "max" if accelerator == "tcg" else "host"]
    if mode == "provision":
        argv += ["-drive", f"file={escaped(root / 'private/seed.iso')},format=raw,media=cdrom,readonly=on"]
    if mode == "offline":
        argv += ["-nic", "none"]
    elif mode == "trial":
        if not ssh_port:
            raise ValueError("Trial control requires a controller-owned SSH port")
        argv += ["-netdev", f"user,id=setup,restrict=on,ipv6=off,hostfwd=tcp:127.0.0.1:{ssh_port}-:22",
                 "-device", "virtio-net-pci,netdev=setup"]
    else:
        if not ssh_port or not proxy_port:
            raise ValueError("Controlled setup networking requires controller-owned ports")
        argv += ["-chardev", f"socket,id=vmproxy,host=127.0.0.1,port={proxy_port},reconnect-ms=1000,nodelay=on",
                 "-netdev", f"user,id=setup,restrict=on,ipv6=off,hostfwd=tcp:127.0.0.1:{ssh_port}-:22,"
                  "guestfwd=tcp:10.0.2.100:3128-chardev:vmproxy",
                 "-device", "virtio-net-pci,netdev=setup"]
    return argv


def seed_iso(path, data):
    import pycdlib
    iso = pycdlib.PyCdlib()
    iso.new(interchange_level=3, vol_ident="cidata", joliet=3, rock_ridge="1.09")
    for name, value in data.items():
        content = value.encode()
        iso.add_fp(io.BytesIO(content), len(content), iso_path="/" + name.replace("-", "").upper() + ".;1",
                   rr_name=name, joliet_path="/" + name)
    iso.write(str(path))
    iso.close()


def guest_files(root):
    token_path = root / "private/mux-token"
    if not token_path.exists():
        token_path.write_text(secrets.token_hex(32), encoding="utf-8")
    script = (Path(__file__).parent / "assets/vm-bootstrap.sh").read_text()
    for marker, value in {"__NODE_VERSION__": NODE_VERSION, "__NODE_SHA256__": NODE_SHA256,
                          "__AGY_URL__": AGY_URL, "__AGY_SHA512__": AGY_SHA512}.items():
        script = script.replace(marker, value)
    return [
        {"path": "/root/ai4swe-bootstrap.sh", "permissions": "0700", "content": script},
        {"path": "/usr/local/bin/ai4swe-claude-login", "permissions": "0755",
         "content": (Path(__file__).parent / "assets/vm-claude-login.sh").read_text()},
        {"path": "/opt/ai4swe/vm_mux.py", "permissions": "0755",
         "content": (Path(__file__).parent / "vm_mux.py").read_text()},
        {"path": "/etc/ai4swe/mux-token", "permissions": "0600", "content": token_path.read_text()},
        {"path": "/opt/ai4swe/boot-check.py", "permissions": "0755",
         "content": (Path(__file__).parent / "assets/vm-boot-check.py").read_text()},
        {"path": "/etc/systemd/system/ai4swe-boot-check.service", "permissions": "0644", "content":
         "[Unit]\nDescription=AI4SWE synthetic boot evidence\nAfter=multi-user.target\n"
         "[Service]\nType=oneshot\nExecStart=/usr/bin/python3 /opt/ai4swe/boot-check.py\n"
         "[Install]\nWantedBy=graphical.target\n"},
        {"path": "/etc/systemd/system/ai4swe-vendor-tunnel.service", "permissions": "0644", "content":
         "[Unit]\nDescription=AI4SWE restricted vendor tunnel\nAfter=network-online.target\nWants=network-online.target\n"
         "[Service]\nExecStart=/usr/bin/python3 /opt/ai4swe/vm_mux.py --token-file /etc/ai4swe/mux-token\n"
         "Restart=always\nRestartSec=10\nNoNewPrivileges=true\nProtectHome=true\nProtectSystem=strict\n"
         "PrivateTmp=true\nCapabilityBoundingSet=\n[Install]\nWantedBy=multi-user.target\n"},
    ]


def stage_artifacts(root):
    """Fetch pinned public artifacts and extract locally; never run an installer."""
    if shutil.disk_usage(root).free < 24 * 1024**3:
        raise ValueError("Preserve host disk reserve before staging the VM")
    cache = root / "downloads"
    cache.mkdir(exist_ok=True)
    records = []
    for name, url, algorithm, expected, maximum in ARTIFACTS:
        target = cache / name
        if not target.exists():
            partial = target.with_suffix(target.suffix + ".partial")
            with urllib.request.urlopen(url, timeout=45) as response, partial.open("wb") as out:
                while chunk := response.read(1024 * 1024):
                    out.write(chunk)
                    if out.tell() > maximum:
                        raise ValueError("VM artifact exceeds download bound")
            partial.replace(target)
        with target.open("rb") as handle:
            actual = hashlib.file_digest(handle, algorithm).hexdigest()
        if actual != expected:
            raise ValueError("Pinned artifact digest mismatch: " + name)
        records.append({"name": name, "url": url, "algorithm": algorithm, "digest": actual,
                        "bytes": target.stat().st_size, "path": str(target)})
    extractor = root / "tools/7zip-26.06/7z.exe"
    if not extractor.exists():
        subprocess.run([str(cache / "7zr.exe"), "x", str(cache / "7z2606-x64.exe"),
                        "-o" + str(extractor.parent), "-y"], check=True, capture_output=True,
                       timeout=60, creationflags=NO_WINDOW)
    runtime = root / "qemu-11.1.0"
    if not (runtime / "qemu-system-x86_64.exe").exists():
        subprocess.run([str(extractor), "x", str(cache / "qemu-w64-setup-20260811.exe"),
                        "-o" + str(runtime), "-y"], check=True, capture_output=True,
                       timeout=180, creationflags=NO_WINDOW)
    write_json(root / "downloads.json", records)
    return records


def prepare(root):
    root = Path(root).resolve()
    if (root / "runtime-lock.json").exists():
        read_lock(root)
        return {"prepared": True, "root": str(root), "already_prepared": True}
    private_directory(root / "private")
    downloads = stage_artifacts(root)
    for item in downloads:
        target = inside(root, item["path"])
        with target.open("rb") as handle:
            actual = hashlib.file_digest(handle, item["algorithm"]).hexdigest()
        if actual != item["digest"]:
            raise ValueError("Downloaded runtime/image checksum mismatch")
    qemu = root / "qemu-11.1.0"
    runtime_files = [{"path": str(p), "sha256": sha(p)} for p in sorted(qemu.rglob("*"))
                     if p.is_file() and p.suffix.lower() in {".exe", ".dll", ".bin", ".rom", ".fd"}]
    if not runtime_files or not (qemu / "qemu-system-x86_64.exe").exists():
        raise ValueError("Extract the verified portable QEMU package first")
    key = root / "private/provision_ed25519"
    if not key.exists():
        subprocess.run([r"C:\Windows\System32\OpenSSH\ssh-keygen.exe", "-q", "-t", "ed25519", "-N", "", "-C", "ai4swe-guest-only",
                        "-f", str(key)], check=True, stdout=subprocess.DEVNULL, creationflags=NO_WINDOW)
    public = key.with_suffix(".pub").read_text().strip()
    from passlib.hash import sha512_crypt
    password = secrets.token_urlsafe(22)
    write_json(root / "private/guest-credentials.json", {"username": "research", "password": password,
                                                       "scope": "throwaway guest OS account; not an external account"})
    files = guest_files(root)
    cloud = {"hostname": "ai4swe-guest", "manage_etc_hosts": True, "disable_root": True, "ssh_pwauth": False,
             "users": [{"name": "provisioner", "shell": "/bin/bash", "groups": ["sudo"],
                        "sudo": "ALL=(ALL) NOPASSWD:ALL", "lock_passwd": True, "ssh_authorized_keys": [public]},
                       {"name": "research", "shell": "/bin/bash", "groups": ["audio", "video"],
                        "lock_passwd": False, "hashed_passwd": sha512_crypt.hash(password)}],
             "write_files": files,
             "runcmd": [["systemctl", "daemon-reload"], ["systemctl", "enable", "--now", "ai4swe-vendor-tunnel"],
                        ["bash", "/root/ai4swe-bootstrap.sh"]]}
    seed_iso(root / "private/seed.iso", {
        "user-data": "#cloud-config\n" + json.dumps(cloud),
        "meta-data": json.dumps({"instance-id": "ai4swe-" + uuid.uuid4().hex, "local-hostname": "ai4swe-guest"}),
        "network-config": json.dumps({"version": 2, "ethernets": {"setup": {"match": {"name": "en*"}, "dhcp4": True}}}),
    })
    (root / "images").mkdir(exist_ok=True)
    disk = root / "images/provision.qcow2"
    if disk.exists():
        raise ValueError("Provision disk already exists; preserve it for review")
    subprocess.run([str(qemu / "qemu-img.exe"), "create", "-f", "qcow2", "-F", "qcow2", "-b",
                    str(root / "downloads/noble-server-cloudimg-amd64.img"), str(disk), "24G"],
                   check=True, capture_output=True, creationflags=NO_WINDOW)
    lock = {"version": 1, "root": str(root), "runtime_files": runtime_files, "downloads": downloads,
            "qemu_version": "11.1.0", "accelerator": "tcg", "host_changes": "none; portable extraction only",
            "seed_sha256": sha(root / "private/seed.iso"), "bootstrap_sha256": hashlib.sha256(files[0]["content"].encode()).hexdigest(),
            "guest_memory_mb": 4096, "vcpus": 2, "host_job_cpu_percent": 10, "host_job_memory_gib": 6}
    write_json(root / "runtime-lock.json", lock)
    return {"prepared": True, "root": str(root), "runtime_files": len(runtime_files), "models_started": 0}


def active_path(root, slot="main"):
    if slot not in {"main", "ui"}:
        raise ValueError("Unknown owned VM slot")
    return root / ("active.json" if slot == "main" else "ui-active.json")


def active(root, slot="main"):
    path = active_path(root, slot)
    if not path.exists():
        return None
    state = json.loads(path.read_text())
    if state.get("running"):
        import psutil
        boot = psutil.boot_time()
        recorded_boot = state.get("host_boot_epoch")
        older_boot = (boot > recorded_boot + 30 if type(recorded_boot) in (int, float)
                      else path.stat().st_mtime < boot - 5)
        if older_boot:
            # Never trust/reuse old PIDs after a host restart, or call it a clean
            # guest shutdown. No process is killed and no disk/evidence deleted.
            state = {**state, "running": False, "unclean_after_host_restart": True,
                     "exit_code": None, "stop_reason": "previous host boot; guest shutdown unverified"}
    return state


def request(root, op, args=None, timeout=20, slot="main"):
    state = active(root, slot)
    if not state or not state.get("running"):
        raise ValueError("No running VM session")
    run = inside(root, state["run"])
    control = json.loads((run / "control.json").read_text())
    identifier = uuid.uuid4().hex
    packet = {"id": identifier, "op": op, "args": args or {}, "nonce": control["nonce"], "time": time.time()}
    packet["auth"] = hmac.new(bytes.fromhex(control["key"]), canonical(packet).encode(), "sha256").hexdigest()
    write_json(run / "requests" / (identifier + ".json"), packet)
    end = time.monotonic() + timeout
    response = run / "responses" / (identifier + ".json")
    while time.monotonic() < end:
        if response.exists():
            result = json.loads(response.read_text())
            response.unlink()
            if result.get("error"):
                raise ValueError(result["error"])
            return result
        time.sleep(.1)
    raise TimeoutError("VM manager did not answer; inspect its state/log without restarting the PC")


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def start(root, mode="offline", minutes=60, visible=False, profile=None, accelerator=None, slot="main"):
    if type(minutes) is not int or not 1 <= minutes <= 240:
        raise ValueError("VM duration must be 1..240 minutes")
    active_path(root, slot)
    if mode not in {"provision", "login", "offline", "trial"}:
        raise ValueError("Unknown VM mode")
    if (slot == "ui") != (mode == "trial"):
        raise ValueError("The UI slot only accepts clean disposable trial VMs")
    backend = select_accelerator(mode, accelerator)
    limits = vm_profile(mode, profile, backend)
    read_lock(root)
    state = active(root, slot)
    if state and state.get("running"):
        raise ValueError("An owned VM is already recorded as running; inspect/stop it first")
    import psutil
    required_gib = limits["job_memory_gib"] + 8
    if psutil.virtual_memory().available < required_gib * 1024**3 or shutil.disk_usage(root).free < 20 * 1024**3:
        raise ValueError(f"VM profile needs {required_gib} GiB available host RAM and 20 GiB free disk at startup")
    if limits["vcpus"] > (psutil.cpu_count() or 1):
        raise ValueError("VM profile exceeds this host's logical processor count")
    run = root / "runs" / uuid.uuid4().hex
    private_directory(run)
    for name in ("requests", "responses", "screenshots"):
        (run / name).mkdir()
    if mode == "provision":
        disk = root / "images/provision.qcow2"
        if (root / "baseline.json").exists():
            raise ValueError("Baseline is already sealed; use login/offline clones")
    else:
        baseline = json.loads((root / "baseline.json").read_text())
        base = inside(root, baseline["disk"])
        if sha(base) != baseline["sha256"]:
            raise ValueError("Sealed base changed")
        disk = root / "images/agent-workstation.qcow2" if mode == "login" else run / "trial.qcow2"
        if not disk.exists():
            subprocess.run([str(root / "qemu-11.1.0/qemu-img.exe"), "create", "-f", "qcow2", "-F", "qcow2",
                            "-b", str(base), str(disk)], check=True, capture_output=True, creationflags=NO_WINDOW)
    control = {"nonce": secrets.token_hex(24), "key": secrets.token_hex(32), "mode": mode,
               "run": str(run), "root": str(root), "disk": str(disk), "minutes": minutes,
               "visible": visible, "profile": limits["name"], "accelerator": backend, "slot": slot}
    write_json(run / "control.json", control)
    env = {k: v for k, v in os.environ.items() if k.upper() in {"SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATH"}}
    env["PYTHONPATH"] = str(Path(__file__).parent.parent)
    with (run / "manager.log").open("wb") as out:
        subprocess.Popen([sys.executable, "-m", "ai4swe.vm_worker", str(run / "control.json")],
                         cwd=run, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=out,
                         creationflags=NO_WINDOW | (0x200 if sys.platform == "win32" else 0))
    end = time.monotonic() + 30
    while time.monotonic() < end:
        state = active(root, slot)
        if state and state.get("run") == str(run):
            if state.get("error"):
                raise ValueError(state["error"])
            return state
        time.sleep(.2)
    raise TimeoutError("VM manager startup timed out; see private manager.log")


def ssh(root, command, timeout=30, data=None, output_limit=16000, slot="main", input_limit=200000):
    if type(input_limit) is not int or not 1 <= input_limit <= 2_000_000:
        raise ValueError("Guest input limit must be 1..2,000,000 bytes")
    # Callers pass their own smaller bounds; 8 MB / 3,000 s exist for the exploratory Haiku probe, whose
    # 128K-token calls return about 4 bytes of thinking signature per token.
    if type(output_limit) is not int or not 1 <= output_limit <= 8_000_000:
        raise ValueError("Guest output limit must be 1..8,000,000 bytes")
    state = request(root, "status", slot=slot) if slot != "main" else request(root, "status")
    if state["mode"] == "offline" or not state.get("ssh_port"):
        raise ValueError("Offline trial has no SSH/network listener")
    run = inside(root, state["run"])
    config = root / "private/ssh_config"
    if not config.exists():
        config.write_text("Host *\n    IdentitiesOnly yes\n    IdentityAgent none\n    ForwardAgent no\n"
                          "    ForwardX11 no\n    ProxyCommand none\n", encoding="utf-8")
    argv = [r"C:\Windows\System32\OpenSSH\ssh.exe", "-i", str(root / "private/provision_ed25519"),
            "-F", str(config),
            "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", "-o", "StrictHostKeyChecking=accept-new",
            "-o", "UserKnownHostsFile=" + str(run / "known_hosts"), "-p", str(state["ssh_port"]),
            "provisioner@127.0.0.1", command]
    from .sandbox import start_guarded
    directory = run / "ssh"
    directory.mkdir(exist_ok=True)
    identifier = uuid.uuid4().hex
    out_path, err_path = directory / (identifier + ".out"), directory / (identifier + ".err")
    process = job = None
    try:
        with out_path.open("wb") as out, err_path.open("wb") as err:
            process, job = start_guarded(argv, stdin=subprocess.PIPE if data is not None else subprocess.DEVNULL,
                                         stdout=out, stderr=err, creationflags=NO_WINDOW,
                                         memory_bytes=256 * 1024**2, active_processes=1, cpu_rate=500)
            if data is not None:
                raw = data.encode() if isinstance(data, str) else data
                if len(raw) > input_limit:
                    raise ValueError("Guest provisioning input exceeds bound")
                process.stdin.write(raw)
                process.stdin.close()
            end = time.monotonic() + min(timeout, 3000)
            while process.poll() is None:
                if (time.monotonic() > end
                        or out_path.stat().st_size + err_path.stat().st_size > max(2_000_000, output_limit)):
                    raise TimeoutError("Guest SSH deadline/output bound reached")
                time.sleep(.05)
        return {"exit_code": process.returncode,
                "stdout": out_path.read_bytes()[-output_limit:].decode("utf-8", errors="replace"),
                "stderr": err_path.read_bytes()[-2000:].decode("utf-8", errors="replace")}
    finally:
        if job:
            job.close()
        if process is not None and process.poll() is None:
            process.kill()
            process.wait(timeout=5)


def seal(root):
    state = active(root)
    if state and state.get("running"):
        raise ValueError("Stop the provisioning VM cleanly before sealing")
    if (not state or state.get("exit_code") != 0 or state.get("mode") != "provision"
            or state.get("stop_reason") != "guest exited"):
        raise ValueError("A clean provisioning shutdown is required before sealing")
    if (root / "baseline.json").exists():
        raise ValueError("A baseline is already sealed; preserve it")
    evidence = json.loads((root / "guest-ready.json").read_text())
    if evidence.get("ready") is not True or evidence.get("personal_accounts_present") is not False:
        raise ValueError("Verified clean guest readiness is required before sealing")
    target = root / "images/desktop-base.qcow2"
    if target.exists():
        raise ValueError("Preserve the existing/partial baseline rather than overwriting it")
    subprocess.run([str(root / "qemu-11.1.0/qemu-img.exe"), "convert", "-f", "qcow2", "-O", "qcow2",
                    str(root / "images/provision.qcow2"), str(target)],
                   check=True, capture_output=True, timeout=600, creationflags=NO_WINDOW)
    value = {"disk": str(target), "sha256": sha(target), "ready_evidence_sha256": sha(root / "guest-ready.json"),
             "personal_accounts_present": False, "frozen_at": time.time()}
    write_json(root / "baseline.json", value)
    return value


def main(argv=None):
    parser = argparse.ArgumentParser(description="AI4SWE portable VM controls; never reboots or modifies host features")
    parser.add_argument("operation", choices=("prepare", "doctor", "start", "status", "input-status", "screenshot", "stop", "seal"))
    parser.add_argument("--mode", choices=("provision", "login", "offline"), default="offline")
    parser.add_argument("--minutes", type=int, default=60)
    parser.add_argument("--profile", choices=tuple(PROFILES), help="login chooses power with WHPX, interactive with TCG")
    parser.add_argument("--accelerator", choices=("auto", "tcg", "whpx"), help="login defaults to auto; other modes to tcg")
    parser.add_argument("--visible", action="store_true", help="explicitly open the guest display window")
    args = parser.parse_args(argv)
    root = home()
    try:
        if args.operation == "prepare":
            result = prepare(root)
        elif args.operation == "doctor":
            result = {"acceleration": acceleration_status(), "profiles": PROFILES, "current": active(root)}
        elif args.operation == "start":
            result = start(root, args.mode, args.minutes, args.visible, args.profile, args.accelerator)
        elif args.operation == "seal":
            result = seal(root)
        elif args.operation == "status" and (not active(root) or not active(root).get("running")):
            result = active(root) or {"running": False}
        else:
            result = request(root, {"screenshot": "capture"}.get(args.operation, args.operation), timeout=60)
        print(json.dumps(result, indent=2))
        return 0
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"ai4swe vm: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
