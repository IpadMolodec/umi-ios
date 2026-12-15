#!/usr/bin/env python3
"""Read-only validation of an extracted iOS 16 rootfs.

Usage:
  python3 tools/check-ios-rootfs.py ROOTFS
  python3 tools/check-ios-rootfs.py ROOTFS --strict

The script does not mount, modify, or repair the image. Mount the HFS+ image
read-only first, then pass its mount point. Exit status is nonzero when
required boot files are missing; --strict also fails on broken symlinks.
"""
import argparse
import os
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path


REQUIRED = (
    "sbin/launchd",
    "usr/lib/dyld",
    "System/Library/CoreServices/SpringBoard.app/SpringBoard",
    "private/var/keybags/systembag.kb",
)
PLISTS = (
    "System/Library/CoreServices/SystemVersion.plist",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rootfs", type=Path)
    parser.add_argument("--strict", action="store_true",
                        help="also fail if any symlink is broken")
    args = parser.parse_args()

    root = args.rootfs.resolve()
    if not root.is_dir():
        parser.error(f"not a directory: {args.rootfs}")

    failures = 0
    warnings = 0

    def check(label, ok, detail=""):
        nonlocal failures
        state = "OK" if ok else "MISSING"
        print(f"[{state}] {label}" + (f": {detail}" if detail else ""))
        if not ok:
            failures += 1

    print(f"Rootfs: {root}")
    for rel in REQUIRED:
        p = root / rel
        check(rel, p.exists() and p.is_file())

    # UIKit's executable is commonly stored in the dyld shared cache,
    # even when the framework bundle contains only metadata/resources.
    uikit_info = root / "System/Library/Frameworks/UIKit.framework/Info.plist"
    try:
        with uikit_info.open("rb") as stream:
            uikit_meta = plistlib.load(stream)
        uikit_exec = uikit_meta.get("CFBundleExecutable")
        check("UIKit framework bundle metadata",
              isinstance(uikit_meta, dict) and uikit_exec == "UIKit",
              f"CFBundleExecutable={uikit_exec!r}")
    except Exception as exc:
        check("UIKit framework bundle metadata", False, str(exc))

    cache_main = (root / "System/Library/Caches/com.apple.dyld/"
                  "dyld_shared_cache_arm64")
    ipsw = shutil.which("ipsw")
    if ipsw and cache_main.is_file():
        try:
            result = subprocess.run(
                [ipsw, "dyld", "info", "--dylibs", str(cache_main)],
                check=True, capture_output=True, text=True, timeout=180)
            uikit_path = "/System/Library/Frameworks/UIKit.framework/UIKit"
            found = any(line.rstrip().endswith(uikit_path)
                        for line in result.stdout.splitlines())
            check("UIKit executable in dyld shared cache", found, uikit_path)
        except Exception as exc:
            check("UIKit executable in dyld shared cache", False, str(exc))
    else:
        warnings += 1
        print("[WARN] UIKit cache membership not rechecked: "
              "ipsw or the main dyld cache file is unavailable")

    for rel in PLISTS:
        p = root / rel
        if not p.is_file():
            check(rel, False)
            continue
        try:
            with p.open("rb") as stream:
                value = plistlib.load(stream)
            if rel.endswith("launchd.plist"):
                jobs = value.get("LaunchDaemons", {})
                check(rel, isinstance(jobs, dict),
                      f"{len(jobs)} launchd daemon entries")
            else:
                check(rel, isinstance(value, dict))
        except Exception as exc:
            check(rel, False, f"invalid plist: {exc}")

    for rel in ("System/Cryptexes/OS", "System/Cryptexes/App",
                "private/preboot/Cryptexes/OS",
                "private/preboot/Cryptexes/App"):
        p = root / rel
        check(rel, p.exists())

    cache_dir = root / "System/Library/Caches/com.apple.dyld"
    caches = sorted(cache_dir.glob("dyld_shared_cache_*")) if cache_dir.is_dir() else []
    check("dyld shared cache in ignition-level-1 path", bool(caches),
          ", ".join(p.name for p in caches[:4]) if caches else "")

    cryptex_cache = (root / "private/preboot/Cryptexes/OS/System/Library/"
                     "Caches/com.apple.dyld")
    cryptex_caches = list(cryptex_cache.glob("dyld_shared_cache_*")) \
        if cryptex_cache.is_dir() else []
    check("SystemOS cryptex shared cache", bool(cryptex_caches))

    daemon_dir = root / "System/Library/LaunchDaemons"
    daemon_files = list(daemon_dir.glob("*.plist")) if daemon_dir.is_dir() else []
    valid_daemons = 0
    invalid_daemons = []
    for plist_path in daemon_files:
        try:
            with plist_path.open("rb") as stream:
                value = plistlib.load(stream)
            if isinstance(value, dict):
                valid_daemons += 1
            else:
                invalid_daemons.append(plist_path.name)
        except Exception:
            invalid_daemons.append(plist_path.name)
    check("LaunchDaemons directory and plist files",
          valid_daemons > 0,
          f"{valid_daemons} valid plist files; {len(invalid_daemons)} invalid")
    if invalid_daemons:
        warnings += len(invalid_daemons)
        for name in invalid_daemons[:20]:
            print(f"[WARN] invalid LaunchDaemon plist: {name}")

    symlink_count = 0
    broken = []
    for base, dirs, files in os.walk(root, followlinks=False):
        for name in dirs + files:
            p = Path(base) / name
            if p.is_symlink():
                symlink_count += 1
                if not p.exists():
                    broken.append(str(p.relative_to(root)))
    print(f"[INFO] symlinks: {symlink_count}; broken: {len(broken)}")
    for rel in broken[:30]:
        print(f"[BROKEN] {rel}")
    if len(broken) > 30:
        print(f"[INFO] {len(broken) - 30} more broken symlinks omitted")
    if broken:
        warnings += len(broken)
        if args.strict:
            failures += len(broken)

    print(f"\nSummary: {failures} failure(s), {warnings} warning(s)")
    if failures:
        return 1
    print("Rootfs structure passes the selected checks; this does not prove a successful boot.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
