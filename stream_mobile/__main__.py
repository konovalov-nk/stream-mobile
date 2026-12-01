import argparse
import os
import sys

from .phone import Phone, PhoneError


def main(argv=None):
    parser = argparse.ArgumentParser(prog="stream-mobile")
    parser.add_argument("--serial", default=os.environ.get("STREAM_MOBILE_SERIAL"),
                        help="Wi-Fi ADB serial или IP:порт")
    parser.add_argument("--downloads", default=os.environ.get("STREAM_MOBILE_DOWNLOADS", "~/Downloads"),
                        help="папка скачивания (по умолчанию ~/Downloads)")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("tui", help="открыть терминальный интерфейс (по умолчанию)")
    commands.add_parser("record", help="один раз нажать Start/Stop в открытой камере")
    phone_commands = commands.add_parser("phone").add_subparsers(dest="action", required=True)
    phone_commands.add_parser("status")
    connect = phone_commands.add_parser("connect")
    connect.add_argument("address", nargs="?", help="адрес подключения, не адрес спаривания")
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
                raise PhoneError("Для TUI нужен интерактивный терминал.")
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
                raise PhoneError("Удаление требует подтверждения в интерактивном терминале.")
            if input(f"Удалить с телефона {clip.name} ({clip.mib})? [y/N] ").lower() != "y":
                print("Отменено.")
                return 1
            phone.delete(clip)
            print(f"Удалён: {clip.name}")
    except (PhoneError, OSError) as exc:
        print(f"stream-mobile: {exc}", file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
