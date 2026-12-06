"""Manage a Rev E pager over its USB-C serial port. Passwords stay off the command line."""
import argparse
import getpass
import json
import re
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit


def network_name(value):
    if not 1 <= len(value.encode("utf-8")) <= 32 or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ValueError("SSID must be 1–32 UTF-8 bytes, without control characters")
    return value


def passphrase(value):
    size = len(value.encode("utf-8"))
    if (8 <= size <= 63 or re.fullmatch(r"[0-9a-fA-F]{64}", value)) and all(c.isprintable() for c in value):
        return value
    raise ValueError("Enter an 8–63 byte passphrase or a 64-digit hexadecimal PSK")


def configure():
    url = input("HTTPS base URL: ").strip().rstrip("/")
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password or parts.query or parts.fragment:
        raise ValueError("Enter the HTTPS URL of your pager API")
    token = getpass.getpass("Pager device token: ")
    if not 20 <= len(token.encode()) <= 512:
        raise ValueError("Device token must be 20–512 bytes")
    ca = Path(input("Root CA certificate PEM path: ").strip()).expanduser().read_text()
    if not ca.startswith("-----BEGIN CERTIFICATE-----") or len(ca.encode()) > 7000:
        raise ValueError("Expected PEM CA certificate(s), up to 7000 bytes")
    profiles = []
    print("Enter 2.4 GHz personal Wi-Fi profiles. Blank SSID finishes.")
    while len(profiles) < 10:
        ssid = input("SSID: ")
        if not ssid:
            break
        network_name(ssid)
        if any(p["ssid"] == ssid for p in profiles):
            raise ValueError("Duplicate SSID")
        profiles.append({"ssid": ssid, "password": passphrase(getpass.getpass("Wi-Fi passphrase: "))})
    return dict(op="configure", url=url, token=token, ca=ca, networks=profiles)


def exchange(port, msg, timeout=6):
    data = json.dumps(msg, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(data) > 12000:
        raise ValueError("Configuration exceeds device capacity")
    port.write(data + b"\n")
    port.flush()
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            reply = json.loads(port.readline())
        except (ValueError, UnicodeError):
            continue  # Ignore boot banners and incomplete serial input.
        if isinstance(reply, dict) and isinstance(reply.get("ok"), bool):
            if not reply["ok"]:
                raise ValueError("Pager rejected request: " + reply.get("error", "unknown error"))
            return reply
    raise TimeoutError("No acknowledgement; reconnect and use status to inspect the device before retrying")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", help="USB serial port, for example /dev/cu.usbmodem101")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("setup", help="Configure server and replace the saved profile list")
    commands.add_parser("status", help="Read connection state, outbox state, and saved SSID names")
    commands.add_parser("repair-outbox", help="Discard an unreadable outbox record and restart")
    for name, msg in (("add", "Add a new SSID or update its password"), ("forget", "Remove only the named SSID")):
        sub = commands.add_parser(name, help=msg)
        sub.add_argument("ssid", help="Exact SSID, case sensitive")
    args = parser.parse_args(argv)
    op = args.command or "setup"
    import serial
    with serial.Serial(args.port, 115200, timeout=0.3, write_timeout=2) as port:
        time.sleep(1.1)
        port.reset_input_buffer()
        status = exchange(port, {"op": "status"})
        if op == "status":
            print(json.dumps(status, ensure_ascii=False, indent=2))
            return
        if op == "repair-outbox":
            if not status.get("corruptOutbox"):
                raise ValueError("Device does not report a corrupt outbox record")
            answer = input("Unreadable reply cannot be recovered. Type DISCARD CORRUPT REPLY to erase it: ")
            if answer != "DISCARD CORRUPT REPLY":
                return
            req = {"op": op, "confirm": answer}
        elif op == "setup":
            if status["configured"]:
                answer = input("Replace server credentials and all Wi-Fi profiles? Type REPLACE: ")
                if answer != "REPLACE":
                    return
            req = configure()
        else:
            name = network_name(args.ssid)
            if op == "forget":
                if name not in status["ssids"]:
                    raise ValueError("SSID not saved")
                req = {"op": "forget", "ssid": name}
            else:
                if not status["configured"]:
                    raise ValueError("Run setup first")
                if name not in status["ssids"] and len(status["ssids"]) >= 10:
                    raise ValueError("All ten profile slots are occupied")
                req = {"op": "upsert", "ssid": name, "password": passphrase(getpass.getpass("Wi-Fi passphrase: "))}
        exchange(port, req)
        print("Pager acknowledged the save and is restarting.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TimeoutError, KeyboardInterrupt) as exc:
        sys.exit(str(exc) or "Canceled")
