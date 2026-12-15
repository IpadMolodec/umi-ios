#!/usr/bin/env python3
"""Read-only inspection of the two historical libstdc++ symlink paths."""
import os
import stat
from pathlib import Path

root = Path("/root/ios16-export-test/SystemOS-iofix-0082")
paths = [
    root / "usr/lib/libstdc++.6.dylib",
    root / "usr/lib/libstdc++.dylib",
]
if not root.is_dir():
    raise SystemExit(f"Missing SystemOS export: {root}")
for path in paths:
    rel = path.relative_to(root)
    print(f"PATH: {rel}")
    try:
        st = path.lstat()
    except FileNotFoundError:
        print("  STATE: MISSING")
        continue
    print(f"  MODE: {stat.filemode(st.st_mode)}")
    print(f"  INODE: {st.st_ino}")
    if stat.S_ISLNK(st.st_mode):
        target = os.readlink(path)
        print(f"  TYPE: SYMLINK")
        print(f"  TARGET: {target!r}")
        print(f"  TARGET_EXISTS: {path.exists()}")
    elif stat.S_ISREG(st.st_mode):
        print(f"  TYPE: REGULAR_FILE")
        print(f"  SIZE: {st.st_size}")
    elif stat.S_ISDIR(st.st_mode):
        print("  TYPE: DIRECTORY")
    else:
        print("  TYPE: OTHER")
print("Nearby libstdc++ entries:")
libdir = root / "usr/lib"
if libdir.is_dir():
    for p in sorted(libdir.glob("*libstdc++*")):
        try:
            st = p.lstat()
            kind = "SYMLINK" if stat.S_ISLNK(st.st_mode) else "REGULAR" if stat.S_ISREG(st.st_mode) else "OTHER"
            target = f" -> {os.readlink(p)}" if stat.S_ISLNK(st.st_mode) else ""
            print(f"  {p.name}: {kind}{target}")
        except OSError as exc:
            print(f"  {p.name}: ERROR {exc}")
