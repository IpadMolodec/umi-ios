# UMI rootfs transport: non-destructive path

Status: design investigation, 2026-12-15. No device writes or boot tests were performed for this note.

## Verified current architecture

- `tools/mkiosroot-from-exports.sh` produces a standalone 16 GiB case-sensitive journaled HFSX image. The current local image is a filesystem artifact, not a boot image.
- `tools/mkpayload.py --ramdisk` appends the entire image to the XNU payload and describes it as `RAMDisk` in the ADT. The shim copies every payload segment into XNU-managed physical RAM.
- The UMI ADT/kernel memory window is approximately 3.95 GiB (`0x100000000 + 0xfcc00000`). A 16 GiB root image cannot be supplied through this RAM-disk path.
- XNU patch `0028-sweet-ufs-root-device.patch` adds `rd=ufsroot0`. It discovers a GPT partition (default `userdata`) on the internal UFS LUN and exposes that raw partition as the root block device. It does not open a file inside Android's ext4 filesystem.
- The existing `shim/ufs.c` is a read-only hardware probe. It is not a file-backed HFS block device and is not the XNU root driver.
- The documented production path places HFS+ directly in `userdata`; that destroys Android user data. This project milestone must not silently take that path.

## Non-destructive transport options

### A. File-backed HFS block device over Android userdata (preferred research target)

Keep Android's userdata filesystem intact and store the HFSX image as an ordinary file. XNU would need a read-only lower-layer filesystem reader for the existing userdata format (likely ext4/F2FS depending on the live partition), an extent mapper for the image file, and a virtual BSD block device that translates HFS logical-block reads into reads of those extents on UFS.

This is not a small shim change. It requires:
1. Confirming the live userdata filesystem and image-file extent layout from a read-only Android/recovery session.
2. Implementing and host-testing the lower-layer filesystem metadata parser and extent mapper.
3. Adding a read-only virtual block device in XNU, with strict bounds checks and no write path.
4. Pointing HFS root mounting at that virtual device rather than the raw `userdata` partition.
5. Boot testing with the original Android data untouched and a verified recovery route.

Do not attempt this until the format, block geometry, extent semantics, and XNU startup ordering are documented and tested independently.

### B. Dedicated physical partition

Would allow the existing raw UFS/HFS root path with less new kernel code, but requires repartitioning or repurposing storage and risks Android/user data. Not part of the non-destructive milestone and must not be performed without a separate explicit decision and complete verified backups.

### C. RAM disk

The current full image is far larger than the UMI kernel memory window. Do not pass the 16 GiB image to `mkpayload.py --ramdisk`. A reduced image could be evaluated only after measuring its actual allocated content and kernel memory headroom; it must not be assumed to fit.

### D. USB/network-backed root

Potentially avoids internal partition changes, but requires a working host transport and an XNU block-device/network-root implementation. No such end-to-end path is currently verified on UMI, so this is not the shortest next step.

## Immediate next milestone

Before writing kernel code, collect read-only facts from the device:
- exact userdata filesystem type and block geometry;
- whether the root image can be stored as a sparse file without exhausting free space;
- whether Android's filesystem driver source/format can be reused or a minimal read-only parser is practical;
- whether XNU's existing UFS read path can safely service a second virtual block device after root discovery.

Then build host-side tests for a parser/extent-map prototype using a disposable test image. No GitHub Actions run is required for this investigation.

## Safety invariants

- No writes to GPT, boot, recovery, modem, persist, or userdata during this milestone.
- No `fastboot flash`.
- Hardware tests, when justified, use temporary `fastboot boot` only.
- Never describe the rootfs image as a bootable firmware until XNU mounts it and reaches userspace on UMI.
