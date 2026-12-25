import re

from remote.systems import system

DAY = 86400


def toggle_mute():
    volume, muted = system.get_volume()
    if muted or volume == 0:
        system.set_muted(False)
        if volume == 0:
            system.set_volume(20)
    else:
        system.set_muted(True)


def change_volume(step):
    volume, _ = system.get_volume()
    system.set_muted(False)
    system.set_volume(max(0, min(100, volume + step)))


def set_volume(query):
    if re.fullmatch("[0-9]{1,3}", query) and int(query) <= 100:
        system.set_muted(False)
        system.set_volume(int(query))


def get_song():
    playing, title, left = system.get_song()
    if left is not None:
        # live streams have a huge length
        left = max(0, left) if left <= DAY else None
    return playing, title, left
