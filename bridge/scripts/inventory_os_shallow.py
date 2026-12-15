#!/usr/bin/env python3
"""Fast, read-only shallow inventory of the existing OS APFS export."""
import os
import stat
import sys
from pathlib import Path

root = Path("/root/ios16-export-test/OS-iofix-0087")
if root.is_symlink() or not root.is_dir():
    print(f"ABORT: expected a real directory: {root}", file=sys.stderr)
    raise SystemExit(2)

def kind(mode):
    if stat.S_ISDIR(mode): return "dir"
    if stat.S_ISREG(mode): return "file"
    if stat.S_ISLNK(mode): return "symlink"
    return "other"

total_dirs = total_files = total_symlinks = total_other = total_bytes = errors = 0
print(f"ROOT: {root}")
try:
    entries = sorted(os.scandir(root), key=lambda e: e.name)
except OSError as exc:
    print(f"SCAN ERROR: {exc}", file=sys.stderr)
    raise SystemExit(3)

print("TOP LEVEL:")
for entry in entries[:200]:
    try:
        st = entry.stat(follow_symlinks=False)
        k = kind(st.st_mode)
        if k == "dir": total_dirs += 1
        elif k == "file":
            total_files += 1
            total_bytes += st.st_size
        elif k == "symlink": total_symlinks += 1
        else: total_other += 1
        print(f"  {k:7} {st.st_size:12} {entry.name}")
    except OSError as exc:
        errors += 1
        print(f"  ERROR {entry.name}: {exc}")
if len(entries) > 200:
    print(f"  ... {len(entries)-200} more top-level entries omitted")

# Inspect one directory level only. This avoids a full recursive walk/read.
for entry in entries:
    try:
        if not entry.is_dir(follow_symlinks=False):
            continue
        with os.scandir(entry.path) as children:
            child_list = list(children)
        for child in child_list:
            try:
                st = child.stat(follow_symlinks=False)
                k = kind(st.st_mode)
                if k == "dir": total_dirs += 1
                elif k == "file":
                    total_files += 1
                    total_bytes += st.st_size
                elif k == "symlink": total_symlinks += 1
                else: total_other += 1
            except OSError:
                errors += 1
    except OSError:
        errors += 1

print("SHALLOW TOTALS (root + one child level; not recursive):")
print(f"directories={total_dirs} files={total_files} symlinks={total_symlinks} other={total_other}")
print(f"regular_file_bytes={total_bytes} stat_errors={errors}")
print("No file contents read; no files modified.")
