import os
import re
import shlex
import subprocess
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from ipaddress import ip_address
from pathlib import Path
from tempfile import TemporaryDirectory


CAMERA = "com.sec.android.app.camera"
CAMERA_DIR = "/sdcard/DCIM/Camera"
VIDEOS = "content://media/external_primary/video/media"
FINISHED = "relative_path='DCIM/Camera/' AND is_pending=0 AND is_trashed=0"
ENDPOINT = re.compile(r"(?:[a-zA-Z0-9][a-zA-Z0-9.-]*|\[[0-9a-fA-F:]+\]):[0-9]{1,5}")
CONNECT_SERVICE = "_adb-tls-connect._tcp"
SERVICE_SUFFIX = "." + CONNECT_SERVICE
ROW = re.compile(r"Row: \d+ _id=(\d+), _display_name=(.+), _size=(\d+), date_modified=(\d+)")
RECORD_SENT = "Start/Stop key sent. Check the timer in the mirror."


class PhoneError(Exception):
    pass


@dataclass(frozen=True)
class Device:
    serial: str
    state: str
    model: str
    endpoint: str | None = None
    hint: str = ""


@dataclass(frozen=True)
class Clip:
    id: int
    name: str
    size: int
    modified: int

    @property
    def date(self):
        return datetime.fromtimestamp(self.modified).strftime("%Y-%m-%d %H:%M")

    @property
    def mib(self):
        return f"{self.size / (1024 ** 2):.1f} MiB"


def run_adb(*args, timeout=8):
    try:
        result = subprocess.run(
            ["adb", *args], stdin=subprocess.DEVNULL, capture_output=True,
            text=True, errors="replace", timeout=timeout,
        )
    except FileNotFoundError as e:
        raise PhoneError("adb not found (on Arch: android-tools).") from e
    except subprocess.TimeoutExpired as e:
        raise PhoneError("ADB did not answer in time. Check the connection and the command result.") from e
    if result.returncode:
        raise PhoneError(result.stderr.strip() or result.stdout.strip() or "ADB error.")
    return result


def parse_devices(text):
    devices = []
    for line in text.splitlines():
        fields = line.split()
        if len(fields) < 2:
            continue
        serial, state, *info = fields
        if ENDPOINT.fullmatch(serial) or serial.endswith(SERVICE_SUFFIX):
            model = next((v[6:] for v in info if v.startswith("model:")), "")
            devices.append(Device(serial, state, model))
    return devices


def parse_services(text):
    services = {}
    for line in text.splitlines():
        fields = line.split()
        if len(fields) != 3:
            continue
        name, kind, endpoint = fields
        if kind.rstrip(".") != CONNECT_SERVICE or not ENDPOINT.fullmatch(endpoint):
            continue
        host, port = endpoint.rsplit(":", 1)
        try:
            ip_address(host.strip("[]"))
        except ValueError:
            continue
        if not 0 < int(port) <= 65535:
            continue
        name = name.rstrip(".")
        serial = name if name.endswith(SERVICE_SUFFIX) else name + SERVICE_SUFFIX
        services[serial] = endpoint
    return services


def parse_clips(text):
    if text.strip() in ("", "No result found."):
        return []
    clips = []
    for line in text.splitlines():
        match = ROW.fullmatch(line)
        if not match:
            raise PhoneError("Could not read the video list from Android MediaStore.")
        id_, name, size, modified = match.groups()
        if name in {".", ".."} or "/" in name or not name.isprintable():
            continue
        clips.append(Clip(int(id_), name, int(size), int(modified)))
    return sorted(clips, key=lambda clip: (clip.modified, clip.id), reverse=True)


