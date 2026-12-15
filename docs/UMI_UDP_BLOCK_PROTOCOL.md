# UMI USB UDP read-only block protocol v1

Status: host-side prototype specification. No kernel client or hardware test is
implemented by this document.

## Endpoint and trust boundary

- Host server: UDP `192.168.7.1:7777`.
- Expected phone peer: `192.168.7.2`.
- The server binds to the host address and silently ignores datagrams from every
  other source IPv4 address.
- The operator must pass one explicit image path. It is opened with `rb`; the
  server never creates, truncates, or writes an image.
- This is a lab transport, not an authenticated network protocol. Use only on
  the direct USB-ECM link, not on an untrusted LAN.

## Wire format

All integer fields are unsigned and big-endian. Datagram sizes are bounded.

Request header, exactly 20 bytes (`!4sBBIQH`):

| Field | Size | Meaning |
|---|---:|---|
| magic | 4 | ASCII `UMIB` |
| version | 1 | `1` |
| opcode | 1 | `1` = READ, `2` = WRITE (always rejected) |
| request_id | 4 | Client-chosen ID, reused on retransmission |
| offset | 8 | Byte offset in the selected image |
| length | 2 | Read length, 1..1024 bytes |

Response header, exactly 26 bytes (`!4sBBHIQHI`):

| Field | Size | Meaning |
|---|---:|---|
| magic | 4 | ASCII `UMIB` |
| version | 1 | `1` |
| status | 1 | 0 OK, 1 malformed request, 2 out of range, 3 unsupported opcode |
| reserved | 2 | Must be zero |
| request_id | 4 | Echoed from request |
| offset | 8 | Echoed byte offset |
| length | 2 | Payload length |
| crc32 | 4 | CRC-32/ISO-HDLC of payload |
| payload | 0..1024 | Present only for successful reads |

INFO requires offset=0 and length=0 and returns the image size as an 8-byte
big-endian payload. This lets a future kernel block device learn the exact
virtual disk capacity without hardcoding the image size. READ accepts 1..1024
bytes. The largest READ response is 1050 bytes, below the usual 1200-byte
conservative UDP payload budget. The server rejects malformed headers, extra
request bytes, unknown opcodes, invalid INFO requests, zero-length READs,
READs over 1024 bytes, and ranges outside the image. WRITE never changes the
image and receives status 3.

## Reliability requirements for a future kernel client

UDP does not guarantee delivery, ordering, or uniqueness. A client must:
1. Allow only one outstanding request initially.
2. Retransmit the exact same request ID, offset, and length after timeout.
3. Accept a response only if magic, version, status, request ID, offset, length,
   and CRC all match expectations.
4. Retry a bounded number of times, then fail root-device initialization closed.
5. Never treat a partial, stale, oversized, or malformed response as block data.

Repeated READ requests are idempotent. The host re-reads the same immutable
image range and returns the same bytes. The current prototype does not implement
authentication, concurrent request scheduling, or a kernel-side cache.

## Host prototype

From the repository root:

```sh
python3 -m unittest tests.test_umi_udp_block_server -v
python3 tools/umi_udp_block_server.py /path/to/disposable-test.img
```

The test suite uses both an in-memory byte image and a temporary disposable
image file served over loopback UDP. It covers offset zero, the final valid
byte, INFO size discovery, out-of-range reads, WRITE rejection, malformed
packets, oversized and zero-length requests, checksums, duplicate request IDs,
and a real UDP request/reply against a temporary file.

Do not point the server at a personal-data partition or any writable block
device. Do not expose this service beyond the direct USB-ECM peer.
