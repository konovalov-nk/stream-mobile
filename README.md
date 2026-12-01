# stream-mobile

Terminal video browser for a Samsung Galaxy S21+ controlled from an Arch VM. Set up the camera through scrcpy; the phone keeps writing the original to its own storage. The TUI does not detect the recording state and does not record video itself.

## Install

Requirements: Python 3.10+, `adb` (`android-tools` on Arch), and `scrcpy` for the graphical mirror. Pair the phone once through **Developer options → Wireless debugging** (`adb pair IP:port`), then check `adb devices -l`. For the connect step use the address from the main Wireless debugging screen, not the pairing dialog port.

To install the command into `~/.local/bin` without `sudo`, run this from the repository root:

```bash
uv tool install .
stream-mobile
```

If `~/.local/bin` is not on `PATH`, run `~/.local/bin/stream-mobile` directly or run `uv tool update-shell`. Update with `uv tool install --reinstall .`; remove with `uv tool uninstall stream-mobile`. Without installing, `python -m stream_mobile` works from the repository root.

With a single phone, the TUI finds it through ADB/mDNS, collapses the address and mDNS-name records, and reconnects when the port changes. It does not enable Wireless debugging and does not run `adb pair`. If the service is not visible (`adb mdns services`), check Wi-Fi and turn Wireless debugging back on. As long as the computer stays in **Paired devices**, you do not need to pair again.

With several phones, pass `--serial adb-…._adb-tls-connect._tcp` from `adb devices -l`, or set `STREAM_MOBILE_SERIAL`. `--serial IP:port` pins the address manually (useful when mDNS is unavailable, but you must update the port yourself). `phone status` reports state without forcing a reconnect; `phone connect` and the TUI may establish the connection.

## Keys

| Key | Action |
|---|---|
| `M` | Connect the phone if needed and open scrcpy. If the mirror is already open outside the TUI, use that window. |
| `R` | Tap Start/Stop once. Works in any orientation; check the timer in the mirror. |
| `F` | Refresh the list of finished videos in `DCIM/Camera`, for example after stopping a recording. |
| `↑` / `↓` | Select a video. |
| `D` | Download the original to `~/Downloads` without overwriting. Another folder: `--downloads` or `STREAM_MOBILE_DOWNLOADS`. |
| `X` | Delete the selected file from the phone after confirmation. |
| `Q` | Quit. |

Rows and buttons accept mouse clicks when the terminal supports them. For `R`, open the stock Samsung Camera in **Pro Video / Video** and enable **"Volume keys → Take pictures or record video"**. The command does not check the camera mode and does not claim that recording started or stopped.

## CLI without the TUI

```bash
stream-mobile phone connect IP:port
stream-mobile phone status
stream-mobile record
stream-mobile files list
stream-mobile files download NAME.mp4 [DIRECTORY]
stream-mobile files delete NAME.mp4
```

The commands use the same `--serial` or `STREAM_MOBILE_SERIAL` as the TUI. Offline tests: `python -m unittest discover -s tests`.

## Product spec

A snapshot of `SPEC-CLI` and its acceptance criteria lives in the [Coherence export](.coherence/exports/stream-mobile-specs.jsonl). For a fresh local catalog with Dolt running:

```bash
coherence-bootstrap project init --slug stream-mobile
coherence-bootstrap migrate
coherence-bootstrap db import-jsonl --env dev --in .coherence/exports/stream-mobile-specs.jsonl --confirm
```
