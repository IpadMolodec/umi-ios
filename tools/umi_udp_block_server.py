#!/usr/bin/env python3
"""Read-only UDP block server for the UMI early-boot transport prototype.

Protocol v1 is deliberately small and bounded. The server exposes exactly one
explicitly selected image file, opens it read-only, and accepts packets only
from the configured peer address.
"""
from __future__ import annotations

import argparse
import socket
import struct
import zlib
from pathlib import Path

MAGIC = b"UMIB"
VERSION = 1
OP_READ = 1
OP_WRITE = 2
OP_INFO = 3
STATUS_OK = 0
STATUS_BAD_REQUEST = 1
STATUS_RANGE = 2
STATUS_UNSUPPORTED = 3
MAX_PAYLOAD = 1024
REQUEST = struct.Struct("!4sBBIQH")
RESPONSE = struct.Struct("!4sBBHIQHI")
DEFAULT_BIND = "192.168.7.1"
DEFAULT_PEER = "192.168.7.2"
DEFAULT_PORT = 7777


def make_response(status: int, request_id: int, offset: int,
                  payload: bytes = b"") -> bytes:
    checksum = zlib.crc32(payload) & 0xFFFFFFFF
    return RESPONSE.pack(MAGIC, VERSION, status, 0, request_id,
                         offset, len(payload), checksum) + payload


def handle_packet(packet: bytes, image, image_size: int) -> bytes | None:
    """Return one protocol response, or None for an unparseable datagram."""
    if len(packet) < REQUEST.size:
        return None
    try:
        magic, version, opcode, request_id, offset, length = REQUEST.unpack_from(packet)
    except struct.error:
        return None

    if magic != MAGIC or version != VERSION or len(packet) != REQUEST.size:
        return None
    if opcode == OP_WRITE:
        return make_response(STATUS_UNSUPPORTED, request_id, offset)
    if opcode == OP_INFO:
        if offset != 0 or length != 0:
            return make_response(STATUS_BAD_REQUEST, request_id, offset)
        return make_response(STATUS_OK, request_id, 0, struct.pack("!Q", image_size))
    if opcode != OP_READ or length == 0 or length > MAX_PAYLOAD:
        return make_response(STATUS_BAD_REQUEST, request_id, offset)
    if offset > image_size or length > image_size - offset:
        return make_response(STATUS_RANGE, request_id, offset)

    image.seek(offset)
    payload = image.read(length)
    if len(payload) != length:
        return make_response(STATUS_RANGE, request_id, offset)
    return make_response(STATUS_OK, request_id, offset, payload)


def serve(args: argparse.Namespace) -> None:
    image_path = Path(args.image)
    if not image_path.is_file():
        raise SystemExit("refusing non-regular image path")
    # Explicit read-only open; never create or modify the image.
    with image_path.open("rb") as image:
        image_size = image_path.stat().st_size
        if image_size <= 0:
            raise SystemExit("refusing an empty image")
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.bind((args.bind, args.port))
            print(f"read-only image server: {image_path} ({image_size} bytes)")
            print(f"UDP {args.bind}:{args.port}; allowed peer {args.peer}")
            while True:
                packet, address = sock.recvfrom(2048)
                if address[0] != args.peer:
                    continue
                response = handle_packet(packet, image, image_size)
                if response is not None:
                    sock.sendto(response, address)
        finally:
            sock.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", help="explicit image file to export read-only")
    parser.add_argument("--bind", default=DEFAULT_BIND)
    parser.add_argument("--peer", default=DEFAULT_PEER)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be in 1..65535")
    serve(args)


if __name__ == "__main__":
    main()
