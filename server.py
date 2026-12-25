import ipaddress
import os
import signal
import socket
import ssl
import sys
import threading

from remote import devices, https, login, mouse, name
from remote.routes import handle
from remote.systems import system

PORT = 1234
MAX_CLIENTS = 40
IDLE = 30

slots = threading.Semaphore(MAX_CLIENTS)


def secure(c):
    # an https connection starts with byte 0x16; one port serves both kinds
    if c.recv(1, socket.MSG_PEEK) != b"\x16":
        return c
    if not https.context:
        # Safari tries https first for a name; closing at once makes it use http
        raise ConnectionError("https is off")
    return https.context.wrap_socket(c, server_side=True)


def client(c, ip):
    # the connection stays open for more requests, so https does not start again each time
    c.settimeout(IDLE)
    # send small answers right away
    c.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    try:
        c = secure(c)
        while handle(c, ip):
            pass
    except (TimeoutError, ConnectionError, ssl.SSLError):
        # the phone left or does not trust the certificate yet
        pass
    except (ValueError, OSError) as e:
        print("bad request:", e)
    finally:
        c.close()
        slots.release()


def accept_clients(s):
    while True:
        try:
            c, adr = s.accept()
        except TimeoutError:
            continue
        # local network only, with a limited number of connections
        if not ipaddress.ip_address(adr[0]).is_private or not slots.acquire(blocking=False):
            c.close()
            continue
        threading.Thread(target=client, args=(c, adr[0]), daemon=True).start()


def serve():
    login.start()
    for problem in system.problems():
        print("warning:", problem)
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if sys.platform == "win32":
        # Ctrl+C does not interrupt accept on Windows, so it wakes up every second
        s.settimeout(1)
    else:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("0.0.0.0", PORT))
    s.listen()
    kind = "https" if https.start() else "http"
    if name.start():
        print(f"open {kind}://{name.NAME}:{PORT} on the phone")
    if https.context:
        print(f"new phone: open http://{name.main_ip()}:{PORT} first")

    # systemd stops with SIGTERM; treat it like Ctrl+C
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        accept_clients(s)
    except KeyboardInterrupt:
        pass
    finally:
        s.close()
        mouse.drop()


def main():
    # systemd starts the server from another folder
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    devices.open_db()

    match sys.argv[1:]:
        case []:
            serve()
        case ["https"]:
            https.create()
        case ["devices"]:
            devices.show()
        case ["forget", number] if number.isdecimal():
            print("Device removed" if devices.forget(int(number)) else "No such device")
        case _:
            sys.exit("Usage: python3 server.py [https | devices | forget NUMBER]")


if __name__ == "__main__":
    main()
