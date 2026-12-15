#!/usr/bin/env python3
"""Export the iOS OS APFS volume to a fresh, fixed local directory."""
from pathlib import Path
import subprocess
import sys

image = Path("/root/ios16-images/OS.dmg")
output = Path("/root/ios16-export-test/OS-iofix-0085")
exporter = Path("/root/apfs-fuse/build/apfs-export")

if not image.is_file() or image.stat().st_size == 0:
    print(f"ABORT: source image missing, empty, or not regular: {image}", file=sys.stderr)
    raise SystemExit(2)
if not exporter.is_file():
    print(f"ABORT: exporter missing: {exporter}", file=sys.stderr)
    raise SystemExit(3)
if output.exists() or output.is_symlink():
    print(f"ABORT: destination already exists; refusing to overwrite: {output}", file=sys.stderr)
    raise SystemExit(4)

print(f"Source: {image} ({image.stat().st_size} bytes)")
print("Root inode: 2")
print(f"Destination: {output}")
p = subprocess.run(
    [str(exporter), str(image), "2", str(output)],
    text=True, capture_output=True, timeout=240, check=False,
)
sys.stdout.write(p.stdout)
sys.stderr.write(p.stderr)
if p.returncode != 0:
    print(f"EXPORT FAILED: exit {p.returncode}", file=sys.stderr)
    raise SystemExit(p.returncode)
if not output.is_dir():
    print("EXPORT FAILED: destination directory was not created", file=sys.stderr)
    raise SystemExit(5)
print("EXPORT CHECK: destination directory exists.")
