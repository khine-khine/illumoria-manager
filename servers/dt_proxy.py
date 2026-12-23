#!/usr/bin/env python3
"""DT Proxy-equivalent: HTTP payload / CONNECT proxy -> SSH.

reference manager's DT Proxy serves the DTunnel app (proprietary DTunnel
protocol, subscription-validated). This equivalent accepts the common
payload shapes tunnel apps send (HTTP GET upgrade payload, CONNECT,
plain SSH) on one port and relays to local SSH. Official DTunnel app
in DTunnel-protocol mode will NOT connect; SSH+payload mode will.
Usage: dt_proxy.py [port] [target_host] [target_port]
"""
import socket, sys, threading

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
TARGET = (sys.argv[2] if len(sys.argv) > 2 else "127.0.0.1",
          int(sys.argv[3]) if len(sys.argv) > 3 else 22)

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

def handle(client):
    try:
        client.settimeout(15)
        buf = b""
        while b"\r\n\r\n" not in buf and len(buf) < 16384:
            chunk = client.recv(4096)
            if not chunk:
                client.close(); return
            buf += chunk
            if buf.startswith(b"SSH-"):
                break
        upstream = socket.create_connection(TARGET, timeout=10)
        if buf.startswith(b"SSH-"):
            upstream.sendall(buf)
        elif buf[:8].upper().startswith(b"CONNECT"):
            client.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
        elif buf[:4].upper() in (b"GET ", b"POST", b"HEAD", b"PUT ", b"OPTI"):
            client.sendall(b"HTTP/1.1 101 Switching Protocols\r\n"
                           b"Upgrade: websocket\r\nConnection: Upgrade\r\n\r\n")
        else:
            client.sendall(b"HTTP/1.1 400 Bad Request\r\n\r\n")
            client.close(); upstream.close(); return
        client.settimeout(None)
        t = threading.Thread(target=relay, args=(client, upstream), daemon=True)
        t.start()
        relay(upstream, client)
    except OSError:
        try:
            client.close()
        except OSError:
            pass

def main():
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("0.0.0.0", PORT))
    srv.listen(256)
    print("dt-proxy listening on %d -> %s:%d" % (PORT, TARGET[0], TARGET[1]), flush=True)
    while True:
        client, _ = srv.accept()
        threading.Thread(target=handle, args=(client,), daemon=True).start()

if __name__ == "__main__":
    main()
