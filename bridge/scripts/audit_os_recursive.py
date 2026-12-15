#!/usr/bin/env python3
"""Bounded recursive metadata audit; summarizes symlink targets without flooding bridge output."""
import os, stat, sys
from pathlib import Path, PurePosixPath

ROOT = Path("/root/ios16-export-test/OS-iofix-0087")
MAX_ENTRIES = 500000
MAX_DEPTH = 60
MAX_MISSING_SAMPLES = 120

if ROOT.is_symlink() or not ROOT.is_dir():
    print("ABORT: export root missing or not a real directory", file=sys.stderr)
    raise SystemExit(2)

counts = {"dir": 0, "file": 0, "symlink": 0, "other": 0}
link_states = {"exists": 0, "missing": 0, "loop": 0, "error": 0}
missing_samples = []
bytes_total = 0
errors = 0
entries = 0
depth_limited = 0
entry_limited = False

def resolve_in_export(rel):
    pending = list(PurePosixPath(rel).parts)
    resolved = []
    hops = 0
    while pending:
        part = pending.pop(0)
        if part in ("", ".", "/"):
            continue
        if part == "..":
            if resolved:
                resolved.pop()
            continue
        candidate = ROOT.joinpath(*resolved, part)
        try:
            st = os.lstat(candidate)
        except OSError:
            return "missing"
        if stat.S_ISLNK(st.st_mode):
            hops += 1
            if hops > 40:
                return "loop"
            try:
                target = os.readlink(candidate)
            except OSError:
                return "error"
            if target.startswith("/"):
                resolved = []
            pending = list(PurePosixPath(target).parts) + pending
        else:
            resolved.append(part)
    return "exists"

def walk(directory, depth):
    global entries, errors, bytes_total, depth_limited, entry_limited
    if depth > MAX_DEPTH:
        depth_limited += 1
        return
    try:
        with os.scandir(directory) as it:
            for e in it:
                if entries >= MAX_ENTRIES:
                    entry_limited = True
                    return
                entries += 1
                try:
                    st = e.stat(follow_symlinks=False)
                    rel = str(Path(e.path).relative_to(ROOT))
                    mode = st.st_mode
                    if stat.S_ISDIR(mode):
                        counts["dir"] += 1
                        walk(Path(e.path), depth + 1)
                    elif stat.S_ISREG(mode):
                        counts["file"] += 1
                        bytes_total += st.st_size
                    elif stat.S_ISLNK(mode):
                        counts["symlink"] += 1
                        target = os.readlink(e.path)
                        candidate = target if target.startswith("/") else str(PurePosixPath(rel).parent / target)
                        state = resolve_in_export(candidate)
                        link_states[state] += 1
                        if state == "missing" and len(missing_samples) < MAX_MISSING_SAMPLES:
                            missing_samples.append((rel, target))
                    else:
                        counts["other"] += 1
                except OSError as exc:
                    errors += 1
                    if errors <= 30:
                        print("ENTRY_ERROR", e.name, repr(exc))
    except OSError as exc:
        errors += 1
        if errors <= 30:
            print("SCAN_ERROR", str(directory.relative_to(ROOT)), repr(exc))

walk(ROOT, 0)
print("RECURSIVE TOTALS:")
print(f"entries={entries} directories={counts['dir']} files={counts['file']} symlinks={counts['symlink']} other={counts['other']}")
print(f"regular_file_bytes={bytes_total} errors={errors} depth_limited={depth_limited} entry_limited={entry_limited}")
print("SYMLINK TARGET STATUS:")
for state, count in link_states.items():
    print(f"{state}={count}")
print(f"MISSING_SYMLINK_SAMPLES (up to {MAX_MISSING_SAMPLES}):")
for rel, target in missing_samples:
    print(f"missing {rel} -> {target}")
print("Read-only metadata audit; no file contents read and nothing modified.")
