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

Next research steps:

1. Prototype a host-side read-only UDP block server against a disposable test image. It must enforce strict image bounds and reject every write operation.
2. Define a bounded request/reply format with request IDs, offsets, short payloads, checksums, retries, and timeouts. UDP reliability must be implemented explicitly; do not assume one datagram always arrives.
3. Add a kernel-side client only after the host protocol tests pass. It must use bounded buffers, serialize requests, validate response IDs/offsets/checksums, and fail closed on timeout or malformed data.
4. Test USB link, ARP, and a small read-only block image before attempting HFS+ root mount.

Do not claim network-root support until an end-to-end mount test succeeds.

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
