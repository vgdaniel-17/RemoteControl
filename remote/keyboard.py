from remote.tools import run

# key codes for ydotool
BACKSPACE = 14
ENTER = 28
LEFT = 105
RIGHT = 106


def press(key):
    run("ydotool", "key", f"{key}:1", f"{key}:0")


def type_text(text):
    if text.isascii():
        run("ydotool", "type", "-d", "10", "-H", "10", "-e", "0", "--", text)
    else:
        # ydotool cannot type accents; the pause lets the app notice the wtype keyboard
        run("wtype", "-s", "100", "-d", "10", "--", text)


def backspace(query):
    if query.isdecimal():
        times = min(int(query), 200)
        run("ydotool", "key", "-d", "10", *[f"{BACKSPACE}:1", f"{BACKSPACE}:0"] * times)
