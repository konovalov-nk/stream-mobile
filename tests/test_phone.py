import shlex
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from stream_mobile.phone import CAMERA, SERVICE_SUFFIX, Clip, Phone, PhoneError, parse_clips, parse_devices, parse_services


SERIAL = "192.0.2.1:12345"
DEVICES = f"List of devices attached\n{SERIAL} device model:SM_G9960\n"
NAME = "adb-phone" + SERVICE_SUFFIX
MDNS = f"List of discovered mdns services\nadb-phone\t_adb-tls-connect._tcp\t{SERIAL}\n"
NAMED = f"{NAME} device model:SM_G9960\n"
CLIP = Clip(42, "Take O'Neil.mp4", 5, 1700000000)
ROW = f"Row: 0 _id={CLIP.id}, _display_name={CLIP.name}, _size={CLIP.size}, date_modified={CLIP.modified}"


def result(stdout="", stderr=""):
    return subprocess.CompletedProcess([], 0, stdout, stderr)


class PhoneTests(unittest.TestCase):
    def test_selects_only_wifi_and_pins_target(self):
        self.assertEqual(len(parse_devices(DEVICES + "other device usb:1\n")), 1)
        phone = Phone()
        with patch("stream_mobile.phone.run_adb", side_effect=[
            result(DEVICES), result(), result(DEVICES.replace(SERIAL, "192.0.2.2:12345")), result(),
        ]):
            self.assertEqual(phone.status().serial, SERIAL)
            self.assertEqual(phone.status().state, "disconnected")

    def test_ambiguous_wifi_does_not_pick_device(self):
        with patch("stream_mobile.phone.run_adb", side_effect=[result(DEVICES + NAMED), result()]):
            with self.assertRaisesRegex(PhoneError, "--serial"):
                Phone().status()

    def test_mdns_parser_ignores_pairing_legacy_and_invalid_addresses(self):
        self.assertEqual(parse_services(MDNS + "\n".join([
            "adb-phone _adb-tls-pairing._tcp 192.0.2.1:12346",
            "adb-phone _adb._tcp 192.0.2.1:5555",
            "adb-fake _adb-tls-connect._tcp example.test:12345",
            "adb-fake _adb-tls-connect._tcp 192.0.2.1:99999",
        ])), {NAME: SERIAL})

    def test_deduplicates_wifi_transports_and_prefers_mdns_serial(self):
        with patch("stream_mobile.phone.run_adb", side_effect=[result(DEVICES + NAMED), result(MDNS)]):
            phone = Phone()
            device = phone.status(reconnect=True)
            self.assertEqual((device.serial, device.endpoint, phone.serial), (NAME, SERIAL, NAME))

    def test_tui_reconnects_pinned_phone_on_new_port_not_other_phone(self):
        phone = Phone()
        new = "192.0.2.1:23456"
        other = "adb-other" + SERVICE_SUFFIX + " device model:Other\n"
        with patch("stream_mobile.phone.run_adb", side_effect=[
            result(DEVICES), result(MDNS),
            result(other), result(),
            result(other), result(MDNS.replace(SERIAL, new)), result("connected"),
            result(other + DEVICES.replace(SERIAL, new)),
        ]) as adb:
            self.assertEqual(phone.status(reconnect=True).serial, SERIAL)
            self.assertEqual(phone.serial, NAME)
            disconnected = phone.status(reconnect=True)
            self.assertEqual((disconnected.state, disconnected.serial), ("disconnected", NAME))
            self.assertIn("not visible over mDNS", disconnected.hint)
            recovered = phone.status(reconnect=True)
            self.assertEqual((recovered.serial, recovered.state), (new, "device"))
            connects = [call.args for call in adb.call_args_list if call.args[0] == "connect"]
            self.assertEqual(connects, [("connect", new)])

    def test_only_announced_device_status_is_read_only_until_reconnect_requested(self):
        phone = Phone()
        with patch("stream_mobile.phone.run_adb", side_effect=[
            result(), result(MDNS), result(), result(MDNS), result("failed to authenticate"), result(),
        ]) as adb:
            self.assertIn("visible over mDNS, but ADB is not connected", phone.status().hint)
            self.assertEqual(adb.call_count, 2)
            self.assertIn("not authorized", phone.status(reconnect=True).hint)
            self.assertIsNone(phone.serial)

    def test_does_not_auto_connect_if_several_advertised_phones(self):
        with patch("stream_mobile.phone.run_adb", side_effect=[
            result(), result(MDNS + "adb-other _adb-tls-connect._tcp 192.0.2.2:12345\n"),
        ]) as adb:
            with self.assertRaisesRegex(PhoneError, "--serial"):
                Phone().status(reconnect=True)
            self.assertEqual(adb.call_count, 2)

    def test_explicit_endpoint_keeps_manual_connection_without_mdns(self):
        with patch("stream_mobile.phone.run_adb", side_effect=[result(), result("connected"), result(DEVICES)]) as adb:
            self.assertEqual(Phone(SERIAL).connected(reconnect=True), SERIAL)
            self.assertEqual([call.args for call in adb.call_args_list], [
                ("devices", "-l"), ("connect", SERIAL), ("devices", "-l"),
            ])

    def test_clips_sorted_and_invalid_names_skipped(self):
        older = "Row: 1 _id=9, _display_name=older.mp4, _size=9, date_modified=1000000000"
        invalid = "Row: 2 _id=8, _display_name=../older.mp4, _size=9, date_modified=1000000001"
        self.assertEqual([clip.id for clip in parse_clips(f"{older}\n{ROW}\n{invalid}")], [42, 9])
        self.assertEqual(parse_clips("No result found.\n"), [])
        with self.assertRaises(PhoneError):
            parse_clips("unexpected provider output")

    def test_record_sends_one_key_only_when_camera_is_focused(self):
        phone = Phone(SERIAL)
        for package in ("com.android.settings", CAMERA):
            with patch("stream_mobile.phone.run_adb", side_effect=[
                result(DEVICES), result(f"  mCurrentFocus=null\n  mCurrentFocus=Window{{1 u0 {package}/.Activity}}\n"), result(),
            ]) as adb:
                if package == CAMERA:
                    phone.record()
                    self.assertEqual(adb.call_count, 3)
                    self.assertEqual(adb.call_args.args, ("-s", SERIAL, "shell", "input keyevent KEYCODE_VOLUME_UP"))
                else:
                    with self.assertRaises(PhoneError):
                        phone.record()
                    self.assertEqual(adb.call_count, 2)

    def test_download_publishes_only_complete_copy_and_never_overwrites(self):
        phone = Phone(SERIAL)
        for payload in (b"ab", b"abcde"):
            with tempfile.TemporaryDirectory() as directory:
                dest = Path(directory) / CLIP.name

                def adb(*args, **kwargs):
                    if args[0] == "devices":
                        return result(DEVICES)
                    if args[2] == "pull":
                        self.assertFalse(dest.exists())
                        Path(args[-1]).write_bytes(payload)
                        return result()
                    self.assertIn("is_pending=0 AND is_trashed=0", args[-1])
                    return result(ROW)

                with patch("stream_mobile.phone.run_adb", side_effect=adb):
                    if len(payload) != CLIP.size:
                        with self.assertRaises(PhoneError):
                            phone.download(CLIP, directory)
                        self.assertEqual(list(Path(directory).iterdir()), [])
                    else:
                        self.assertEqual(phone.download(CLIP, directory), dest)
                        with self.assertRaisesRegex(PhoneError, "already exists"):
                            phone.download(CLIP, directory)
                        self.assertEqual(dest.read_bytes(), payload)

    def test_interrupted_download_cleans_temporary_files(self):
        def interrupted(*args, **kwargs):
            Path(args[-1]).write_bytes(b"abc")
            raise PhoneError("disconnect")

        with tempfile.TemporaryDirectory() as directory:
            def failing_adb(*args, **kwargs):
                if args[:1] == ("devices",):
                    return result(DEVICES)
                if args[2] == "shell":
                    return result(ROW)
                return interrupted(*args, **kwargs)
            with patch("stream_mobile.phone.run_adb", side_effect=failing_adb):
                with self.assertRaisesRegex(PhoneError, "disconnect"):
                    Phone(SERIAL).download(CLIP, directory)
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_delete_uses_exact_media_id_and_escapes_name(self):
        with patch("stream_mobile.phone.run_adb", side_effect=[
            result(DEVICES), result(ROW), result(), result("No result found."), result(),
        ]) as adb:
            Phone(SERIAL).delete(CLIP)
        command = shlex.split(adb.call_args_list[2].args[-1])
        self.assertEqual(command[:4], ["content", "delete", "--uri", "content://media/external_primary/video/media/42"])
        self.assertIn("_display_name='Take O''Neil.mp4'", command[-1])
        self.assertIn("is_pending=0 AND is_trashed=0", command[-1])

    def test_stale_selection_never_deletes(self):
        with patch("stream_mobile.phone.run_adb", side_effect=[result(DEVICES), result("No result found.")]) as adb:
            with self.assertRaisesRegex(PhoneError, "changed"):
                Phone(SERIAL).delete(CLIP)
            self.assertEqual(adb.call_count, 2)

    def test_provider_error_not_silently_reported_as_empty_list(self):
        with patch("stream_mobile.phone.run_adb", side_effect=[result(DEVICES), result(stderr="provider error")]):
            with self.assertRaisesRegex(PhoneError, "provider error"):
                Phone(SERIAL).clips()
