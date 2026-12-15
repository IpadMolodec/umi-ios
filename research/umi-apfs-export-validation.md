# UMI iOS 16 APFS export validation

Date: 2026-12-15

## Host-side test

The user tested the locally built `apfs-fuse` tools inside Termux's Debian
proot on the Xiaomi Mi 10. The APFS image aliases point to locally extracted
iPhone10,3 iOS 16.7.16 (20H392) IPSW components; no firmware images are stored
in this repository.

The small AppOS image was identified by `file` as APFS. `apfsutil` reported
one volume named `AppCryptex`, case-sensitive, with 5,095,424 bytes consumed.

The exporter source defines `ROOT_DIR_INO_NUM = 2`. Its CLI is:

```sh
./apfs-export image root_inode output_dir
```

The first invocation failed because the output directory already existed.
After removing that empty directory, the export succeeded:

```text
Exporting inode 0x2 to /root/ios16-export-test/AppOS

Export finished
Directories: 164
Files:       884
Skipped:     0
```

The resulting directory occupied approximately 11 MB. A shallow listing
contained expected AppOS paths such as `usr/libexec` and
`System/Library`, including Safari-related components.

## What this establishes

- The locally built `apfs-export` can open this AppOS APFS image.
- Inode 2 is accepted as the volume root for this image.
- The exporter completed its traversal without reporting skipped entries.
- It produced a non-empty directory tree.

## What remains unverified

This small-image test does **not** establish that:

- symbolic links, hard links, ownership, permissions, extended attributes,
  resource forks, sparse files, or special files are faithfully preserved;
- every exported file's contents match the APFS source;
- the exporter handles the much larger OS and SystemOS images correctly;
- the combined HFS+ root image is bootable.

Do not start full OS/SystemOS exports until the AppOS tree has been checked for
symlink targets, file types, permissions, and exporter implementation details.
The user's next local checks are:

```sh
R=~/ios16-export-test/AppOS
find "$R" -type l | wc -l
find -L "$R" -type l | head -30
find "$R" -type f -exec file {} + | head -40
stat -c '%A %a %U:%G %n' "$R" "$R/usr" "$R/usr/libexec"/* | head -30
```

The APFS exporter source is a separate local checkout at
`~/apfs-fuse`; it is not vendored in this repository. No DMGs, rootfs images,
device dumps, or other Apple firmware files belong in git.


## Read-only export auditor

Added `tools/audit-apfs-export.py` to make the next local inspection repeatable.
It reports directory/file/symlink/special-file counts, broken links, zero-length
files, observed modes and UID/GID distributions, and files whose observed link
count is greater than one.

Run it against the already-exported small image:

```sh
python3 tools/audit-apfs-export.py ~/ios16-export-test/AppOS
```

Use `--strict` to return a nonzero status if broken symlinks or special files
are found:

```sh
python3 tools/audit-apfs-export.py ~/ios16-export-test/AppOS --strict
```

The report is structural only. In particular, link counts and ownership as
seen inside proot may not prove that APFS hard-link relationships or original
numeric owners were preserved. Do not interpret a clean report as proof of
byte-for-byte fidelity.
