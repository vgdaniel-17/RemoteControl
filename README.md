<div align="center">

<img src="docs/images/icon.png" width="88" alt="">

# Remote

**Your phone is now your laptop's touchpad, keyboard and remote.**

Nothing to install on the phone: open a page, type a PIN, done.

[Get started](#get-started) · [What it does](#what-it-does) · [Gestures](#gestures) · [Security](#security)

<br>

<img src="docs/images/demo.gif" width="100%" alt="A finger on the phone moves the cursor, drags a window, changes the workspace and turns up the volume on the laptop">

</div>

## What it does

<table>
  <tr>
    <td width="33%" align="center"><img src="docs/images/touchpad.png" width="230" alt="Main screen with the touchpad, volume, mouse buttons and media buttons"></td>
    <td width="33%" align="center"><img src="docs/images/slides.png" width="230" alt="Slides screen with a stopwatch and a large next button"></td>
    <td width="33%" align="center"><img src="docs/images/bed.png" width="230" alt="In bed screen with a play button, volume and a sleep timer"></td>
  </tr>
  <tr>
    <td valign="top"><b>Touchpad and keyboard</b><br>Move, click, scroll and drag windows. Letters appear on the laptop as you type them.</td>
    <td valign="top"><b>Slides</b><br>A big next button, a stopwatch, and a pointer when you hold.</td>
    <td valign="top"><b>In bed</b><br>Pause the film, turn it down, and let the laptop go to sleep after 15, 30 or 60 minutes.</td>
  </tr>
  <tr>
    <td align="center"><img src="docs/images/windows.png" width="230" alt="List of open windows"></td>
    <td align="center"><img src="docs/images/gestures.png" width="230" alt="Screen that shows all the gestures"></td>
    <td align="center"><img src="docs/images/login.png" width="230" alt="Login screen with a number keypad"></td>
  </tr>
  <tr>
    <td valign="top"><b>Windows</b><br>See what is open and switch to it with a tap.</td>
    <td valign="top"><b>Gestures</b><br>One, two or three fingers, like on a real touchpad.</td>
    <td valign="top"><b>Private</b><br>A 6-digit PIN, only on your own network, with optional https.</td>
  </tr>
</table>

## Get started

You need Python 3.10 or newer on the laptop, and both devices on the same wifi. On Linux, [install a few tools](docs/install.md) first.

```
git clone https://github.com/vgdaniel-17/RemoteControl.git
cd RemoteControl
python3 server.py
```

Choose a PIN, then open **http://remote.local:1234** on the phone. If the name does not work on your network, use the laptop's address instead: `http://LAPTOP_IP:1234`.

The [install guide](docs/install.md) also covers starting it with the desktop, turning on https and adding it to the Home Screen.

### Works on

| System | State |
| --- | --- |
| Linux with Hyprland | Developed and used here, on Arch Linux |
| Linux with GNOME, KDE and others | Not tested yet, no window list |
| Windows 10 and 11 | Experimental: tested only in Wine, no song title |
| macOS 13 or newer | Experimental: never run on a real Mac |

If you try it on one of the untested systems, please open an issue and say how it went.

## Gestures

| On the touchpad | On the laptop |
| --- | --- |
| Move one finger | Move the cursor |
| Tap | Click |
| Tap with two fingers | Right click |
| Tap with three fingers | Middle click |
| Two fingers up or down | Scroll |
| Two fingers left or right | Browser back or forward |
| Three fingers left or right | Change workspace on the current monitor, with a new one at the end |
| Hold, then drag | Move the window under the cursor |

## Security

- Every command needs a login. After 5 wrong PINs, a device waits 5 minutes.
- Only devices on your local network can connect.
- The laptop shows a notification for each new login.
- `python3 server.py https` creates a certificate, so everything between the phone and the laptop is encrypted.

Without https, someone listening on the same wifi can read what you type. Never open the port to the internet. The [full list of limits](docs/how-it-works.md#limitations) is worth a read.

## Under the hood

The server uses only Python's standard library, starting from a plain socket. The page is plain HTML, CSS and JavaScript, with no framework and no build step. See [how it works](docs/how-it-works.md).

## License

[MIT](LICENSE)
