#!/usr/bin/env python3
"""Read-only cross-volume symlink audit for the OS, SystemOS and AppOS exports."""
import os
import stat
from pathlib import Path, PurePosixPath

OS = Path("/root/ios16-export-test/OS-iofix-0087")
SYSTEM = Path("/root/ios16-export-test/SystemOS-iofix-0082")
APP = Path("/root/ios16-export-test/AppOS-iofix-0076")
LIMIT = 100

for root in (OS, SYSTEM, APP):
    if root.is_symlink() or not root.is_dir():
        print(f"ABORT: expected existing real export directory: {root}")
        raise SystemExit(2)

def normalize(parts):
    out = []
    for part in parts:
        if part in ("", ".", "/"):
            continue
        if part == "..":
            if out:
                out.pop()
        else:
            out.append(part)
    return out

def target_parts(rel, target):
    raw = PurePosixPath(target).parts
    if target.startswith("/"):
        return normalize(raw)
    return normalize(PurePosixPath(rel).parent.parts + raw)

def exists_without_following_final(path):
    return os.path.lexists(path)

def classify(parts):
    # Cryptex mount aliases used by this OS export.
    for marker, root, label in (
        (("System", "Cryptexes", "OS"), SYSTEM, "SystemOS"),
        (("System", "Cryptexes", "App"), APP, "AppOS"),
        (("private", "preboot", "Cryptexes", "OS"), SYSTEM, "SystemOS"),
        (("private", "preboot", "Cryptexes", "App"), APP, "AppOS"),
    ):
        n = len(marker)
        for i in range(len(parts) - n + 1):
            if tuple(parts[i:i+n]) == marker:
                candidate = root.joinpath(*parts[i+n:])
                if exists_without_following_final(candidate):
                    return label, str(candidate.relative_to(root))
    # Some OS-root absolute links may resolve only in a Cryptex root.
    if parts and parts[0] == "System":
        rel = parts[1:]
        for root, label in ((SYSTEM, "SystemOS"), (APP, "AppOS")):
            candidate = root.joinpath(*rel)
            if exists_without_following_final(candidate):
                return label, str(candidate.relative_to(root))
    return "unresolved", ""

counts = {"OS": 0, "SystemOS": 0, "AppOS": 0, "unresolved": 0}
samples = {key: [] for key in counts}
scanned = 0
for base, dirs, files in os.walk(OS, topdown=True, followlinks=False):
    for name in list(dirs) + files:
        p = Path(base) / name
        try:
            if not stat.S_ISLNK(os.lstat(p).st_mode):
                continue
            scanned += 1
            rel = str(p.relative_to(OS))
            target = os.readlink(p)
            parts = target_parts(rel, target)
            # First check the exported OS tree exactly as it stands.
            os_candidate = OS.joinpath(*parts)
            if exists_without_following_final(os_candidate):
                bucket, mapped = "OS", str(os_candidate.relative_to(OS))
            else:
                bucket, mapped = classify(parts)
            counts[bucket] += 1
            if len(samples[bucket]) < LIMIT:
                samples[bucket].append((rel, target, mapped))
        except OSError as exc:
            counts["unresolved"] += 1
            if len(samples["unresolved"]) < LIMIT:
                samples["unresolved"].append((str(p.relative_to(OS)), f"ERROR: {exc}", ""))

print("CROSS-VOLUME SYMLINK AUDIT")
print(f"os_symlinks_scanned={scanned}")
for key, value in counts.items():
    print(f"{key}={value}")
for key in ("SystemOS", "AppOS", "unresolved"):
    print(f"SAMPLES_{key} (up to {LIMIT}):")
    for rel, target, mapped in samples[key]:
        suffix = f" => {key}:{mapped}" if mapped else ""
        print(f"{rel} -> {target}{suffix}")
print("Read-only metadata check; no file contents read and nothing modified.")
