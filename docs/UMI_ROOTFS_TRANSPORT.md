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

### D. USB/network-backed root (new candidate)

The repository already contains a CDC-ECM USB Ethernet implementation in patches `0075-sweet-usb-ecm.patch` and `0076-sweet-usb-rx-mbuf.patch`, plus `tools/sweet-usbnet.sh` for configuring the host interface at `192.168.7.1`. The phone-side MAC and host-side MAC are defined in the driver. This is more concrete than a hypothetical network transport: the USB network interface and host setup script already exist.

However, the current host script only receives UDP kernel logs on port 5140. It does not serve rootfs blocks. No evidence yet shows that the phone configures an IP address, has a usable route/socket before root mount, or can synchronously fetch root blocks during early root-device discovery. A network-backed BSD block device would need a reliable request/reply protocol, timeouts, retransmission, cache strategy, and a boot-order solution. It must not depend on userspace that cannot start until after the root filesystem is mounted.

This is now the preferred next research target over parsing encrypted userdata, but it is still unproven. Source inspection establishes several useful facts:

- `sweet_usb_probe()` is called from the existing `sweet_ufs.c` bring-up path after the key and touch initializers. With `sweetusb=2`, it starts the DWC3 gadget rather than merely reading controller state.
- The ECM patch creates `ue0`, assigns `192.168.7.2/24`, plumbs IPv4, and uses kernel socket KPI calls (`sock_socket`, `sock_ioctl`, `sock_send`). So this is not dependent on a userspace network daemon for basic interface setup.
- The live-log thread also uses a kernel UDP socket and sends to `192.168.7.1:5140`. This proves the codebase already has an example of kernel-originated network traffic over the gadget.
- The host script configures `192.168.7.1/24` and listens for logs. It does not currently serve storage data.

### Boot-order result: network stack is ready before root selection

The XNU source version used by this project is `xnu-8796.141.3` (the `xnu/README.md` build configuration selects macOS 13.5 / xnu-8796). In that source's `bsd/kern/bsd_init.c`, `bsd_init()` initializes `nwk_wq`, DLIL, protocol KPI, sockets and domains, then calls `net_init_run()`. Only afterwards does it enter the root-mount loop and call `setconf()`. `setconf()` calls `IOFindBSDRoot()`.

The UMI patch chain adds `sweet_usb_probe()` to the `sweet_ufs_init()` path reached from `IOFindBSDRoot()` when `rd=ufsroot0` is selected. Therefore the USB gadget and `ue0` are initialized after the core BSD networking stack is up but before `vfs_mountroot()` attempts to mount HFS+. This removes the previously suspected fundamental boot-order blocker.

The XNU `bsd/sys/kpi_socket.h` for the same source version declares kernel `sock_socket`, `sock_bind`, `sock_receive`, and `sock_send` APIs. The existing ECM driver already uses `sock_socket` and `sock_send` for its UDP log stream. A kernel-side block client can therefore be investigated without relying on a userspace daemon on the phone.

Remaining caveat: `net_init_run()` runs before the USB interface is attached. The ECM driver later attaches `ue0`, configures `192.168.7.2/24`, and posts link-up when the host selects the ECM data alternate setting. We still need to verify that this late interface attach plus static host address is sufficient for ARP and kernel socket traffic before root mount on actual hardware. Source ordering makes it plausible, not proven.

### Experimental host protocol and XNU client

The host prototype and an initial XNU root-device patch have now been added:

- `tools/umi_udp_block_server.py`: explicitly selected image, opened with `rb`; source-IP allowlist; regular-file-only input; READ bounds; WRITE always rejected.
- `tests/test_umi_udp_block_server.py`: in-memory protocol cases plus a loopback UDP test using a temporary image file.
- `docs/UMI_UDP_BLOCK_PROTOCOL.md`: v1 wire format, including INFO (8-byte image-size query), READ, checksums and retry rules.
- `xnu/patches/0084-umi-netroot.patch`: experimental `netroot0` BSD block device. It requests image size, exposes 512-byte sectors, serializes reads, splits them into 1024-byte datagrams, validates peer/header/request ID/offset/length/CRC, retries with bounded non-blocking receive, and rejects writes.

The client calls `sweet_usb_probe()` and therefore requires the USB gadget mode selected by boot argument `sweetusb=2`. Host endpoint is `192.168.7.1:7777`; phone endpoint is `192.168.7.2`.

The initial XNU run #22 exposed a patch-order/context issue: the build script skipped 0084 because its `bsd/conf/files` hunk assumed `sweet_ufs.c` was directly adjacent to `mem.c`, while earlier UMI patches insert other device entries there. Patch 0084 has been corrected to anchor on the `sweet_ufs.c` entry only. The same run skipped the draft 0085 patch because the existing SWEET root-auth handling from patch 0029 already changes that code path; 0085 has therefore been removed as redundant. XNU run #24 is now testing the corrected 0084 patch. No USB link, ARP/UDP, root mount, or device boot has been verified. The committed host unittest suite previously passed 12 tests, including INFO, READ, bounds, WRITE rejection, malformed packets, duplicate requests, CRC, non-regular-path rejection and a real loopback UDP file-server exchange; the host helper also passed `sh -n`.

