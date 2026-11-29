"""Loopback-only provisioning proxy. Deny private addresses and nonvendor hosts.

QEMU restrict=on has no direct egress. Its single guestfwd reaches this proxy.
No URL paths, headers, bodies or OAuth query strings are logged.
"""
from __future__ import annotations

import ipaddress
import select
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from .vm_mux import low_latency

INSTALL_HOSTS = (
    "archive.ubuntu.com", "security.ubuntu.com", "ports.ubuntu.com", "esm.ubuntu.com",
    "pypi.org", "files.pythonhosted.org", "nodejs.org", "registry.npmjs.org",
    "cdn.playwright.dev", "playwright.download.prss.microsoft.com", "storage.googleapis.com",
    "github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com",
    "antigravity.google", "claude.ai", "downloads.claude.ai", "downloads.anthropic.com",
)
LOGIN_HOSTS = (
    "openai.com", "chatgpt.com", "oaistatic.com", "oaiusercontent.com",
    "claude.ai", "claude.com", "anthropic.com", "antigravity.google", "accounts.google.com", "myaccount.google.com", "googleapis.com",
    "gstatic.com", "googleusercontent.com", "www.google.com", "accounts.youtube.com",
    "challenges.cloudflare.com", "hcaptcha.com",
)


def allowed_host(host, hosts):
    if not isinstance(host, str) or len(host) > 253 or host.endswith("."):
        return False
    try:
        ascii_host = host.encode("idna").decode("ascii").lower()
    except UnicodeError:
        return False
    return any(ascii_host == item or ascii_host.endswith("." + item) for item in hosts)


def addresses(host, port, hosts):
    if port not in (80, 443) or not allowed_host(host, hosts):
        raise ValueError("destination denied")
    results = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    if not results or any(not ipaddress.ip_address(r[4][0]).is_global or
                          ipaddress.ip_address(r[4][0]).is_multicast or
                          ipaddress.ip_address(r[4][0]).is_reserved for r in results):
        raise ValueError("non-public DNS address denied")
    return results


def connect(host, port, hosts):
    # Connect to the validated concrete IP; do not resolve the hostname twice.
    for family, socktype, proto, _, target in sorted(addresses(host, port, hosts), key=lambda r: r[0] != socket.AF_INET):
        client = socket.socket(family, socktype, proto)
        low_latency(client)
        client.settimeout(20)
        try:
            client.connect(target)
            return client
        except OSError:
            client.close()
    raise OSError("vendor unreachable")


def start_proxy(mode, log):
    hosts = INSTALL_HOSTS if mode == "provision" else LOGIN_HOSTS
    slots = threading.BoundedSemaphore(24)
    log_lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        timeout = 30
        protocol_version = "HTTP/1.1"

        def setup(self):
            super().setup()
            low_latency(self.connection)

        def log_message(self, *args):
            pass

        def audit(self, host, result):
            with log_lock:
                if log.exists() and log.stat().st_size > 2_000_000:
                    return
                with log.open("a", encoding="utf-8") as handle:
                    handle.write(f"{time.time():.0f} {str(host)[:253]} {result}\n")

        def tunnel(self, upstream):
            self.connection.settimeout(30)
            upstream.settimeout(30)
            deadline, moved = time.monotonic() + 900, 0
            while time.monotonic() < deadline and moved < 512 * 1024**2:
                ready, _, _ = select.select([self.connection, upstream], [], [], 20)
                if not ready:
                    continue
                for source in ready:
                    chunk = source.recv(65536)
                    if not chunk:
                        return
                    (upstream if source is self.connection else self.connection).sendall(chunk)
                    moved += len(chunk)

        def dispatch(self, tunnel=False):
            if not slots.acquire(blocking=False):
                self.send_error(503)
                return
            host = "invalid"
            upstream = None
            try:
                target = urlsplit("//" + self.path if tunnel else self.path)
                host = target.hostname or ""
                port = target.port or (443 if tunnel else 80)
                if target.username or target.password or (not tunnel and target.scheme != "http"):
                    raise ValueError("invalid proxy target")
                if tunnel and port != 443:
                    raise ValueError("CONNECT port denied")
                upstream = connect(host, port, hosts)
                self.audit(host, "allowed")
                if tunnel:
                    self.send_response(200, "Connection established")
                    self.end_headers()
                    self.tunnel(upstream)
                else:
                    path = target.path or "/"
                    if target.query:
                        path += "?" + target.query
                    headers = f"{self.command} {path} HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n"
                    for key in ("Range", "If-Modified-Since", "If-None-Match", "User-Agent", "Accept"):
                        value = self.headers.get(key)
                        if value and "\r" not in value and "\n" not in value:
                            headers += f"{key}: {value}\r\n"
                    upstream.sendall((headers + "\r\n").encode("latin-1"))
                    total = 0
                    while total < 512 * 1024**2:
                        chunk = upstream.recv(65536)
                        if not chunk:
                            break
                        self.connection.sendall(chunk)
                        total += len(chunk)
            except (ValueError, OSError, UnicodeError):
                self.audit(host, "denied-or-unreachable")
                try:
                    self.send_error(403, "Destination unavailable under VM policy")
                except OSError:
                    pass
            finally:
                self.close_connection = True
                if upstream:
                    upstream.close()
                slots.release()

        def do_CONNECT(self):
            self.dispatch(tunnel=True)

        def do_GET(self):
            self.dispatch()

        def do_HEAD(self):
            self.dispatch()

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server
