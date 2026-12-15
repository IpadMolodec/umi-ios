#!/usr/bin/env python3
from pathlib import Path
import sys

source = Path("/root/apfs-fuse/ApfsLib/DiskImageFile.cpp")
if not source.is_file():
    print(f"missing source: {source}")
    sys.exit(2)

text = source.read_text(encoding="utf-8")
start = "\\t}\\nbool DiskImageFile::Read(uint64_t off, void *data, size_t size)\\n"
fixed_start = "\\t}\\n\\n\\treturn true;\\n}\\n\\nbool DiskImageFile::Read(uint64_t off, void *data, size_t size)\\n"
tail = "\\nrd_len;\\n\\t\\t}\\n\\t}\\n}\\n"

if text.count(start) != 1:
    print("ABORT: expected exactly one CheckSetupEncryption/Read boundary; file unchanged")
    sys.exit(3)
if text.count(tail) != 1:
    print("ABORT: expected exactly one orphaned legacy tail; file unchanged")
    sys.exit(4)

backup = source.with_suffix(source.suffix + ".bridge-backup")
if backup.exists():
    print(f"ABORT: backup already exists: {backup}; file unchanged")
    sys.exit(5)

backup.write_text(text, encoding="utf-8")
text = text.replace(start, fixed_start, 1)
text = text.replace(tail, "\\n", 1)
source.write_text(text, encoding="utf-8")

check = source.read_text(encoding="utf-8")
if "rd_len;" in check or check.count("bool DiskImageFile::Read(") != 1:
    print("ERROR: post-patch validation failed; backup preserved")
    sys.exit(6)

print("PATCHED: restored CheckSetupEncryption return/closing brace and removed only the orphaned legacy tail.")
print(f"BACKUP: {backup}")
