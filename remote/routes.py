import json
from urllib.parse import unquote

from remote import keyboard, login, mouse, power, sound, windows
from remote.connection import FILES, read_request, send_body, send_file, send_status

# work without login
PUBLIC = ("/style.css", "/login.css", "/login.js", "/noise.png", "/manifest.json", "/icon.png")
# very frequent, not printed
QUIET = ("/state", "/move", "/scroll")


def handle(c, ip):
    req = read_request(c)
    if not req:
        return
    method, url, headers, body = req
    parts = url.split("?")
    path = parts[0]
    query = parts[1] if len(parts) > 1 else ""
    if path not in QUIET:
        print(ip, path)

    if path == "/login":
        if method == "POST":
            login.log_in(c, ip, headers, body)
        else:
            login.send_page(c, "200 OK")
    elif path not in PUBLIC and not login.logged_in(headers, ip):
        refuse(c, path)
    elif path in FILES:
        send_file(c, path)
    elif path == "/state":
        send_body(c, "application/json", json.dumps(get_state()).encode())
    else:
        run_command(path, query)
        send_status(c, "204 No Content")


def refuse(c, path):
    if path == "/":
        send_status(c, "303 See Other", "Location: /login")
    else:
        send_status(c, "401 Unauthorized")


def run_command(path, query):
    match path:
        # mouse
        case "/move":
            mouse.move(query)
        case "/scroll":
            mouse.scroll(query)
        case "/click" | "/right" | "/middle" | "/back" | "/forward":
            mouse.click(path)
        case "/grab":
            mouse.grab()
        case "/drop":
            mouse.drop()

        # keyboard and slides
        case "/type":
            keyboard.type_text(unquote(query))
        case "/backspace":
            keyboard.backspace(query)
        case "/enter":
            keyboard.press(keyboard.ENTER)
        case "/slide-next":
            keyboard.press(keyboard.RIGHT)
        case "/slide-prev":
            keyboard.press(keyboard.LEFT)

        # sound
        case "/up":
            sound.louder()
        case "/down":
            sound.quieter()
        case "/mute":
            sound.toggle_mute()
        case "/volume":
            sound.set_volume(query)
        case "/play-pause" | "/previous" | "/next":
            sound.player(path[1:])

        # windows and laptop
        case "/window":
            windows.focus_window(query)
        case "/workspace":
            windows.swipe_workspace(query)
        case "/lock":
            power.lock_screen()
        case "/sleep":
            power.set_sleep(query)


def get_state():
    window, all_windows = windows.get_windows()
    volume, muted = sound.get_volume()
    playing, title, left = sound.get_song()
    return {
        "window": window,
        "windows": all_windows,
        "volume": volume,
        "muted": muted,
        "playing": playing,
        "title": title,
        "left": left,
        "sleep": power.minutes_left(),
    }
