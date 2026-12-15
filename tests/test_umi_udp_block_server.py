import importlib.util
import io
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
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
OP_INFO = SERVER.OP_INFO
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

    def test_info_returns_exact_image_size(self):
        packet = handle_packet(
            REQUEST.pack(MAGIC, VERSION, OP_INFO, 44, 0, 0),
            self.image, len(self.data))
        fields, payload = self.response(packet)
        self.assertEqual(fields[2], STATUS_OK)
        self.assertEqual(fields[4], 44)
        self.assertEqual(fields[5], 0)
        self.assertEqual(fields[6], 8)
        self.assertEqual(payload, len(self.data).to_bytes(8, "big"))
        self.assertEqual(fields[7], zlib.crc32(payload) & 0xFFFFFFFF)

    def test_info_rejects_nonzero_range(self):
        packet = handle_packet(
            REQUEST.pack(MAGIC, VERSION, OP_INFO, 45, 1, 0),
            self.image, len(self.data))
        self.assertNotEqual(self.response(packet)[0][2], STATUS_OK)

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

    def test_server_refuses_non_regular_path(self):
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(
                [sys.executable, str(MODULE_PATH), directory],
                capture_output=True, text=True, timeout=3)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("refusing non-regular image path", result.stderr)

    def test_udp_server_reads_disposable_image_file(self):
        with tempfile.TemporaryDirectory() as directory:
            image_path = Path(directory) / "disposable.img"
            image_path.write_bytes(self.data)
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
                probe.bind(("127.0.0.1", 0))
                port = probe.getsockname()[1]

            process = subprocess.Popen([
                sys.executable, str(MODULE_PATH), str(image_path),
                "--bind", "127.0.0.1", "--peer", "127.0.0.1",
                "--port", str(port),
            ], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
                    client.settimeout(0.15)
                    request = self.request(request_id=1234, offset=100, length=512)
                    response = None
                    deadline = time.monotonic() + 4
                    while time.monotonic() < deadline:
                        if process.poll() is not None:
                            self.fail(process.stderr.read().decode("utf-8", "replace"))
                        client.sendto(request, ("127.0.0.1", port))
                        try:
                            response, _ = client.recvfrom(2048)
                            break
                        except socket.timeout:
                            continue
                    self.assertIsNotNone(response, "server did not answer before timeout")
                    fields, payload = self.response(response)
                    self.assertEqual(fields[2], STATUS_OK)
                    self.assertEqual(fields[4], 1234)
                    self.assertEqual(fields[5], 100)
                    self.assertEqual(payload, self.data[100:612])
                    self.assertEqual(fields[7], zlib.crc32(payload) & 0xFFFFFFFF)
            finally:
                process.terminate()
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=2)
                if process.stderr:
                    process.stderr.close()


if __name__ == "__main__":
    unittest.main()
