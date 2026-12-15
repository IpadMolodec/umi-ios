#!/usr/bin/env python3
"""Bounded recursive metadata audit with export-root-aware symlink resolution."""
import os, stat, sys
from pathlib import Path, PurePosixPath

ROOT = Path("/root/ios16-export-test/OS-iofix-0087")
MAX_ENTRIES = 100000
MAX_DEPTH = 40
if ROOT.is_symlink() or not ROOT.is_dir():
    print("ABORT: export root missing or not a real directory", file=sys.stderr)
    raise SystemExit(2)

counts = {"dir":0,"file":0,"symlink":0,"other":0}
bytes_total = 0
errors = 0
entries = 0
links = []

def resolve_in_export(rel):
    # Resolve symlink semantics as if ROOT were the filesystem root.
    pending = list(PurePosixPath(rel).parts)
    resolved = []
    hops = 0
    while pending:
        part = pending.pop(0)
        if part in ("", ".", "/"):
            continue
        if part == "..":
            if resolved: resolved.pop()
            continue
        candidate = ROOT.joinpath(*resolved, part)
        try:
            st = os.lstat(candidate)
        except OSError:
            return False, "missing"
        if stat.S_ISLNK(st.st_mode):
            hops += 1
            if hops > 40: return False, "loop"
            target = os.readlink(candidate)
            if target.startswith("/"):
                resolved = []
                pending = list(PurePosixPath(target).parts) + pending
            else:
                pending = list(PurePosixPath(target).parts) + pending
        else:
            resolved.append(part)
    return True, "exists"

def walk(directory, depth):
    global entries, errors, bytes_total
    if depth > MAX_DEPTH:
        print("DEPTH_LIMIT", directory.relative_to(ROOT))
        return
    try:
        with os.scandir(directory) as it:
            names = sorted(list(it), key=lambda e:e.name)
    except OSError as exc:
        errors += 1
        print("SCAN_ERROR", directory.relative_to(ROOT), repr(exc))
        return
    for e in names:
        if entries >= MAX_ENTRIES:
            return
        entries += 1
        try:
            st = e.stat(follow_symlinks=False)
            rel = str(Path(e.path).relative_to(ROOT))
            mode = st.st_mode
            if stat.S_ISDIR(mode):
                counts["dir"] += 1
                walk(Path(e.path), depth+1)
            elif stat.S_ISREG(mode):
                counts["file"] += 1
                bytes_total += st.st_size
            elif stat.S_ISLNK(mode):
                counts["symlink"] += 1
                target = os.readlink(e.path)
                ok, state = resolve_in_export(str(PurePosixPath(rel).parent / target) if not target.startswith("/") else target)
                links.append((rel,target,state))
            else:
                counts["other"] += 1
        except OSError as exc:
            errors += 1
            print("ENTRY_ERROR", e.name, repr(exc))

walk(ROOT, 0)
print("SYMLINK AUDIT (absolute targets interpreted inside export root):")
for rel,target,state in links:
    print(f"{state:7} {rel} -> {target}")
print("RECURSIVE TOTALS:")
print(f"entries={entries} directories={counts['dir']} files={counts['file']} symlinks={counts['symlink']} other={counts['other']}")
print(f"regular_file_bytes={bytes_total} errors={errors}")
if entries >= MAX_ENTRIES: print("ENTRY_LIMIT_REACHED")
print("Read-only metadata audit; no file contents read and nothing modified.")
