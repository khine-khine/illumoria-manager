#!/usr/bin/env python3
"""Illumoria WebSocket -> SSH proxy (own implementation).

Accepts HTTP Upgrade (WebSocket) or plain HTTP payload requests on a TCP
port, replies 101, then relays the stream to local SSH (127.0.0.1:22).
After the upgrade it auto-detects whether the client speaks real
WebSocket frames (binary, masked) or a plain raw stream (payload style
used by some injector apps) and relays accordingly.
Usage: ws_proxy.py PORT [CERT KEY]   (CERT+KEY => WSS/TLS)
"""
import socket, ssl, struct, sys, threading

TARGET = ("127.0.0.1", 22)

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

def relay_plain(client, upstream, first=b""):
    def pump(src, dst, initial=b""):
        try:
            if initial:
                dst.sendall(initial)
            while True:
                data = src.recv(65536)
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
    t = threading.Thread(target=pump, args=(upstream, client), daemon=True)
    t.start()
    pump(client, upstream, first)

def relay_ws(client, upstream):
    def up_to_client():
        try:
            while True:
                data = upstream.recv(65536)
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
        upstream = socket.create_connection(TARGET, timeout=10)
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
        # Peek first byte to decide framed vs plain. If the client waits
        # for the SSH banner first, fall back to plain after 3s.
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

def main():
    port = int(sys.argv[1])
    ctx = None
    if len(sys.argv) >= 4:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(sys.argv[2], sys.argv[3])
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("0.0.0.0", port))
    srv.listen(200)
    print("illumoria ws-proxy listening on %d tls=%s" % (port, bool(ctx)), flush=True)
    while True:
        conn, _ = srv.accept()
        if ctx:
            try:
                conn = ctx.wrap_socket(conn, server_side=True)
            except (ssl.SSLError, OSError):
                conn.close()
                continue
        threading.Thread(target=handle, args=(conn,), daemon=True).start()

if __name__ == "__main__":
    main()
