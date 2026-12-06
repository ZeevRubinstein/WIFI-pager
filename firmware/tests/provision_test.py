from pathlib import Path
import sys
import unittest
import json

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from provision import exchange, network_name, passphrase


class Port:
    def __init__(self, *lines):
        self.lines = iter(lines)

    def write(self, data):
        self.written = json.loads(data)

    def flush(self):
        pass

    def readline(self):
        return next(self.lines, b"")


class UsbTest(unittest.TestCase):
    def test_ssid(self):
        self.assertEqual(network_name("רשת ביתית"), "רשת ביתית")
        for s in ("", "א" * 17, "foo\x00bar"):
            with self.assertRaises(ValueError):
                network_name(s)

    def test_psk(self):
        for s in ("correct key", "a" * 64):
            self.assertEqual(passphrase(s), s)
        for s in ("tiny", "z" * 64, "hello\nworld"):
            with self.assertRaises(ValueError):
                passphrase(s)

    def test_ack(self):
        port = Port(b"boot: 123\n", b'{"ok":true,"ssids":["home"]}\n')
        self.assertEqual(exchange(port, {"op": "status"})["ssids"], ["home"])
        self.assertEqual(port.written, {"op": "status"})

    def test_no_false_ack(self):
        for lines, error in (((b'{"ok":false,"error":"full"}',), ValueError),
                             ((b'{"unknown":true}',), TimeoutError)):
            with self.assertRaises(error):
                exchange(Port(*lines), {"op": "forget", "ssid": "x"}, timeout=0.02)


if __name__ == "__main__":
    unittest.main()
