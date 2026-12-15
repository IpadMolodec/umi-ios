#!/usr/bin/env python3
"""Export the SystemOS APFS cryptex to a fresh, fixed local directory."""
from pathlib import Path
import subprocess
import sys

image = Path("/root/ios16-images/SystemOS.dmg")
output = Path("/root/ios16-export-test/SystemOS-iofix-0082")
exporter = Path("/root/apfs-fuse/build/apfs-export")

if not image.is_file():
    print(f"ABORT: source image missing or not a regular file: {image}", file=sys.stderr)
    raise SystemExit(2)
if image.stat().st_size == 0:
    print(f"ABORT: source image is empty: {image}", file=sys.stderr)
    raise SystemExit(3)
if not exporter.is_file():
    print(f"ABORT: exporter missing: {exporter}", file=sys.stderr)
    raise SystemExit(4)
if output.exists() or output.is_symlink():
    print(f"ABORT: destination already exists; refusing to overwrite: {output}", file=sys.stderr)
    raise SystemExit(5)

print(f"Source: {image} ({image.stat().st_size} bytes)")
print("Root inode: 2")
print(f"Destination: {output}")
p = subprocess.run(
    [str(exporter), str(image), "2", str(output)],
    text=True, capture_output=True, timeout=110, check=False,
)
sys.stdout.write(p.stdout)
sys.stderr.write(p.stderr)
if p.returncode != 0:
    print(f"EXPORT FAILED: exit {p.returncode}", file=sys.stderr)
    raise SystemExit(p.returncode)
if not output.is_dir():
    print("EXPORT FAILED: destination directory was not created", file=sys.stderr)
    raise SystemExit(6)
print("EXPORT CHECK: destination directory exists.")
