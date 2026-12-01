import argparse
import os
import sys

from .phone import Phone, PhoneError


def main(argv=None):
    parser = argparse.ArgumentParser(prog="stream-mobile")
    parser.add_argument("--serial", default=os.environ.get("STREAM_MOBILE_SERIAL"),
                        help="Wi-Fi ADB serial or IP:port")
    parser.add_argument("--downloads", default=os.environ.get("STREAM_MOBILE_DOWNLOADS", "~/Downloads"),
                        help="download directory (default ~/Downloads)")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("tui", help="open the terminal UI (default)")
    commands.add_parser("record", help="tap Start/Stop once in the open camera")
    phone_commands = commands.add_parser("phone").add_subparsers(dest="action", required=True)
    phone_commands.add_parser("status")
    connect = phone_commands.add_parser("connect")
    connect.add_argument("address", nargs="?", help="connect address, not the pairing address")
    file_commands = commands.add_parser("files").add_subparsers(dest="action", required=True)
    file_commands.add_parser("list")
    download = file_commands.add_parser("download")
    download.add_argument("name")
    download.add_argument("directory", nargs="?")
    delete = file_commands.add_parser("delete")
    delete.add_argument("name")
    args = parser.parse_args(argv)
    phone = Phone(getattr(args, "address", None) or args.serial)

    try:
        if args.command in (None, "tui"):
            if not (sys.stdin.isatty() and sys.stdout.isatty()):
                raise PhoneError("The TUI needs an interactive terminal.")
            from .tui import run
            run(phone, args.downloads)
        elif args.command == "phone":
            if args.action == "connect":
                print(phone.open_mirror())
            else:
                device = phone.status()
                if device.state != "device":
                    raise PhoneError(device.hint)
                columns = [device.serial, device.state, device.model]
                if device.endpoint and device.endpoint != device.serial:
                    columns.append(device.endpoint)
                print("\t".join(columns))
        elif args.command == "record":
            print(phone.record())
        elif args.action == "list":
            for clip in phone.clips():
                print(f"{clip.date}\t{clip.mib}\t{clip.name}")
        elif args.action == "download":
            print(phone.download(phone.find(args.name), args.directory or args.downloads))
        else:
            clip = phone.find(args.name)
            if not sys.stdin.isatty():
                raise PhoneError("Deletion requires confirmation in an interactive terminal.")
            if input(f"Delete {clip.name} ({clip.mib}) from the phone? [y/N] ").lower() != "y":
                print("Cancelled.")
                return 1
            phone.delete(clip)
            print(f"Deleted: {clip.name}")
    except (PhoneError, OSError) as exc:
        print(f"stream-mobile: {exc}", file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
