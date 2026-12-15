#!/usr/bin/env python3
"""Read-only structural audit for a directory produced by apfs-export.

Usage:
  python3 tools/audit-apfs-export.py EXPORT_DIR
  python3 tools/audit-apfs-export.py EXPORT_DIR --strict

This checks the exported tree as it exists on the host. It cannot prove that
file contents or APFS metadata match the source image.
"""
import argparse
import os
import stat
import sys
from collections import Counter
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--strict", action="store_true",
                        help="return failure for broken symlinks or special files")
    args = parser.parse_args()

    root = args.root
    if not root.is_dir():
        parser.error(f"not a directory: {root}")

    counts = Counter()
    total_bytes = 0
    zero_files = []
    broken_links = []
    special_files = []
    hardlink_files = []
    mode_counts = Counter()
    uid_counts = Counter()
    gid_counts = Counter()

    for base, dirs, files in os.walk(root, topdown=True, followlinks=False):
        # os.walk lists symlinked directories in dirs; classify them without
        # descending into them.
        for name in list(dirs):
            path = Path(base) / name
            st = path.lstat()
            if stat.S_ISLNK(st.st_mode):
                counts["symlinks"] += 1
                if not path.exists():
                    broken_links.append(str(path.relative_to(root)))
                dirs.remove(name)
            elif stat.S_ISDIR(st.st_mode):
                counts["directories"] += 1
                mode_counts[stat.S_IMODE(st.st_mode)] += 1
                uid_counts[st.st_uid] += 1
                gid_counts[st.st_gid] += 1
            else:
                counts["special"] += 1
                special_files.append(str(path.relative_to(root)))

        for name in files:
            path = Path(base) / name
            st = path.lstat()
            if stat.S_ISLNK(st.st_mode):
                counts["symlinks"] += 1
                if not path.exists():
                    broken_links.append(str(path.relative_to(root)))
            elif stat.S_ISREG(st.st_mode):
                counts["files"] += 1
                total_bytes += st.st_size
                mode_counts[stat.S_IMODE(st.st_mode)] += 1
                uid_counts[st.st_uid] += 1
                gid_counts[st.st_gid] += 1
                if st.st_size == 0:
                    zero_files.append(str(path.relative_to(root)))
                if st.st_nlink > 1:
                    hardlink_files.append((str(path.relative_to(root)), st.st_nlink))
            else:
                counts["special"] += 1
                special_files.append(str(path.relative_to(root)))

    print(f"Root: {root.resolve()}")
    print(f"Directories: {counts['directories']}")
    print(f"Regular files: {counts['files']}")
    print(f"Symlinks: {counts['symlinks']}")
    print(f"Special files: {counts['special']}")
    print(f"Regular-file bytes: {total_bytes}")
    print(f"Zero-length regular files: {len(zero_files)}")
    print(f"Files with link count > 1: {len(hardlink_files)}")
    print("Most common modes:")
    for mode, count in mode_counts.most_common(12):
        print(f"  {mode:04o}: {count}")
    print("Observed UIDs:", ", ".join(f"{uid}({n})" for uid, n in uid_counts.most_common(12)) or "none")
    print("Observed GIDs:", ", ".join(f"{gid}({n})" for gid, n in gid_counts.most_common(12)) or "none")

    for label, entries in (("Broken symlinks", broken_links),
                           ("Special files", special_files),
                           ("Zero-length files", zero_files)):
        print(f"{label}: {len(entries)}")
        for entry in entries[:20]:
            print(f"  {entry}")
        if len(entries) > 20:
            print(f"  ... {len(entries) - 20} more")

    if args.strict and (broken_links or special_files):
        print("STRICT: structural issues found", file=sys.stderr)
        return 1
    print("Audit complete. This is a structural report, not a source-integrity check.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
