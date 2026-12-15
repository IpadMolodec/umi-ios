import importlib.util
import io
from pathlib import Path
import unittest
import zlib

MODULE_PATH = Path(__file__).resolve().parents[1] / "tools" / "umi_udp_block_server.py"
SPEC = importlib.util.spec_from_file_location("umi_udp_block_server", MODULE_PATH)
SERVER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SERVER)

MAGIC = SERVER.MAGIC
VERSION = SERVER.VERSION
OP_READ = SERVER.OP_READ
OP_WRITE = SERVER.OP_WRITE
STATUS_OK = SERVER.STATUS_OK
STATUS_RANGE = SERVER.STATUS_RANGE
STATUS_UNSUPPORTED = SERVER.STATUS_UNSUPPORTED
MAX_PAYLOAD = SERVER.MAX_PAYLOAD
REQUEST = SERVER.REQUEST
RESPONSE = SERVER.RESPONSE
handle_packet = SERVER.handle_packet


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.data = bytes((i % 251 for i in range(4096)))
        self.image = io.BytesIO(self.data)

    def request(self, opcode=OP_READ, request_id=7, offset=0, length=64):
        return REQUEST.pack(MAGIC, VERSION, opcode, request_id, offset, length)

    def response(self, packet):
        fields = RESPONSE.unpack_from(packet)
        payload = packet[RESPONSE.size:]
        return fields, payload

    def test_read_at_zero(self):
        packet = handle_packet(self.request(), self.image, len(self.data))
        fields, payload = self.response(packet)
        self.assertEqual(fields[2], STATUS_OK)
        self.assertEqual(fields[4], 7)
        self.assertEqual(fields[5], 0)
        self.assertEqual(payload, self.data[:64])
        self.assertEqual(fields[7], zlib.crc32(payload) & 0xFFFFFFFF)

    def test_last_valid_byte(self):
        packet = handle_packet(
            self.request(request_id=8, offset=4095, length=1),
            self.image, len(self.data))
        fields, payload = self.response(packet)
        self.assertEqual(fields[2], STATUS_OK)
        self.assertEqual(payload, self.data[-1:])

    def test_reject_out_of_bounds(self):
        packet = handle_packet(
            self.request(offset=4095, length=2), self.image, len(self.data))
        self.assertEqual(self.response(packet)[0][2], STATUS_RANGE)

    def test_reject_write(self):
        packet = handle_packet(
            self.request(opcode=OP_WRITE), self.image, len(self.data))
        self.assertEqual(self.response(packet)[0][2], STATUS_UNSUPPORTED)

    def test_reject_oversized_read(self):
        packet = handle_packet(
            self.request(length=MAX_PAYLOAD + 1), self.image, len(self.data))
        self.assertIsNotNone(packet)
        self.assertNotEqual(self.response(packet)[0][2], STATUS_OK)

    def test_reject_malformed_packets(self):
        self.assertIsNone(handle_packet(b"short", self.image, len(self.data)))
        self.assertIsNone(handle_packet(
            self.request() + b"trailing", self.image, len(self.data)))
        bad_magic = REQUEST.pack(b"NOPE", VERSION, OP_READ, 1, 0, 1)
        self.assertIsNone(handle_packet(bad_magic, self.image, len(self.data)))

    def test_duplicate_request_is_idempotent(self):
        request = self.request(request_id=99, offset=123, length=128)
        first = handle_packet(request, self.image, len(self.data))
        second = handle_packet(request, self.image, len(self.data))
        self.assertEqual(first, second)

    def test_zero_length_rejected(self):
        packet = handle_packet(
            self.request(length=0), self.image, len(self.data))
        self.assertNotEqual(self.response(packet)[0][2], STATUS_OK)


if __name__ == "__main__":
    unittest.main()
