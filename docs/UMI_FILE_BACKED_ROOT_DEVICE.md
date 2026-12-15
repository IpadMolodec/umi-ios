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

## Critical feasibility gate: Android encryption

Raw physical reads do not automatically provide the same bytes that Android's VFS returns for an encrypted file. If the image file is protected by fscrypt/file-based encryption, raw extent reads may return ciphertext. Metadata encryption may also prevent parsing filesystem metadata before the relevant keys are available.

Therefore, identifying ext4 versus F2FS is not enough. Before implementing the parser, establish whether a chosen image file can be read as plaintext from raw UFS without Android userspace keys. Do not assume that a normal file under `/data` is suitable.

## Rejected shortcuts

- The current `--ramdisk` option in `tools/mkpayload.py` appends the entire image as a kernel payload segment, advances `kernel_end`, and advertises it through ADT `RAMDisk`. It does not stream data from storage. A 16 GiB image cannot fit in the currently documented kernel-managed memory window.
- The existing `shim/ufs.c` is an early read-only hardware probe. It is not a filesystem parser or a file-backed root device.
- Pointing `ufsroot=` at userdata exposes the entire raw partition. It does not locate a file within Android userdata and is not acceptable for the non-destructive milestone.

## Next validation steps

1. Read-only identify userdata filesystem, block size, partition geometry, and encryption state.
2. Determine whether an unencrypted, raw-readable image file is possible without changing the existing Android data layout.
3. Only then choose an ext4 or F2FS parser and build host-side tests against disposable filesystem images.
4. Add the virtual BSD device only after the parser and extent mapper pass tests.

Safety invariant: no GPT edits, no formatting, no writes to userdata, no `fastboot flash`. Hardware tests remain temporary `fastboot boot` only.
