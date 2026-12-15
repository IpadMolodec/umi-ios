# UMI USB UDP read-only block protocol v1

Status: protocol v1 has a host-side server and an experimental XNU client patch.
The XNU patch has not been applied to a full XNU checkout, compiled, or tested
on UMI hardware. It requires boot arguments `rd=netroot0 sweetusb=2`.

## Endpoint and trust boundary

- Host server: UDP `192.168.7.1:7777`.
- Expected phone peer: `192.168.7.2`.
- The server binds to the host address and silently ignores datagrams from every
  other source IPv4 address.
- The operator must pass one explicit regular image-file path. Directories and
  block devices are rejected; the file is opened with `rb`. The server never
  creates, truncates, or writes an image.
- This is a lab transport, not an authenticated network protocol. Use only on
  the direct USB-ECM link, not on an untrusted LAN.

## Wire format

All integer fields are unsigned and big-endian. Datagram sizes are bounded.

Request header, exactly 20 bytes (`!4sBBIQH`):

| Field | Size | Meaning |
|---|---:|---|
| magic | 4 | ASCII `UMIB` |
| version | 1 | `1` |
| opcode | 1 | `1` = READ, `2` = WRITE (always rejected), `3` = INFO |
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

## Reliability behavior in the experimental XNU client patch

UDP does not guarantee delivery, ordering, or uniqueness. The experimental
client uses one outstanding request at a time, reuses the same request ID for
retries, polls non-blocking receive with a bounded timeout, validates the peer
address/port, header fields, payload length and CRC, and fails root selection
closed after a bounded number of attempts. The current patch allows 15 attempts
with a 2-second response window each (up to about 30 seconds when packets are
sent but no valid response arrives). This is intended to tolerate slow USB-ECM
enumeration and host startup; it is not evidence that link readiness or packet
 delivery works on hardware. Repeated READ requests are
idempotent. The current client has no authentication, concurrency, or cache.
It must only be used over the direct USB-ECM link.

## Host prototype

On a Linux host with the phone's USB-ECM interface connected, the helper can
configure the host address and start both UDP services:

```sh
tools/sweet-usbnet.sh /path/to/kernel.log /path/to/disposable-or-test-root.img
```

The first argument is the optional kernel log file; the second is the explicit
read-only image path. The helper serves that image on UDP/7777 and keeps the
existing log listener on UDP/5140. Do not select a raw block device or a personal
data partition.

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