Next validation steps:

1. Confirm corrected patch 0084 applies cleanly after USB patches 0072-0081 and UMI patches 0082-0083, then compile the XNU target and resolve compiler/API mismatches.
2. Verify the existing SWEET root-auth exception in patch 0029 remains the only root-auth behavior change; do not add a second bypass patch.
3. Run the host protocol tests locally and shell syntax checks.
4. On hardware, verify ECM link, ARP and INFO/READ against a tiny disposable image before trying the 16 GiB root image.
5. Confirm the HFSX journal is clean, then attempt the read-only HFS+ root mount. Root-auth bypass must be explicitly enabled for this development-only HFS root.

Do not claim network-root support until an end-to-end mount test succeeds.

## Immediate next milestone

Validate the experimental network-root patch before any device boot attempt:

1. Apply-check patch 0084 against the exact XNU source after the complete existing patch stack, including USB patches 0072-0081 and UMI board/touch patches 0082-umi-board and 0083-umi-touch.
2. Review and compile the new BSD block driver against XNU 8796.141.3.
3. Run the committed host unittest suite and shell syntax-check the host helper.
4. Only after a successful build, test USB ECM link and INFO/READ using a tiny disposable image.
5. Attempt a root mount only after those checks pass.

No GitHub Actions run, device boot, or storage modification has been performed for this milestone. The encrypted-userdata parser remains deferred; it is not required by the USB network-root design.

## Safety invariants

- No writes to GPT, boot, recovery, modem, persist, or userdata during this milestone.
- No `fastboot flash`.
- Hardware tests, when justified, use temporary `fastboot boot` only.
- Never describe the rootfs image as a bootable firmware until XNU mounts it and reaches userspace on UMI.

### HFS root mount and root-auth audit (2026-12-15)

The XNU 8796.141.3 source audit corrected an earlier assumption about root mount flags:

- `vfs_rootmountalloc_internal()` initializes every root mount with `MNT_RDONLY | MNT_ROOTFS` before calling the filesystem's mount operation.
- Therefore HFS `hfs_mountfs()` sees `ronly == true` for the initial root mount. The network block device's read-only policy is consistent with the VFS root-mount default; no separate `MNT_RDONLY` patch is needed for this path.
- HFS still enters journal initialization for a journaled root volume because `hfs_early_journal_init()` only takes its read-only/clean-journal early exit when the mount is *not* `MNT_ROOTFS`. The current image is nevertheless formatted by the pinned `fstool 0.6.1` writer with an explicit clean journal stub: its JournalInfoBlock points to an in-volume journal, and the fresh journal header has `start == end == 512`. XNU `journal_open()` calls `replay_journal()`, which returns without writes when those pointers are equal. The network device reports 512-byte logical/physical sectors, matching the fresh journal header, so the journal block-size rewrite path should not be entered. This makes the current clean image compatible with read-only journal open in source-level analysis, but the actual mount remains untested.
- In unmodified non-macOS XNU, `require_rootauth = TRUE` and a failed `VNOP_IOCTL(rootvnode, FSIOC_KERNEL_ROOTAUTH, ...)` causes a panic.
- The existing SWEET-specific branch from patch 0029 already handles an authentication error by printing that the root is unsealed and continuing. The UMI build defines `ARM64_BOARD_CONFIG_SWEET`, so this existing development behavior also applies to UMI.
- This is a broad SWEET-build exception, not a production-safe sealed-root path. The attempted narrower 0085 follow-on patch did not apply against the actual patched source and was removed as redundant; `umi-dev-rootauth=1` is not required by the current source.

This source audit does not prove a successful HFS mount or boot. No kernel compilation, device boot, or storage write was performed.

 
### USB ECM startup race (2026-12-15)

- The `netroot0` initialization starts the USB gadget and immediately issues the first UDP `INFO` request. The host may still be enumerating CDC-ECM, selecting data alternate setting 1, configuring `192.168.7.1/24`, or starting the read-only image server.
- Patch `0084` now uses 15 bounded attempts instead of 5. Each response window remains 2 seconds, so the no-response path can wait up to roughly 30 seconds before returning `ETIMEDOUT`. Immediate send errors still use the existing bounded retry delay.
- This mitigates the startup race but does not prove that the interface is ready. Hardware validation must confirm that `sweet_usb_probe()` starts the gadget early enough and that the host reaches ECM link-up before the retry window expires.
- No image, userdata, or device storage is changed by this source-only adjustment.
