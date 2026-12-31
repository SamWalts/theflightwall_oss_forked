import asyncio
import contextlib
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import provision


class ClientTests(unittest.TestCase):
    def test_invalid_edits(self):
        for fields in ({}, {"port": 0}, {"port": 65536}, {"host": "pi:8080"},
                       {"host": "http://pi"}, {"host": "10.0.0.999"}, {"host": "pi/"},
                       {"ssid": "a" * 33, "password": "x" * 12},
                       {"ssid": "a", "password": "x" * 7}, {"brightness": 0},
                       {"brightness": 6}, {"ssid": "a", "password": "x" * 64}):
            with self.subTest(fields=list(fields)), self.assertRaises(ValueError):
                provision.encode(**fields)

    def test_reference_client_and_firmware(self):
        with tempfile.TemporaryDirectory() as folder:
            binary = Path(folder) / "settings"
            subprocess.run(["c++", "-std=c++11", "-Wall", "-Wextra", "-Werror",
                            "-I", str(ROOT / "src"), str(ROOT / "tests/settings_test.cpp"),
                            "-o", str(binary)], check=True)
            data = bytearray()
            for payload in (provision.encode("é" * 16, "x" * 63, "pi.local", 8080, 2),
                            provision.encode(host="wall.local", port=65535)):
                for packet in provision.frames(payload):
                    self.assertLessEqual(len(packet), 20)
                    data.append(len(packet))
                    data.extend(packet)
            subprocess.run([str(binary), "replay"], input=data, check=True)

    def test_gatt_ids(self):
        import re
        source = (ROOT / "src/SetupBle.cpp").read_text()
        service = bytearray(int(x, 16) for x in re.search(
            r"service\[\] = \{([^}]+)\}", source).group(1).split(","))
        for field, expected in (("command", provision.COMMAND), ("status", provision.STATUS)):
            service[12] = int(re.search(field + r"\[12\] = (\d+)", source).group(1))
            self.assertEqual(str(uuid.UUID(bytes=bytes(reversed(service)))), expected)

    def test_confirmation_and_failure(self):
        class Client:
            def __init__(self, final):
                self.states = iter([b"ready", final])
                self.writes = []

            async def read_gatt_char(self, characteristic):
                assert characteristic == provision.STATUS
                return next(self.states)

            async def write_gatt_char(self, characteristic, packet, response):
                assert characteristic == provision.COMMAND and response
                self.writes.append(packet)

        payload = provision.encode(port=8081)
        client = Client(b"saved")
        with contextlib.redirect_stdout(io.StringIO()):
            asyncio.run(provision.send(client, payload))
        self.assertEqual(client.writes, [bytes([0, 1, 1, 4, 31, 145])])
        for status in (b"invalid", b"wifi_failed", b"storage_error"):
            with self.assertRaises(provision.SetupError):
                asyncio.run(provision.send(Client(status), payload))


if __name__ == "__main__":
    unittest.main()
