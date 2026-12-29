#!/usr/bin/env python3
"""Illumoria WebSockets Proxy v1 (own implementation).

Accepts HTTP Upgrade (WebSocket) or plain HTTP payload requests, replies
101, then relays to a local target. Header x-illumoria-port chooses the
target port per connection (x-channel404-port also accepted for payload
compatibility); default SSH 22. Targets are allowlist-only (no open relay
to arbitrary localhost ports). TCP_NODELAY, 64 KiB buffers, 5s dial timeout.
Usage: ws_proxy.py PORT [CERT KEY]                 (legacy single port)
       ws_proxy.py --ports 80,8080 --allow 22,1194 [--cert C --key K]
       ws_proxy.py --legacy PORT [CERT KEY]        (header ignored, SSH only)
"""
import select, socket, ssl, struct, sys, threading

DEFAULT_TARGET_PORT = 22
DEFAULT_ALLOW = {22, 2222, 444, 1194, 7505, 8080}
ALLOW_PORTS = set(DEFAULT_ALLOW)
LEGACY = False
LISTEN_PORTS = set()
BUF = 65536
DIAL_TIMEOUT = 5

def _nodelay(sock):
    try:
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    except OSError:
        pass

def parse_target_port(head):
    """x-illumoria-port / x-channel404-port header -> int, default 22.
    Raises ValueError on malformed or non-allowlisted port."""
    value = None
    for line in head.split(b"\r\n")[1:]:
        low = line.lower()
        if low.startswith(b"x-illumoria-port:") or \
                low.startswith(b"x-channel404-port:"):
            value = line.split(b":", 1)[1].strip()
    if value is None or LEGACY:
        return DEFAULT_TARGET_PORT
    try:
        port = int(value)
    except ValueError:
        raise ValueError("bad target port header")
    if port not in ALLOW_PORTS or port in LISTEN_PORTS:
        raise ValueError("target port not allowlisted: %d" % port)
    return port

def recv_exact(sock, n):
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("closed")
        buf += chunk
    return buf

def ws_read_frame(sock):
    """Return (opcode, payload) for one WebSocket frame."""
    b1, b2 = recv_exact(sock, 2)
    opcode = b1 & 0x0F
    masked = b2 & 0x80
    length = b2 & 0x7F
    if length == 126:
        length = struct.unpack(">H", recv_exact(sock, 2))[0]
    elif length == 127:
        length = struct.unpack(">Q", recv_exact(sock, 8))[0]
    mask = recv_exact(sock, 4) if masked else b""
    payload = recv_exact(sock, length) if length else b""
    if masked:
        payload = bytes(p ^ mask[i % 4] for i, p in enumerate(payload))
    return opcode, payload

def ws_send_frame(sock, payload):
    header = bytes([0x82])
    n = len(payload)
    if n < 126:
        header += bytes([n])
    elif n < 65536:
        header += bytes([126]) + struct.pack(">H", n)
    else:
        header += bytes([127]) + struct.pack(">Q", n)
    sock.sendall(header + payload)

def relay_plain(client, upstream, first=b"", upstream_first=b""):
    def pump(src, dst, initial=b""):
        try:
            if initial:
                dst.sendall(initial)
            while True:
                data = src.recv(BUF)
                if not data:
                    break
                dst.sendall(data)
        except OSError:
            pass
        finally:
            try:
                dst.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
    t = threading.Thread(target=pump, args=(upstream, client, upstream_first), daemon=True)
    t.start()
    pump(client, upstream, first)

def relay_ws(client, upstream):
    def up_to_client():
        try:
            while True:
                data = upstream.recv(BUF)
                if not data:
                    break
                ws_send_frame(client, data)
        except OSError:
            pass
        finally:
            try:
                client.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
    t = threading.Thread(target=up_to_client, daemon=True)
    t.start()
    try:
        while True:
            opcode, payload = ws_read_frame(client)
            if opcode == 0x8:  # close
                break
            if opcode == 0x9:  # ping -> pong
                client.sendall(bytes([0x8A, len(payload)]) + payload)
                continue
            if payload:
                upstream.sendall(payload)
    except (OSError, ConnectionError):
        pass
    finally:
        try:
            upstream.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

class Buffered:
    """Socket wrapper with a pre-read prefix (MSG_PEEK breaks on TLS)."""
    def __init__(self, sock, prefix=b""):
        self._sock = sock
        self._buf = prefix
    def recv(self, n, flags=0):
        if self._buf:
            out, self._buf = self._buf[:n], self._buf[n:]
            return out
        return self._sock.recv(n)
    def sendall(self, data):
        return self._sock.sendall(data)
    def shutdown(self, how):
        return self._sock.shutdown(how)
    def settimeout(self, t):
        return self._sock.settimeout(t)
    def close(self):
        return self._sock.close()

