import ipaddress
import os
import signal
import socket
import sys
import threading

from remote import devices, login, mouse
from remote.routes import handle

PORT = 1234
MAX_CLIENTS = 40

slots = threading.Semaphore(MAX_CLIENTS)


def client(c, ip):
    c.settimeout(10)
    try:
        handle(c, ip)
    except (ValueError, OSError) as e:
        print("bad request:", e)
    finally:
        c.close()
        slots.release()


def accept_clients(s):
    while True:
        c, adr = s.accept()
        # local network only, with a limited number of connections
        if not ipaddress.ip_address(adr[0]).is_private or not slots.acquire(blocking=False):
            c.close()
            continue
        threading.Thread(target=client, args=(c, adr[0]), daemon=True).start()


def serve():
    login.start()
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("0.0.0.0", PORT))
    s.listen()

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
        case ["devices"]:
            devices.show()
        case ["forget", number] if number.isdecimal():
            print("Device removed" if devices.forget(int(number)) else "No such device")
        case _:
            sys.exit("Usage: python3 server.py [devices | forget NUMBER]")


if __name__ == "__main__":
    main()
