"""Shared fixture that drops one selected reply from the native test DB."""

import http.client
import json
import socket
import socketserver
from contextlib import contextmanager
from threading import Thread


class UnixHttp(http.client.HTTPConnection):
    def __init__(self, path):
        super().__init__("localhost", timeout=10)
        self.path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(str(self.path))


class DropRelay(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True

    def __init__(self, path, upstream, invocation):
        self.upstream = upstream
        self.invocation = invocation
        self.forwards = 0
        self.settled = False
        self.failures = []
        super().__init__(str(path), DropHandler)


class DropHandler(socketserver.StreamRequestHandler):
    def handle(self):
        server = self.server
        assert isinstance(server, DropRelay)
        try:
            line = self.rfile.readline()
            if not line:
                return
            method, route, _ = line.decode("ascii").split(" ", 2)
            headers = {}
            while True:
                line = self.rfile.readline()
                if line in (b"\r\n", b"\n"):
                    break
                key, value = line.decode("latin-1").split(":", 1)
                headers[key.strip()] = value.strip()
            payload = self.rfile.read(int(headers["Content-Length"]))
            request = json.loads(payload)
            target = request.get("invocation_id") == server.invocation
            if target:
                assert route == "/execute_query" and method == "POST"
                server.forwards += 1
            upstream = UnixHttp(server.upstream)
            try:
                upstream.request(method, route, body=payload, headers=headers)
                reply = upstream.getresponse()
                body = reply.read()
                if target:
                    assert reply.status == 200, (reply.status, body)
                    assert (
                        json.loads(body)["outcome"]["settlement"]
                        == "committed"
                    )
                    server.settled = True
                    return
                response = (
                    f"HTTP/1.1 {reply.status} {reply.reason}\r\n"
                    f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\n"
                    "Connection: close\r\n\r\n"
                ).encode() + body
                self.wfile.write(response)
            finally:
                upstream.close()
        except Exception as exc:
            server.failures.append(exc)


@contextmanager
def drop_relay(path, upstream, invocation):
    relay = DropRelay(path, upstream, invocation)
    thread = Thread(
        target=relay.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True
    )
    thread.start()
    try:
        yield relay
    finally:
        relay.shutdown()
        relay.server_close()
        thread.join(timeout=8)
