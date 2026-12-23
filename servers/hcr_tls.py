#!/usr/bin/env python3
"""Illumoria HCR-equivalent TLS tunnel.

HCR (HTTP/Custom Relay) is a proprietary framed protocol with no public
spec; official HCR clients will not connect here. This equivalent covers
the same use case: TLS-wrapped SSH on a dedicated port with a real
(Let's Encrypt) certificate and SNI hostname.
Usage: hcr_tls.py PORT CERT KEY   (CERT=none KEY=none => plain TCP,
single-screen TLS-off mode)
"""
import socket, ssl, sys, threading

TARGET = ("127.0.0.1", 22)

def pump(src, dst):
    try:
        while True:
            data = src.recv(16384)
            if not data:
                break
            dst.sendall(data)
    except OSError:
        pass
    for s in (src, dst):
        try:
            s.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

def handle(client):
    try:
        upstream = socket.create_connection(TARGET, timeout=10)
    except OSError:
        client.close()
        return
    threading.Thread(target=pump, args=(client, upstream), daemon=True).start()
    pump(upstream, client)

def main():
    port, cert, key = int(sys.argv[1]), sys.argv[2], sys.argv[3]
    ctx = None
    if cert != "none":
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(cert, key)
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("0.0.0.0", port))
    srv.listen(200)
    print("illumoria hcr listening on %d/tcp tls=%s" % (port, bool(ctx)),
          flush=True)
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