class Phone:
    def __init__(self, serial=None):
        self.serial = serial or None
        self.fixed_endpoint = bool(self.serial and ENDPOINT.fullmatch(self.serial))
        self.mirror_process = None

    @staticmethod
    def devices():
        return {device.serial: device for device in parse_devices(run_adb("devices", "-l").stdout)}

    def status(self, *, reconnect=False):
        devices = self.devices()
        services = {}
        discovery_error = None
        if not self.fixed_endpoint:
            try:
                services = parse_services(run_adb("mdns", "services", timeout=3).stdout)
            except PhoneError as exc:
                discovery_error = exc

        # Collapse an address alias only when mDNS announces that exact endpoint.
        counts = Counter(services.values())
        aliases = {endpoint: name for name, endpoint in services.items() if counts[endpoint] == 1}
        target = aliases.get(self.serial, self.serial)
        if target is None:
            candidates = {aliases.get(serial, serial) for serial, device in devices.items()
                          if device.state == "device"}
            if not candidates:
                candidates = set(services) | {serial for serial in devices if serial.endswith(SERVICE_SUFFIX)}
            if len(candidates) > 1:
                raise PhoneError("Several phones over Wi-Fi. Choose --serial: " + ", ".join(sorted(candidates)))
            if not candidates:
                if discovery_error:
                    raise PhoneError(f"Could not check mDNS: {discovery_error}") from discovery_error
                raise PhoneError("Phone is not visible over mDNS. Check Wi-Fi and Wireless debugging.")
            target = candidates.pop()

        endpoint = services.get(target, target if self.fixed_endpoint else None)

        def transports():
            keys = (target, endpoint) if endpoint and endpoint != target else (target,)
            return [devices[key] for key in keys if key in devices]

        available = transports()
        online = next((device for device in available if device.state == "device"), None)
        rejected = False
        if not online and reconnect and endpoint:
            try:
                response = run_adb("connect", endpoint, timeout=3).stdout
            except PhoneError as exc:
                response = str(exc)
            rejected = "failed to authenticate" in response.lower()
            # Use transport state, not the command's exit code, to establish success.
            devices = self.devices()
            available = transports()
            online = next((device for device in available if device.state == "device"), None)
        if online:
            self.serial = target  # Never silently switch phones after an established connection.
            return Device(online.serial, online.state, online.model, endpoint)

        state = available[0].state if available else "disconnected"
        model = available[0].model if available else ""
        if state == "unauthorized" or rejected:
            hint = "ADB is not authorized. Check Paired devices on the phone."
        elif self.fixed_endpoint:
            hint = f"No connection to {target}. Check the connect address and Wireless debugging."
        elif endpoint:
            hint = "Phone is visible over mDNS, but ADB is not connected. Check pairing."
        elif discovery_error:
            hint = f"Could not check mDNS: {discovery_error}"
        else:
            hint = "Phone is not visible over mDNS. Check Wi-Fi and Wireless debugging."
        return Device(target, state, model, endpoint, hint)

    def connected(self, *, reconnect=False):
        device = self.status(reconnect=reconnect)
        if device.state != "device":
            raise PhoneError(device.hint)
        return device.serial

    def open_mirror(self):
        if self.mirror_process is not None and self.mirror_process.poll() is None:
            return "Mirror is already open."
        serial = self.connected(reconnect=True)
        try:
            self.mirror_process = subprocess.Popen(
                ["scrcpy", "--serial", serial, "--no-audio", "--max-size=1280",
                 "--max-fps=30", "--no-clipboard-autosync", "--window-title=S21+ camera preview"],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            try:
                self.mirror_process.wait(timeout=0.4)
            except subprocess.TimeoutExpired:
                return "scrcpy mirror started."
            raise PhoneError("scrcpy did not open. Check the Arch VM display session.")
        except FileNotFoundError as e:
            raise PhoneError("scrcpy not found.") from e

    @staticmethod
    def shell(serial, *args):
        return run_adb("-s", serial, "shell", shlex.join(args)).stdout

    def record(self):
        serial = self.connected()
        windows = self.shell(serial, "dumpsys", "window", "displays")
        focused = re.findall(r"mCurrentFocus=Window\{[^\n}]+? ([\w.]+)/", windows)
        if focused != [CAMERA]:
            raise PhoneError("Key not sent: open Samsung Camera in video mode.")
        self.shell(serial, "input", "keyevent", "KEYCODE_VOLUME_UP")
        return RECORD_SENT

    def media(self, serial, action, *options):
        result = run_adb("-s", serial, "shell", shlex.join(["content", action, *options]))
        # Android's `content` can print a provider failure and still exit 0.
        if result.stderr.strip() or result.stdout.startswith(("usage:", "[ERROR]")):
            raise PhoneError("Android MediaStore: " + (result.stderr or result.stdout).strip().splitlines()[0])
        return result.stdout

    def query(self, serial, extra=None):
        where = FINISHED if extra is None else f"{FINISHED} AND {extra}"
        return parse_clips(self.media(
            serial, "query", "--uri", VIDEOS, "--projection", "_id:_display_name:_size:date_modified",
            "--where", where, "--sort", "date_modified DESC, _id DESC",
        ))

    def clips(self):
        return self.query(self.connected())

    def find(self, name):
        matches = [clip for clip in self.clips() if clip.name == name]
        if len(matches) != 1:
            raise PhoneError("Need an exact, unique file name from files list.")
        return matches[0]

    def check_clip(self, serial, clip):
        if self.query(serial, f"_id={clip.id}") != [clip]:
            raise PhoneError("Video changed or is no longer available. Refresh the list.")

    def download(self, clip, directory):
        serial = self.connected()
        self.check_clip(serial, clip)
        directory = Path(directory).expanduser().absolute()
        directory.mkdir(parents=True, exist_ok=True)
        final = directory / clip.name
        if os.path.lexists(final):
            raise PhoneError(f"File already exists: {final}")
        with TemporaryDirectory(prefix=".stream-mobile-", dir=directory) as work:
            temp = Path(work) / "video.part"
            run_adb("-s", serial, "pull", f"{CAMERA_DIR}/{clip.name}", str(temp), timeout=3600)
            if not temp.is_file() or temp.stat().st_size != clip.size:
                raise PhoneError("Could not download the whole video.")
            self.check_clip(serial, clip)
            # Atomic publication on the same filesystem, without replacing an existing file.
            try:
                os.link(temp, final)
            except FileExistsError as e:
                raise PhoneError(f"File already exists: {final}") from e
        return final

    def delete(self, clip):
        serial = self.connected()
        self.check_clip(serial, clip)
        escaped = clip.name.replace("'", "''")
        self.media(
            serial, "delete", "--uri", f"{VIDEOS}/{clip.id}", "--where",
            f"{FINISHED} AND _display_name='{escaped}' AND _size={clip.size} AND date_modified={clip.modified}",
        )
        if self.query(serial, f"_id={clip.id}"):
            raise PhoneError("Android did not delete the video.")
        try:
            self.shell(serial, "test", "!", "-e", f"{CAMERA_DIR}/{clip.name}")
        except PhoneError as exc:
            raise PhoneError("Could not confirm the file was deleted from the phone.") from exc
