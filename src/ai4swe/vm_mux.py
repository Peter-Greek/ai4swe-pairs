"""Bounded multiplexing over one QEMU chardev; no guest-selected host endpoints.

The host side connects only to its own fixed vendor proxy. The guest side
listens on guest loopback. This replaces unsupported Windows guestfwd exec.
"""
from __future__ import annotations

import argparse
import hmac
import secrets
import socket
import socketserver
import struct
import threading
from pathlib import Path

HEADER = struct.Struct("!BII")
OPEN, DATA, CLOSE, HELLO = 1, 2, 3, 4
MAX_FRAME = 65536


def low_latency(sock):
    if sock.family in (socket.AF_INET, socket.AF_INET6):
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)


def exact(sock, count):
    parts = bytearray()
    while len(parts) < count:
        chunk = sock.recv(count - len(parts))
        if not chunk:
            raise EOFError("Tunnel closed")
        parts.extend(chunk)
    return bytes(parts)


def frame(sock):
    op, identifier, size = HEADER.unpack(exact(sock, HEADER.size))
    if op not in (OPEN, DATA, CLOSE, HELLO) or size > MAX_FRAME:
        raise ValueError("Invalid tunnel frame")
    return op, identifier, exact(sock, size) if size else b""


class Peer:
    def __init__(self, sock, connect=None, token=None):
        low_latency(sock)
        self.sock, self.connect, self.token = sock, connect, token
        self.send_lock, self.lock = threading.Lock(), threading.Lock()
        self.channels, self.counter = {}, secrets.randbelow(2**30)

    def send(self, op, identifier, data=b""):
        if len(data) > MAX_FRAME:
            raise ValueError("Frame bound")
        with self.send_lock:
            self.sock.sendall(HEADER.pack(op, identifier, len(data)) + data)

    def close(self, identifier, notify=True):
        with self.lock:
            target = self.channels.pop(identifier, None)
        if target:
            try:
                target.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            target.close()
            if notify:
                try:
                    self.send(CLOSE, identifier)
                except OSError:
                    pass

    def attach(self, identifier, target):
        low_latency(target)
        with self.lock:
            if len(self.channels) >= 24 or identifier in self.channels:
                target.close()
                raise ValueError("Tunnel connection bound")
            self.channels[identifier] = target
        target.settimeout(900)

        def pump():
            total = 0
            try:
                while total < 512 * 1024**2:
                    chunk = target.recv(MAX_FRAME)
                    if not chunk:
                        return
                    self.send(DATA, identifier, chunk)
                    total += len(chunk)
            except (OSError, ValueError):
                pass
            finally:
                self.close(identifier)
        threading.Thread(target=pump, daemon=True).start()

    def accepted(self, target):
        with self.lock:
            self.counter += 1
            identifier = self.counter
        self.send(OPEN, identifier)
        self.attach(identifier, target)

    def run(self):
        try:
            while True:
                op, identifier, payload = frame(self.sock)
                if op == OPEN and self.connect and not payload:
                    try:
                        self.attach(identifier, self.connect())
                    except (OSError, ValueError):
                        self.send(CLOSE, identifier)
                elif op == DATA:
                    with self.lock:
                        target = self.channels.get(identifier)
                    if target:
                        try:
                            target.sendall(payload)
                        except OSError:
                            self.close(identifier)
                elif op == CLOSE and not payload:
                    self.close(identifier, notify=False)
                elif op == HELLO and identifier == 0 and self.token and hmac.compare_digest(payload, self.token.encode()):
                    # A guest service restart can reuse QEMU's persistent
                    # chardev stream. Reset its virtual channels and acknowledge.
                    for old in list(self.channels):
                        self.close(old, notify=False)
                    self.send(HELLO, 0, b"ready")
                else:
                    raise ValueError("Unexpected tunnel command")
        except (OSError, EOFError, ValueError):
            pass
        finally:
            for identifier in list(self.channels):
                self.close(identifier, notify=False)
            self.sock.close()


def start_gateway(proxy_port, token):
    class Handler(socketserver.BaseRequestHandler):
        def handle(self):
            low_latency(self.request)
            self.request.settimeout(900)
            try:
                op, identifier, supplied = frame(self.request)
                if op != HELLO or identifier != 0 or not hmac.compare_digest(supplied, token.encode()):
                    return
                self.request.settimeout(None)  # Session lifetime is bounded by the VM supervisor.
                self.request.sendall(HEADER.pack(HELLO, 0, 5) + b"ready")
                Peer(self.request, connect=lambda: socket.create_connection(("127.0.0.1", proxy_port), timeout=10),
                     token=token).run()
            except (OSError, EOFError, ValueError):
                return
    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def guest(token):
    upstream = socket.create_connection(("10.0.2.100", 3128), timeout=15)
    upstream.settimeout(20)
    peer = Peer(upstream)
    peer.send(HELLO, 0, token.encode())
    if frame(upstream) != (HELLO, 0, b"ready"):
        raise ValueError("Vendor tunnel did not acknowledge this guest")
    upstream.settimeout(None)
    class Handler(socketserver.BaseRequestHandler):
        def handle(self):
            # Transfer ownership beyond BaseServer's automatic handler cleanup.
            client = self.request.dup()
            try:
                peer.accepted(client)
            except (OSError, ValueError):
                client.close()
    # BaseServer.shutdown_request would half-close the original socket and its
    # duplicate; override it so the peer owns the connection lifetime.
    class Server(socketserver.ThreadingTCPServer):
        allow_reuse_address = True
        daemon_threads = True

        def shutdown_request(self, request):
            request.close()
    server = Server(("127.0.0.1", 3128), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    peer.run()
    server.shutdown()
    server.server_close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--token-file", required=True)
    options = parser.parse_args()
    guest(Path(options.token_file).read_text().strip())
