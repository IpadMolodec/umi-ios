#!/usr/bin/env python3
"""Read-only OS export inventory, limited to two directory levels."""
import os
import stat
import sys
from pathlib import Path

root = Path("/root/ios16-export-test/OS-iofix-0087")
if root.is_symlink() or not root.is_dir():
    print(f"ABORT: expected a real directory: {root}", file=sys.stderr)
    raise SystemExit(2)

counts = {"dir": 0, "file": 0, "symlink": 0, "other": 0}
total_bytes = 0
errors = 0
shown = 0
limit = 260

def walk(directory, depth):
    global total_bytes, errors, shown
    try:
        entries = sorted(os.scandir(directory), key=lambda e: e.name)
    except OSError as exc:
        errors += 1
        print(f"SCAN_ERROR {Path(directory).relative_to(root)}: {exc}")
        return
    for entry in entries:
        try:
            st = entry.stat(follow_symlinks=False)
            mode = st.st_mode
            rel = str(Path(entry.path).relative_to(root))
            if stat.S_ISDIR(mode):
                kind = "dir"
                counts["dir"] += 1
            elif stat.S_ISREG(mode):
                kind = "file"
                counts["file"] += 1
                total_bytes += st.st_size
            elif stat.S_ISLNK(mode):
                kind = "symlink"
                counts["symlink"] += 1
                try:
                    target = os.readlink(entry.path)
                    resolved = (Path(entry.path).parent / target).resolve(strict=False)
                    state = "exists" if resolved.exists() else "BROKEN"
                    suffix = f" -> {target} [{state}]"
                except OSError as exc:
                    suffix = f" [link-error: {exc}]"
            else:
                kind = "other"
                counts["other"] += 1
                suffix = ""
            if kind != "symlink":
                suffix = ""
            if shown < limit:
                print(f"{kind:7} {st.st_size:12} {rel}{suffix}")
                shown += 1
            if kind == "dir" and depth < 2:
                walk(entry.path, depth + 1)
        except OSError as exc:
            errors += 1
            print(f"STAT_ERROR {entry.name}: {exc}")

print(f"ROOT: {root}")
walk(root, 0)
print("TOTALS (recursive through depth 2; deeper contents excluded):")
print(f"directories={counts['dir']} files={counts['file']} symlinks={counts['symlink']} other={counts['other']}")
print(f"regular_file_bytes={total_bytes} stat_errors={errors} entries_printed={min(shown, limit)}")
if shown >= limit:
    print("OUTPUT_LIMIT_REACHED")
print("Read-only metadata scan; file contents were not read and nothing was modified.")
