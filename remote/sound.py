import re

from remote.tools import output, run

SPEAKER = "@DEFAULT_AUDIO_SINK@"
DAY = 86400


def get_volume():
    # wpctl prints "Volume: 0.10 [MUTED]"
    out = output("wpctl", "get-volume", SPEAKER)
    number = re.search(r"\d+\.\d+", out)
    volume = round(float(number[0]) * 100) if number else 0
    return volume, "[MUTED]" in out


def unmute():
    run("wpctl", "set-mute", SPEAKER, "0")


def toggle_mute():
    volume, muted = get_volume()
    if muted or volume == 0:
        unmute()
        if volume == 0:
            run("wpctl", "set-volume", SPEAKER, "20%")
    else:
        run("wpctl", "set-mute", SPEAKER, "1")


def louder():
    unmute()
    run("wpctl", "set-volume", "-l", "1.0", SPEAKER, "5%+")


def quieter():
    run("wpctl", "set-volume", "-l", "1.0", SPEAKER, "5%-")


def set_volume(query):
    if re.fullmatch("[0-9]{1,3}", query) and int(query) <= 100:
        unmute()
        run("wpctl", "set-volume", SPEAKER, f"{int(query)}%")


def player(action):
    run("playerctl", action)


def time_left(position, length):
    # playerctl gives the time in microseconds
    if not position.isdecimal() or not length.isdecimal() or int(length) == 0:
        return None
    left = max(0, int(length) - int(position)) // 1000000
    # live streams have a huge length
    return left if left <= DAY else None


def get_song():
    text = "{{status}}\n{{position}}\n{{mpris:length}}\n{{title}}"
    info = output("playerctl", "metadata", "--format", text).split("\n", 3)
    if len(info) != 4:
        return False, "", None
    status, position, length, title = info
    return status == "Playing", title.strip(), time_left(position, length)
