# Set up FlightWall over Bluetooth

Install the **esp32dev** firmware once on a BLE-capable ESP32 with a working LED
panel. Future changes to Wi-Fi, Pi host, HTTP port or brightness use Bluetooth.
A computer with Bluetooth LE and Python 3.10+ runs the [local client](tools/provision.py).
The Pi and the wall can both be offline during pairing.

## First setup

1. Check that BOOT on your board pulls GPIO 0 low. On a board without that button,
   connect a momentary switch between GPIO 0 and ground or select a free input
   in [HardwareConfiguration.h](config/HardwareConfiguration.h) before building.
   Press BOOT **after** startup. Holding it across power-on can enter the bootloader.
2. Build the `esp32dev` environment for the physical board. This version uses
   PlatformIO's `min_spiffs.csv` on a 4 MB ESP32 to fit BLE and Wi-Fi. The first
   USB installation must include the partition table. Back up any old SPIFFS
   files first because its boundaries change. The NVS partition retains its
   usual offset. Enter your credentials again when upgrading from header-based
   firmware. The production build ignores the old network headers. Connect the
   board over USB and run this from the repository root with PlatformIO installed.

   ```sh
   pio run -d firmware -e esp32dev -t upload
   ```
3. From the repository root on the computer, install [Bleak](https://bleak.readthedocs.io/en/latest/api/client.html)
   in a local Python environment. Setup needs no cloud account or Pi-side client.

   ```sh
   python3 -m venv .venv
   source .venv/bin/activate
   python3 -m pip install bleak==3.1.0
   ```

4. Run the command below with the Pi's actual LAN address and listening port.
   Enter your network name and password at the prompts. The terminal hides the
   password.

   ```sh
   python3 firmware/tools/provision.py --wifi --host 192.168.1.50 --port 8080
   ```

5. Hold **BOOT** for two seconds after startup. Release it when the wall asks.
   The ESP32 restarts and opens a two-minute setup window. When the wall shows
   **BLE: FlightWall**, press Enter in the terminal. Enter the six digits from
   the wall in your operating system's pairing dialog, including any leading
   zeros. On macOS, grant the terminal Bluetooth access if prompted. The first
   protected read can trigger pairing. On Linux, use a desktop pairing agent.
6. Wait for `saved` and the automatic restart. A Wi-Fi change has up to 20 seconds
   to join and get an IPv4 address. `Pi unavailable` means Wi-Fi is up but the
   configured feed is unreachable or unusable. Check the Pi's LAN binding,
   port and `/v1/flights` endpoint. Use the IP address if local DNS fails.

## Later changes

Reopen setup with BOOT for each update. Send only the fields you want to change.
Run these examples separately. Each successful change restarts the ESP32.

```sh
# Move the wall to another Wi-Fi network or change its password
python3 firmware/tools/provision.py --wifi

# Move to another Pi, keeping Wi-Fi and port
python3 firmware/tools/provision.py --host flightwall.local

# Change the ESP32's destination port only
python3 firmware/tools/provision.py --port 8081

# Dim the display
python3 firmware/tools/provision.py --brightness 2
```

Changing the port on the wall changes its HTTP destination. Configure the
[Pi service](../pi_enrichment/README.md) separately to listen on the same port.
A host or port edit works even if Wi-Fi or the Pi is down. A single request can
combine edits. A failed Wi-Fi trial discards that whole request.

| Field | Accepted input |
| --- | --- |
| Wi-Fi | 2.4 GHz personal network, 1–32 UTF-8 SSID bytes, 8–63 printable ASCII passphrase characters or 64 hex digits. Include both on first use and when changing Wi-Fi. |
| Host | Bare IPv4 or DNS name up to 127 ASCII bytes, without scheme, port, credentials or path. Default `raspberrypi.local`. |
| HTTP port | 1–65535. Default 8080. |
| Brightness | 1–5, starting at 5 with the stock configuration. The upper bound retains the project's low brightness setting. |

## Recovery and privacy

- `wifi_failed` leaves the previous record in place. A power interruption before
  commit also leaves the previous record active. Reopen setup with BOOT whenever
  the router, password or Pi changes. If a host or port is wrong, correct just
  that field. Ordinary Wi-Fi outages trigger retries every 20 seconds.
- Setup ends after one submission, pairing error, disconnect or timeout. If the
  OS remembers an earlier pairing, forget FlightWall in Bluetooth settings and
  reopen setup. For multiple nearby walls, select the reported `--device` address.
- To clear the FlightWall record, enter setup, release BOOT, then hold BOOT again
  for **10 seconds** until the panel requests release. Release and set up again
  with `--wifi`. This clears the application namespace. Earlier firmware may
  have kept separate Wi-Fi driver records in flash.
- The ESP32 displays an ephemeral pairing code. Keep the panel visible to the
  person pairing it and omit the code from recordings. Commands require a
  passkey-authenticated, encrypted BLE Secure Connections link. The only readable
  value is a short status. Keep Bluetooth packet logging off. Preferences stores
  the network secret in ordinary NVS on a stock board. Flash encryption requires
  separate board configuration.

## Physical acceptance

Record board model, button wiring, host OS, test date, observed status and Pi
request evidence with sensitive fields removed. Wokwi is a display mock.

1. Cold boot with blank settings and Wi-Fi off. Confirm the wall prompts for BOOT,
   advertises only after physical activation and stops accepting writes after
   two minutes. Try a wrong passkey and an interrupted upload. Neither may save.
2. Pair again, submit valid Wi-Fi and Pi settings, and confirm the Pi receives
   `GET /v1/flights`. Remove power and verify the same feed resumes.
3. Move the API to a second port. Send only `--port`, verify the new request,
   then power-cycle. Repeat with only `--host`. Leave the Pi down during one edit
   and confirm the saved endpoint works when the Pi returns.
4. Submit an incorrect passphrase along with a port change. Verify `wifi_failed`
   and recovery of the original network and endpoint. Try a successful Wi-Fi
   replacement with the Pi down, then restore the Pi. Watch for BLE disconnects,
   panel artifacts, resets and insufficient heap during DHCP.
5. Exercise reset and first-use setup again. Confirm ordinary operation with
   WAN disconnected, Bluetooth idle, and no credentials in serial output.

## Local protocol and storage

The service UUID is `478a0000-352e-47b8-918c-4594fa128001`. The [client](tools/provision.py)
defines the write-only command and read-only status UUIDs. Use write-with-response
frames of 3–20 bytes, with a zero-based sequence byte, final flag (0 or 1), then
1–18 bytes of payload. The device accepts a single ordered payload of at most
240 bytes per session. The first byte is version 1. The second byte specifies
which fields follow in order. Bit 0 carries SSID and passphrase together, bit 1
host, bit 2 big-endian unsigned 16-bit port and bit 3 brightness as one byte.
Each string starts with its byte length. Fields omitted from a patch keep their
saved values. Read status before sending and poll for confirmation after the
last write. A disconnect after submission can leave the client uncertain, so
check the wall's final message.

The complete record is stored as one versioned Preferences blob in the
`flightwall` namespace. The decoder accepts a network-only v0 record, adds the
default brightness and rewrites it as v1. Unsupported or malformed records
return the wall to the physical setup prompt. The BLE message version is
independent of the Pi flight schema.
