# UMI file-backed HFS root: implementation study

Status: source-level design study, 2026-12-15. No device writes, no boot attempt, no Actions run.

## Verified current root path

In `xnu/patches/0028-sweet-ufs-root-device.patch`:

- `IOFindBSDRoot` recognizes `rd=ufsroot0`, calls `sweet_ufs_rootdev()`, and returns its BSD block-device number as the root device.
- `sweet_ufs_init()` reads the UFS controller from the `/sweet-ufs` ADT node, takes over the bootloader's UFSHCI request list, and reads GPT on LUN 0.
- The partition name comes from `ufsroot=` (default `userdata`).
- The driver registers a block device with `bdevsw_add()` and a matching character device, then serves `B_READ` requests through `sweet_ufs_strategy()`.
- The strategy translates BSD block offsets into partition-relative UFS reads. Writes are rejected with `EROFS` in this patch.
- HFS+ is mounted later by the normal root-mount path. The driver does not understand filesystems inside the selected partition.

This means the existing code already establishes the useful interface: a read-only BSD block device can be selected as the root by `IOFindBSDRoot`. A file-backed device can expose an HFS image through the same interface without changing HFS itself.

## Required file-backed design

Proposed boot argument: `rd= filehfs0` (final spelling not selected).

1. Keep the existing raw UFS reader as the bottom layer.
2. Before root mount, read-only parse the Android userdata filesystem directly from raw UFS blocks. Do not mount it and do not replay its journal.
3. Resolve one pre-existing image file to its physical data extents.
4. Register a second BSD block device whose strategy maps each requested HFS image byte range through that extent list to raw UFS reads.
5. Keep all writes rejected. Check every arithmetic operation and every extent against the userdata partition bounds.
6. Let the existing HFS+ mount path mount the virtual device.

The extent map must support fragmented files, sparse-file holes, large files, and the filesystem's actual block size. Sparse holes must read as zeroes. The implementation must reject unsupported extent formats rather than guessing.

## Critical feasibility gate: Android encryption (device result: blocked)

The device's read-only report supplied on 2026-12-15 shows:

- `/data` is mounted as F2FS on `/dev/block/dm-64`.
- Mount options include `inlinecrypt`.
- `ro.crypto.state=encrypted`.
- `ro.crypto.type=file` (file-based encryption / fscrypt).
- `ro.crypto.metadata.enabled=true`.

This is a hard blocker for the proposed raw-UFS file-backed design in its current form. The raw UFS driver sees the physical storage below Android's device-mapper encryption layers, not the decrypted `/dev/block/dm-64` view. Metadata encryption means a parser operating directly on the raw partition cannot assume it can even read F2FS metadata as plaintext. File-based encryption additionally means file contents may be ciphertext without the relevant fscrypt keys.

Do not start an F2FS parser against the raw userdata partition: it would be operating on encrypted data, not a normal F2FS volume. Do not inspect or export device-mapper crypt tables because they may disclose key material. The current XNU path has no demonstrated way to recreate Android's dm-crypt/fscrypt key setup or obtain the required keys before root mount.

Conclusion: the file-backed image inside the existing `/data` partition is not a viable non-destructive transport with the current boot architecture. Reopen this path only if a separately verified plaintext block interface is available to XNU without Android userspace secrets. No such interface is currently known.

## Rejected shortcuts

- The current `--ramdisk` option in `tools/mkpayload.py` appends the entire image as a kernel payload segment, advances `kernel_end`, and advertises it through ADT `RAMDisk`. It does not stream data from storage. A 16 GiB image cannot fit in the currently documented kernel-managed memory window.
- The existing `shim/ufs.c` is an early read-only hardware probe. It is not a filesystem parser or a file-backed root device.
- Pointing `ufsroot=` at userdata exposes the entire raw partition. It does not locate a file within Android userdata and is not acceptable for the non-destructive milestone.

## Next transport direction

1. Stop work on a raw-UFS F2FS parser for the current encrypted userdata layout.
2. Investigate non-destructive alternatives that do not require XNU to decrypt Android userdata: a host-provided read-only block stream over a supported transport, or a separately available unencrypted storage region that already exists and can be used without repartitioning.
3. For any candidate, prove the complete data path and memory/throughput requirements on the host before modifying the boot chain.
4. Keep the existing rootfs image and staging tree unchanged.

Safety invariant: no GPT edits, no formatting, no writes to userdata, no `fastboot flash`. Hardware tests remain temporary `fastboot boot` only.
