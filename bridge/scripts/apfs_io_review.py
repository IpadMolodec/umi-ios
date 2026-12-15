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
print("=== BUILD DIRECTORIES ===")
for p in sorted(ROOT.glob("build*")):
    if p.is_dir():
        print(p)
