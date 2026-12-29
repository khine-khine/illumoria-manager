#!/usr/bin/env python3
"""OpenVPN Payload Proxy: HTTP payload / CONNECT proxy -> OpenVPN TCP.

Channel404 parity (default port 2053). Reuses the DT Proxy payload
logic (servers/dt_proxy.py): tunnel apps send an HTTP GET upgrade
payload or CONNECT, get a 101/200 reply, then speak OpenVPN TCP
(2-byte length-prefixed stream) through the same connection.
Direct OpenVPN TCP without a payload is also passed through raw.
Any payload bytes pipelined after the HTTP headers are forwarded,
not dropped.
Usage: ovpn_payload_proxy.py [port] [target_host] [target_port]
Defaults: 2053 127.0.0.1 7505 (OpenVPN TCP marker port; install
passes 1194 instead when TCP OpenVPN runs on 1194).
"""
import socket, sys, threading

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 2053
TARGET = (sys.argv[2] if len(sys.argv) > 2 else "127.0.0.1",
          int(sys.argv[3]) if len(sys.argv) > 3 else 7505)

HTTP_METHODS = (b"GET ", b"POST", b"HEAD", b"PUT ", b"OPTI", b"DELE",
                b"PATC")


def relay(a, b):
    try:
        while True:
            data = a.recv(65536)
            if not data:
                break
            b.sendall(data)
    except OSError:
        pass
    finally:
        for s in (a, b):
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


def _split_headers(buf):
    """(head, rest) at the HTTP header terminator, else (None, buf)."""
    for sep in (b"\r\n\r\n", b"\n\n"):
        idx = buf.find(sep)
        if idx != -1:
            return buf[:idx], buf[idx + len(sep):]
    return None, buf


def handle(client):
    upstream = None
    try:
        client.settimeout(15)
        buf = b""
        head = rest = None
        while len(buf) < 16384:
            chunk = client.recv(4096)
            if not chunk:
                client.close()
                return
            buf += chunk
            head, rest = _split_headers(buf)
            if head is not None:
                break
            # Not HTTP at all (direct OpenVPN TCP starts with a
            # 2-byte length prefix): stop waiting for headers.
            # A short prefix of CONNECT/a method may still be HTTP
            # arriving in small pieces, so keep waiting for those.
            upper = buf.upper()
            maybe_http = (b"CONNECT".startswith(upper[:8])
                          or upper[:8].startswith(b"CONNECT")
                          or any(m.startswith(upper[:4])
                                 or upper[:4] == m
                                 for m in HTTP_METHODS))
            if len(buf) >= 4 and not maybe_http:
                break
        upstream = socket.create_connection(TARGET, timeout=10)
        if head is not None and head[:8].upper().startswith(b"CONNECT"):
            client.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            if rest:
                upstream.sendall(rest)
        elif head is not None and head[:4].upper() in HTTP_METHODS:
            client.sendall(b"HTTP/1.1 101 Switching Protocols\r\n"
                           b"Upgrade: websocket\r\n"
                           b"Connection: Upgrade\r\n\r\n")
            if rest:
                upstream.sendall(rest)
        else:
            # Direct OpenVPN TCP (or payload-less): forward as-is.
            upstream.sendall(buf)
        client.settimeout(None)
        t = threading.Thread(target=relay, args=(client, upstream),
                             daemon=True)
        t.start()
        relay(upstream, client)
    except OSError:
        try:
            client.close()
        except OSError:
            pass
        if upstream is not None:
            try:
                upstream.close()
            except OSError:
                pass


def main():
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("0.0.0.0", PORT))
    srv.listen(256)
    print("ovpn-payload-proxy listening on %d -> %s:%d"
          % (PORT, TARGET[0], TARGET[1]), flush=True)
    while True:
        client, _ = srv.accept()
        threading.Thread(target=handle, args=(client,),
                         daemon=True).start()


if __name__ == "__main__":
    main()
