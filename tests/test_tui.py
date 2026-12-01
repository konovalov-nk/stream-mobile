import curses
import unittest
from unittest.mock import Mock, patch

from stream_mobile.phone import Clip
from stream_mobile.tui import Browser


class BrowserTests(unittest.TestCase):
    def setUp(self):
        self.phone = Mock()
        self.browser = Browser(Mock(), self.phone, "/tmp", Mock())
        self.browser.clips = [Clip(1, "A.mp4", 12, 1700000000), Clip(2, "B.mp4", 110, 1699999999)]

    def test_select_download_with_mouse(self):
        self.browser.screen.getmaxyx.return_value = (20, 90)
        self.browser.buttons = [(5, 1, 13, "d")]
        with patch("stream_mobile.tui.curses.getmouse", side_effect=[
            (0, 30, 9, 0, curses.BUTTON1_CLICKED), (0, 2, 5, 0, curses.BUTTON1_CLICKED),
        ]):
            self.browser.handle(curses.KEY_MOUSE)
            self.browser.handle(curses.KEY_MOUSE)
        callback, = self.browser.worker.submit.call_args.args
        callback()
        self.phone.download.assert_called_once_with(self.browser.clips[1], self.browser.directory)

    def test_delete_requires_confirmation_and_preserves_selection(self):
        self.browser.handle("x")
        self.browser.tick()  # No status request while a delete dialog is open.
        self.browser.worker.submit.assert_not_called()
        self.browser.handle("\x1b")
        self.browser.handle("y")
        self.browser.worker.submit.assert_not_called()
        self.browser.handle(curses.KEY_DOWN)
        self.browser.handle("x")
        self.browser.handle(curses.KEY_UP)
        self.browser.handle("y")
        callback, = self.browser.worker.submit.call_args.args
        callback()
        self.phone.delete.assert_called_once_with(self.browser.clips[1])

    def test_record_ignores_keyboard_repeat(self):
        with patch("stream_mobile.tui.time.monotonic", side_effect=[1.0, 1.4, 1.8, 2.5]):
            self.browser.handle("r")
            self.browser.task = None  # The first command already completed.
            self.browser.handle("r")
            self.browser.handle("r")
            self.browser.worker.submit.assert_called_once_with(self.phone.record)
            self.browser.handle("r")
            self.assertEqual(self.browser.worker.submit.call_count, 2)
