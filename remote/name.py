import ipaddress
import socket
import struct
import sys
import threading

# phones look for names ending in .local with multicast DNS; this answers for one name
NAME = "remote.local"
GROUP = "224.0.0.251"
PORT = 5353
TTL = 120
A, NSEC, IN = 1, 47, 1
# "this is the only owner of the name", "please answer only to me"
FLUSH = UNICAST = 0x8000
VIRTUAL = ("lo", "veth", "docker", "br-", "virbr")


def pack_name(name):
    parts = [bytes([len(p)]) + p.encode() for p in name.split(".")]
    return b"".join(parts) + b"\0"


def read_name(data, pos):
    # a name can end with a pointer to an earlier one
    parts, end = [], None
    for _ in range(30):
        size = data[pos]
        if size >= 0xC0:
            end = end or pos + 2
            pos = struct.unpack_from("!H", data, pos)[0] & 0x3FFF
        elif size == 0:
            return ".".join(parts).lower(), end or pos + 1
        else:
            parts.append(data[pos + 1:pos + 1 + size].decode("latin-1"))
            pos += size + 1
    raise ValueError("bad name")


def find_question(data):
    # returns the question about our name: (type, class), or None
    _, flags, count = struct.unpack_from("!HHH", data)
    if flags & 0x8000:
        return None
    pos = 12
    for _ in range(count):
        name, pos = read_name(data, pos)
        kind, group = struct.unpack_from("!HH", data, pos)
        pos += 4
        if name == NAME:
            return kind, group
    return None


def record(kind, group, body):
    return pack_name(NAME) + struct.pack("!HHIH", kind, group, TTL, len(body)) + body


def make_answer(ip, flush=FLUSH, number=0, question=b""):
    # NSEC says there is only an A record, so the phone does not wait for IPv6
    only_a = pack_name(NAME) + bytes([0, 1, 0x40])
    head = struct.pack("!HHHHHH", number, 0x8400, 1 if question else 0, 2, 0, 0)
    return head + question + record(A, IN | flush, socket.inet_aton(ip)) + record(NSEC, IN | flush, only_a)


def my_ip(other):
    # the address this laptop uses to reach the other device; sends nothing
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect((other, PORT))
        return s.getsockname()[0]


def main_ip():
    # the address used for the internet
    try:
        return my_ip("192.0.2.1")
    except OSError:
        return "LAPTOP_IP"


def answer(s, data, adr):
    question = find_question(data)
    if not question or not ipaddress.ip_address(adr[0]).is_private:
        return
    kind, group = question
    ip = my_ip(adr[0])
    if adr[1] != PORT:
        # a simple DNS client: repeat its number and question
        number = struct.unpack_from("!H", data)[0]
        asked = pack_name(NAME) + struct.pack("!HH", kind, IN)
        s.sendto(make_answer(ip, 0, number, asked), adr)
        return
    if group & UNICAST:
        s.sendto(make_answer(ip), adr)
    s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(ip))
    s.sendto(make_answer(ip), (GROUP, PORT))


def join(s, index):
    group = socket.inet_aton(GROUP)
    if sys.platform == "win32":
        place = group + struct.pack("!I", index)
    else:
        place = group + struct.pack("4si", bytes(4), index)
    s.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, place)


def open_socket():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    # browsers and system services listen on the same port
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    if hasattr(socket, "SO_REUSEPORT"):
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
    s.bind(("", PORT))
    s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 255)
    for index, card in socket.if_nameindex():
        if not card.startswith(VIRTUAL):
            try:
                join(s, index)
            except OSError:
                pass
    return s


def listen(s):
    while True:
        try:
            answer(s, *s.recvfrom(9000))
        except (OSError, ValueError, IndexError, struct.error):
            # a broken packet, or the network is down for a moment
            pass


def start():
    try:
        s = open_socket()
    except OSError as e:
        print("the name", NAME, "does not work:", e)
        return False
    threading.Thread(target=listen, args=(s,), daemon=True).start()
    return True
