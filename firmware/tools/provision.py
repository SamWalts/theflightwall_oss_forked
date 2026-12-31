#!/usr/bin/env python3
"""Local FlightWall BLE setup. Never pass network credentials on the command line."""

import argparse
import asyncio
import getpass
import re
import sys
import warnings

COMMAND = "478a0001-352e-47b8-918c-4594fa128001"
STATUS = "478a0002-352e-47b8-918c-4594fa128001"


class SetupError(Exception):
    """A safe, fixed message for the user."""


def field(value, limit, label):
    raw = value.encode("utf-8")
    if not 1 <= len(raw) <= limit or b"\x00" in raw:
        raise ValueError(f"{label} must contain 1 to {limit} bytes without NUL.")
    return bytes([len(raw)]) + raw


def encode(ssid=None, password=None, host=None, port=None, brightness=None):
    payload = bytearray([1, 0])
    if ssid is not None:
        payload[1] |= 1
        payload.extend(field(ssid, 32, "SSID"))
        if password is None or not re.fullmatch(r"[ -~]{8,63}|[a-fA-F0-9]{64}", password):
            raise ValueError("Use an 8–63 character printable ASCII passphrase or 64 hex digits.")
        payload.extend(field(password, 64, "Passphrase"))
    elif password is not None:
        raise ValueError("Supply an SSID with the passphrase.")
    if host is not None:
        labels = host.split(".")
        if any(not re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", label)
               for label in labels):
            raise ValueError("Enter only a Pi hostname or IPv4 address.")
        if all(label.isdigit() for label in labels):
            if len(labels) != 4 or any(int(x) > 255 or str(int(x)) != x for x in labels):
                raise ValueError("Invalid IPv4 address.")
        payload[1] |= 2
        payload.extend(field(host, 127, "Host"))
    if port is not None:
        if not 1 <= port <= 65535:
            raise ValueError("Port must be in 1–65535.")
        payload[1] |= 4
        payload.extend(port.to_bytes(2, "big"))
    if brightness is not None:
        if not 1 <= brightness <= 5:
            raise ValueError("Brightness must be in 1–5.")
        payload[1] |= 8
        payload.append(brightness)
    if not payload[1]:
        raise ValueError("Choose at least one setting to change.")
    return payload


def frames(payload):
    if not 2 <= len(payload) <= 240:
        raise ValueError("Invalid settings message size.")
    for seq, start in enumerate(range(0, len(payload), 18)):
        yield bytes([seq, int(start + 18 >= len(payload))]) + payload[start:start + 18]


async def send(client, payload):
    if bytes(await client.read_gatt_char(STATUS)) != b"ready":
        raise SetupError("Reopen setup and pair again.")
    for packet in frames(payload):
        await client.write_gatt_char(COMMAND, packet, response=True)
    for _ in range(60):
        result = bytes(await client.read_gatt_char(STATUS))
        if result == b"saved":
            print("Settings saved. The wall will restart and contact the configured Pi.")
            return
        if result == b"wifi_failed":
            raise SetupError("Wi-Fi check failed. Previous settings retained.")
        if result == b"storage_error":
            raise SetupError("Storage failed. Check the wall before retrying.")
        if result != b"checking":
            raise SetupError("Settings rejected. Verify the fields and include Wi-Fi on first use.")
        await asyncio.sleep(0.5)
    raise SetupError("Confirmation timed out. Check the wall before retrying.")


async def provision(payload, address):
    from bleak import BleakClient, BleakScanner

    print("Scanning for FlightWall for 10 seconds…")
    devices = await BleakScanner.discover(timeout=10, return_adv=True)
    matches = [device for device, adv in devices.values()
               if adv.local_name == "FlightWall" and
               (not address or device.address.lower() == address.lower())]
    if len(matches) != 1:
        for device in matches:
            print("FlightWall", device.address)
        raise SetupError("Expected one wall. Check setup mode or choose --device ADDRESS.")
    print("Enter the six digits on the wall in your operating system’s pairing dialog.")
    async with BleakClient(matches[0], pair=sys.platform != "darwin", timeout=90) as client:
        await send(client, payload)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wifi", action="store_true", help="prompt for Wi-Fi details")
    parser.add_argument("--host", help="Pi IPv4 address or hostname, without scheme or port")
    parser.add_argument("--port", type=int, help="Pi HTTP port")
    parser.add_argument("--brightness", type=int, help="LED brightness, 1–5")
    parser.add_argument("--device", help="BLE address or macOS device UUID")
    args = parser.parse_args()
    ssid = password = None
    if args.wifi:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                ssid = input("Wi-Fi SSID: ")
                password = getpass.getpass("Wi-Fi passphrase (hidden): ")
        except (EOFError, getpass.GetPassWarning):
            parser.error("Use a terminal that supports hidden password input.")
    try:
        payload = encode(ssid, password, args.host, args.port, args.brightness)
    except ValueError as err:
        parser.error(str(err))
    if not sys.stdin.isatty():
        parser.error("Run setup in an interactive terminal so you can confirm pairing.")
    input("Hold BOOT for 2 seconds, release it, then press Enter when the wall shows BLE: FlightWall. ")
    try:
        asyncio.run(provision(payload, args.device))
    except ImportError:
        sys.exit("Install bleak in the active Python environment.")
    except SetupError as err:
        sys.exit(str(err))
    except Exception:
        # Some Bluetooth backends include the failed write in their exception.
        sys.exit("Bluetooth setup interrupted. Check the wall for the result and reopen setup if needed.")
    finally:
        payload[:] = bytes(len(payload))


if __name__ == "__main__":
    main()
