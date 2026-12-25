# the page loads only its own files and cannot be embedded in another site
SAFE = (
    "Content-Security-Policy: default-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'\r\n"
    "X-Content-Type-Options: nosniff\r\n"
    "Referrer-Policy: no-referrer\r\n"
)

FILES = {
    "/": ("web/index.html", "text/html; charset=utf-8"),
    "/script.js": ("web/script.js", "text/javascript; charset=utf-8"),
    "/trail.js": ("web/trail.js", "text/javascript; charset=utf-8"),
    "/style.css": ("web/style.css", "text/css; charset=utf-8"),
    "/stars.js": ("web/stars.js", "text/javascript; charset=utf-8"),
    "/stars.css": ("web/stars.css", "text/css; charset=utf-8"),
    "/login.css": ("web/login.css", "text/css; charset=utf-8"),
    "/login.js": ("web/login.js", "text/javascript; charset=utf-8"),
    "/setup.css": ("web/setup.css", "text/css; charset=utf-8"),
    "/ca.cer": ("certs/ca.cer", "application/x-x509-ca-cert"),
    "/noise.png": ("web/noise.png", "image/png"),
    "/manifest.json": ("web/manifest.json", "application/manifest+json"),
    "/icon.png": ("web/icon.png", "image/png"),
}


def read_head(c):
    data = b""
    while b"\r\n\r\n" not in data:
        part = c.recv(4096)
        if not part or len(data) > 16384:
            return None
        data += part
    return data.split(b"\r\n\r\n", 1)


def read_headers(lines):
    headers = {}
    for line in lines:
        name, _, value = line.partition(":")
        headers[name.lower()] = value.strip()
    return headers


def read_request(c):
    parts = read_head(c)
    if not parts:
        return None
    head, body = parts
    lines = head.decode("latin-1").split("\r\n")
    method, path, _ = lines[0].split()
    headers = read_headers(lines[1:])

    size = int(headers.get("content-length", 0))
    if size < 0 or size > 4096:
        return None
    while len(body) < size:
        part = c.recv(4096)
        if not part:
            return None
        body += part
    return method, path, headers, body[:size]


def send_status(c, status, *headers):
    lines = [f"HTTP/1.1 {status}", *headers]
    if not status.startswith("204"):
        lines.append("Content-Length: 0")
    c.sendall(("\r\n".join(lines) + "\r\n\r\n").encode())


def send_body(c, ctype, body, status="200 OK"):
    head = f"HTTP/1.1 {status}\r\nContent-Type: {ctype}\r\nContent-Length: {len(body)}\r\n{SAFE}"
    if ctype == "application/json":
        head += "Cache-Control: no-store\r\n"
    c.sendall(head.encode() + b"\r\n" + body)


def send_html(c, name, status="200 OK", **words):
    with open(name, encoding="utf-8") as f:
        text = f.read()
    for word, value in words.items():
        text = text.replace("{" + word + "}", value)
    send_body(c, "text/html; charset=utf-8", text.encode(), status)


def send_file(c, path):
    name, ctype = FILES[path]
    try:
        with open(name, "rb") as f:
            body = f.read()
    except OSError:
        send_status(c, "404 Not Found")
        return
    send_body(c, ctype, body)
