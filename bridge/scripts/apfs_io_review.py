#!/usr/bin/env python3
from pathlib import Path
import subprocess

ROOT = Path("/root/apfs-fuse")
FILES = {
    "DiskImageFile.cpp": [("bool DiskImageFile::Read", 180)],
    "DeviceDMG.cpp": [("bool DeviceDMG::Open", 150), ("bool DeviceDMG::Read", 230), ("bool DeviceDMG::ProcessHeaderXML", 400), ("bool DeviceDMG::ProcessMish", 0)],
    "DeviceSparseImage.cpp": [("bool DeviceSparseImage::Open", 80), ("bool DeviceSparseImage::Read", 160)],
}
def run(*args):
    p = subprocess.run(args, cwd=ROOT, text=True, capture_output=True)
    return p.stdout + p.stderr
print("=== STATUS ===")
print(run("git", "status", "--short", "--branch"))
print("=== DIFF CHECK ===")
print(run("git", "diff", "--check"))
print("=== DIFF STAT ===")
print(run("git", "diff", "--stat"))
for name, anchors in FILES.items():
    path = ROOT / "ApfsLib" / name
    if not path.exists():
        continue
    lines = path.read_text(errors="replace").splitlines()
    print(f"=== {name} ({len(lines)} lines) ===")
    for anchor, before in anchors:
        matches = [i for i, line in enumerate(lines) if anchor in line]
        if not matches:
            continue
        i = matches[0]
        start = max(0, i - 4)
        end = min(len(lines), i + before)
        print(f"--- {anchor} @ {i+1} ---")
        for n in range(start, end):
            print(f"{n+1}: {lines[n]}")
for name in ("DeviceDMG.h", "DeviceSparseImage.h"):
    path = ROOT / "ApfsLib" / name
    if path.exists():
        print(f"=== {name} ===")
        for n, line in enumerate(path.read_text(errors="replace").splitlines(), 1):
            print(f"{n}: {line}")
print("=== SOURCE HEADERS ===")
for name in ("DeviceDMG.cpp", "DeviceSparseImage.cpp"):
    path = ROOT / "ApfsLib" / name
    lines = path.read_text(errors="replace").splitlines()
    print(f"--- {name}: first 90 lines ---")
    for n, line in enumerate(lines[:90], 1):
        print(f"{n}: {line}")
print("=== CURRENT PATCH DIFF ===")
print(run("git", "-C", str(ROOT), "diff", "--", "ApfsLib/DiskImageFile.cpp", "ApfsLib/DiskImageFile.h", "ApfsLib/DeviceDMG.cpp", "ApfsLib/DeviceSparseImage.cpp"))
for name, ranges in {
    "DeviceDMG.cpp": [(90, 245), (245, 410)],
    "DeviceSparseImage.cpp": [(1, 190)],
    "DiskImageFile.cpp": [(150, 285)],
    "DiskImageFile.h": [(1, 100)],
}.items():
    lines = (ROOT / "ApfsLib" / name).read_text(errors="replace").splitlines()
    for first, last in ranges:
        print(f"=== {name}:{first}-{last} ===")
        for n in range(first - 1, min(last, len(lines))):
            print(f"{n+1}: {lines[n]}")
print("=== BUILD DIRECTORIES ===")
for p in sorted(ROOT.glob("build*")):
    if p.is_dir():
        print(p)