def handle(client):
    try:
        client.settimeout(30)
        request = b""
        while b"\r\n\r\n" not in request and len(request) < 16384:
            chunk = client.recv(4096)
            if not chunk:
                return
            request += chunk
        head, _, rest = request.partition(b"\r\n\r\n")
        try:
            target_port = parse_target_port(head)
        except ValueError:
            client.sendall(b"HTTP/1.1 403 Forbidden\r\n"
                           b"Content-Length: 0\r\n\r\n")
            return
        _nodelay(client)
        upstream = socket.create_connection(
            ("127.0.0.1", target_port), timeout=DIAL_TIMEOUT)
        _nodelay(upstream)
        # Extract Sec-WebSocket-Key for a correct 101 response when present.
        key = None
        for line in head.split(b"\r\n")[1:]:
            if line.lower().startswith(b"sec-websocket-key:"):
                key = line.split(b":", 1)[1].strip()
        if key:
            import base64, hashlib
            accept = base64.b64encode(hashlib.sha1(
                key + b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11").digest())
            resp = (b"HTTP/1.1 101 Switching Protocols\r\n"
                    b"Upgrade: websocket\r\nConnection: Upgrade\r\n"
                    b"Sec-WebSocket-Accept: " + accept + b"\r\n\r\n")
        else:
            resp = (b"HTTP/1.1 101 Switching Protocols\r\n"
                    b"Upgrade: websocket\r\nConnection: Upgrade\r\n\r\n")
        client.sendall(resp)
        client.settimeout(None)
        if rest:
            # Bytes already after headers: framed or plain?
            if rest[:4] == b"SSH-" or rest[:1] not in (b"\x82", b"\x81", b"\x80"):
                relay_plain(client, upstream, rest)
            else:
                # Re-inject framed bytes via a socket wrapper is complex;
                # injector clients wait for 101 before sending, so treat
                # leftover as plain.
                relay_plain(client, upstream, rest)
            return
        # Decide framed vs plain without delaying the banner: whichever
        # side speaks first wins (framed clients send a frame; payload
        # clients wait for the SSH/OpenVPN banner). 3s silence -> plain.
        try:
            ready, _, _ = select.select([client, upstream], [], [], 3)
        except (OSError, ValueError):
            ready = []
        if upstream in ready and client not in ready:
            relay_plain(client, upstream, upstream_first=upstream.recv(BUF))
            return
        first = b""
        if client in ready:
            client.settimeout(3)
            try:
                first = client.recv(1)
            except (socket.timeout, TimeoutError, ssl.SSLError):
                first = b""
            client.settimeout(None)
        client = Buffered(client, first)
        if first in (b"\x82", b"\x81", b"\x80"):
            relay_ws(client, upstream)
        else:
            relay_plain(client, upstream)
    except (OSError, ConnectionError):
        pass
    finally:
        try:
            client.close()
        except OSError:
            pass

def _serve(port, ctx):
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("0.0.0.0", port))
    srv.listen(200)
    print("illumoria ws-proxy v1 listening on %d tls=%s allow=%s legacy=%s"
          % (port, bool(ctx), ",".join(str(p) for p in sorted(ALLOW_PORTS)),
             LEGACY), flush=True)
    while True:
        conn, _ = srv.accept()
        if ctx:
            try:
                conn = ctx.wrap_socket(conn, server_side=True)
            except (ssl.SSLError, OSError):
                conn.close()
                continue
        threading.Thread(target=handle, args=(conn,), daemon=True).start()

def main(argv=None):
    global ALLOW_PORTS, LEGACY, LISTEN_PORTS
    args = list(sys.argv[1:] if argv is None else argv)
    ports, cert, key = [], None, None
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--ports":
            ports = [int(x) for x in args[i + 1].split(",") if x.strip()]
            i += 2
        elif a == "--allow":
            ALLOW_PORTS = {int(x) for x in args[i + 1].split(",") if x.strip()}
            i += 2
        elif a == "--cert":
            cert = args[i + 1]; i += 2
        elif a == "--key":
            key = args[i + 1]; i += 2
        elif a == "--legacy":
            LEGACY = True; i += 1
        elif a.isdigit():
            ports.append(int(a)); i += 1
        else:  # legacy positional CERT KEY
            cert, key = a, args[i + 1]; i += 2
    LISTEN_PORTS = set(ports)
    if not ports:
        raise SystemExit("usage: ws_proxy.py --ports 80[,8080] [--allow 22,1194]")
    ctx = None
    if cert and key:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(cert, key)
    threads = [threading.Thread(target=_serve, args=(p, ctx), daemon=True)
               for p in ports]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

if __name__ == "__main__":
    main()
