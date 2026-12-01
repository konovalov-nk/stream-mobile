import curses
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .phone import PhoneError


class Browser:
    def __init__(self, screen, phone, directory, worker):
        self.screen = screen
        self.phone = phone
        self.directory = Path(directory).expanduser().absolute()
        self.worker = worker
        self.task = None
        self.next_status = 0
        self.last_record_key = float("-inf")
        self.status = "Checking connection…"
        self.online = False
        self.message = "Open the camera in video mode before pressing Record."
        self.clips = []
        self.index = self.offset = 0
        self.confirm = None
        self.buttons = []

    @property
    def selected(self):
        return self.clips[self.index] if self.clips else None

    def start(self, action, callback, label=""):
        self.task = self.worker.submit(callback), action, label

    def tick(self):
        if self.task:
            future, action, _ = self.task
            if not future.done():
                return
            self.task = None
            try:
                value = future.result()
            except (PhoneError, OSError) as exc:
                if action == "status":
                    self.status = str(exc)
                    self.online = False
                else:
                    self.message = str(exc)
            else:
                if action == "status":
                    was_online = self.online
                    self.online = value.state == "device"
                    address = value.endpoint or value.serial
                    self.status = (f"Online · {value.model or 'Android'} · {address}"
                                   if self.online else value.hint)
                    if self.online and not was_online:
                        self.refresh()
                elif action == "refresh":
                    previous = self.selected
                    self.clips = value
                    index = min(self.index, max(len(value) - 1, 0))
                    self.index = next((i for i, clip in enumerate(value) if clip == previous), index)
                    self.message = f"Ready videos: {len(value)}"
                elif action == "delete":
                    self.message = f"Deleted: {value.name}"
                    self.clips = [clip for clip in self.clips if clip != value]
                    self.index = min(self.index, max(len(self.clips) - 1, 0))
                elif action == "download":
                    self.message = f"Downloaded: {value}"
                else:
                    self.message = value
            if action == "status":
                self.next_status = time.monotonic() + 3
        if not self.task and not self.confirm and time.monotonic() >= self.next_status:
            self.start("status", lambda: self.phone.status(reconnect=True))

    def refresh(self):
        self.start("refresh", self.phone.clips, "Reading list…")

    def delete(self, clip):
        self.phone.delete(clip)
        return clip

    def select(self, index):
        self.index = max(0, min(index, len(self.clips) - 1))

    def draw(self):
        screen = self.screen
        h, w = screen.getmaxyx()
        self.buttons = []
        screen.erase()

        def line(y, text, attrs=0, x=1):
            if 0 <= y < h and x < w - 1:
                try:
                    screen.addnstr(y, x, text.replace("\n", " "), w - x - 1, attrs)
                except curses.error:
                    pass

        def buttons(y, items):
            x = 1
            for key, label in items:
                if x + len(label) >= w:
                    break
                line(y, label, curses.A_REVERSE, x)
                self.buttons.append((y, x, x + len(label), key))
                x += len(label) + 2

        line(0, "stream-mobile · S21+", curses.A_BOLD)
        if h < 12 or w < 46:
            line(2, "Resize the window to at least 46×12. Q to quit.")
        else:
            line(1, self.status)
            line(2, f"Downloading → {self.directory}")
            buttons(4, [("m", "[M] Mirror"), ("r", "[R] Record"), ("f", "[F] Refresh"), ("q", "[Q] Quit")])
            buttons(5, [("d", "[D] Download"), ("x", "[X] Delete")])
            line(7, f"{'Date':16} {'Size':>10}   Video", curses.A_BOLD)
            rows = h - 10
            self.offset = min(self.offset, self.index, max(len(self.clips) - rows, 0))
            self.offset = max(self.offset, self.index - rows + 1)
            for row, clip in enumerate(self.clips[self.offset:self.offset + rows], 8):
                selected = self.offset + row - 8 == self.index
                line(row, f"{clip.date:16} {clip.mib:>10}   {clip.name}", curses.A_REVERSE if selected else 0)
            if not self.clips:
                line(8, "No list loaded yet. Press F.")
            if self.confirm:
                self.buttons = []
                line(h - 2, f"Delete {self.confirm.name} ({self.confirm.mib}) from the phone?", curses.A_BOLD)
                buttons(h - 1, [("y", "[Y] Delete"), ("n", "[Esc] Cancel")])
            else:
                line(h - 2, self.task[2] if self.task and self.task[2] else self.message)
                line(h - 1, f"↑↓ / mouse — select  ·  {self.index + 1 if self.clips else 0}/{len(self.clips)}")
        screen.refresh()

    def mouse(self):
        try:
            _, x, y, _, event = curses.getmouse()
        except curses.error:
            return None
        if event & curses.BUTTON1_CLICKED:
            for row, left, right, key in self.buttons:
                if row == y and left <= x < right:
                    return key
            if not self.confirm and 8 <= y < self.screen.getmaxyx()[0] - 2:
                self.select(self.offset + y - 8)
        elif not self.confirm:
            if event & getattr(curses, "BUTTON4_PRESSED", 0):
                self.select(self.index - 3)
            if event & getattr(curses, "BUTTON5_PRESSED", 0):
                self.select(self.index + 3)
        return None

    def handle(self, key):
        if key == curses.KEY_MOUSE:
            key = self.mouse()
        key = key.lower() if isinstance(key, str) else key
        if self.confirm:
            if key == "y" and not self.task:
                clip, self.confirm = self.confirm, None
                self.start("delete", lambda: self.delete(clip), "Deleting…")
            elif key in ("n", "\x1b", "q"):
                self.confirm = None
                self.message = "Deletion cancelled."
            return True
        if key == "q":
            if not self.task or self.task[0].done() or self.task[1] == "status":
                return False
            self.message = "Wait for the current action to finish."
        if key == "r":
            now = time.monotonic()
            repeated = now - self.last_record_key < 0.6
            self.last_record_key = now
            if not self.task and not repeated:
                self.start("record", self.phone.record, "Sending Start/Stop…")
            return True
        if key == curses.KEY_UP:
            self.select(self.index - 1)
        elif key == curses.KEY_DOWN:
            self.select(self.index + 1)
        elif key == curses.KEY_PPAGE:
            self.select(self.index - max(1, self.screen.getmaxyx()[0] - 10))
        elif key == curses.KEY_NPAGE:
            self.select(self.index + max(1, self.screen.getmaxyx()[0] - 10))
        elif not self.task:
            if key == "m":
                self.start("mirror", self.phone.open_mirror, "Opening mirror…")
            elif key == "f":
                self.refresh()
            elif self.selected:
                if key == "d":
                    clip = self.selected
                    self.start("download", lambda: self.phone.download(clip, self.directory), f"Downloading {clip.name}…")
                elif key == "x":
                    self.confirm = self.selected
        return True

    def loop(self):
        self.screen.timeout(150)
        curses.mousemask(curses.ALL_MOUSE_EVENTS)
        try:
            curses.curs_set(0)
        except curses.error:
            pass
        while True:
            self.tick()
            self.draw()
            try:
                key = self.screen.get_wch()
            except curses.error:
                continue
            if not self.handle(key):
                return


def run(phone, directory):
    with ThreadPoolExecutor(max_workers=1) as worker:
        try:
            curses.set_escdelay(150)
            curses.wrapper(lambda screen: Browser(screen, phone, directory, worker).loop())
        except curses.error as exc:
            raise PhoneError(f"Could not open the TUI: {exc}") from exc
