#!/usr/bin/env python3
from pathlib import Path
import shutil

path = Path("/root/apfs-fuse/ApfsLib/ApfsDir.cpp")
src = path.read_text(encoding="utf-8")

replacements = [
("""\t\t\t\tm_vol.ReadBlocks(bdata, extent_paddr + blk_idx, cur_size >> m_blksize_sh, extent_crypto_id + blk_idx);""",
 """\t\t\t\tif (!m_vol.ReadBlocks(bdata, extent_paddr + blk_idx, cur_size >> m_blksize_sh, extent_crypto_id + blk_idx))
\t\t\t\t\treturn false;"""),
("""\t\t\t\tm_vol.ReadBlocks(m_tmp_blk.data(), extent_paddr + blk_idx, 1, extent_crypto_id + blk_idx);""",
 """\t\t\t\tif (!m_vol.ReadBlocks(m_tmp_blk.data(), extent_paddr + blk_idx, 1, extent_crypto_id + blk_idx))
\t\t\t\t\treturn false;"""),
("""\t\tReadFile(data.data(), xstm->xattr_obj_id, 0, data.size()); // Read must be multiple of 4K ...
\t\tdata.resize(xstm->dstream.size);""",
 """\t\tif (!ReadFile(data.data(), xstm->xattr_obj_id, 0, data.size())) {
\t\t\tdata.clear();
\t\t\treturn false;
\t\t}
\t\tdata.resize(xstm->dstream.size);""")
]

for old, new in replacements:
    count = src.count(old)
    if count != 1:
        raise SystemExit(f"ABORT: expected one exact anchor, found {count}: {old.strip()[:100]}")
    src = src.replace(old, new, 1)

backup = path.with_name(path.name + ".bridge-io-backup")
if backup.exists():
    raise SystemExit(f"ABORT: backup already exists: {backup}")
shutil.copy2(path, backup)
path.write_text(src, encoding="utf-8")

check = path.read_text(encoding="utf-8")
if check.count("if (!m_vol.ReadBlocks(") < 2 or "if (!ReadFile(data.data(), xstm->xattr_obj_id" not in check:
    shutil.copy2(backup, path)
    raise SystemExit("ABORT: post-write validation failed; original restored")

print("PATCHED: ReadFile now propagates full/partial block-read failures; GetAttribute propagates xattr ReadFile failure.")
print(f"BACKUP: {backup}")
