#!/usr/bin/env bash
# Read-only preflight for tools/mkiosroot.sh. Does not mount or modify images.
set -euo pipefail

if [[ $# -lt 4 || $# -gt 5 ]]; then
  echo "Usage: $0 OS.dmg SystemOS.dmg AppOS.dmg OUT.img [OUTPUT_SIZE]" >&2
  exit 2
fi

os=$1 sysos=$2 appos=$3 out=$4 size=${5:-16G}
fail=0
ok()   { printf '[OK]   %s\n' "$*"; }
bad()  { printf '[FAIL] %s\n' "$*" >&2; fail=$((fail + 1)); }
note() { printf '[INFO] %s\n' "$*"; }

for tool in apfs-fuse mkfs.hfsplus fsck.hfsplus rsync sudo mount mountpoint truncate df file realpath mktemp install find cp ln rmdir grep stat awk numfmt; do
  if command -v "$tool" >/dev/null 2>&1; then
    ok "$tool: $(command -v "$tool")"
  else
    bad "missing command: $tool"
  fi
done

if [[ $(uname -s) == Linux ]]; then
  ok "Linux host"
else
  bad "mkiosroot.sh requires Linux; detected $(uname -s)"
fi

if [[ -c /dev/fuse && -r /dev/fuse && -w /dev/fuse ]]; then
  ok "/dev/fuse exists and is readable/writable"
elif [[ -e /dev/fuse ]]; then
  bad "/dev/fuse exists but is not a usable character device for this user"
else
  bad "/dev/fuse is unavailable; APFS FUSE mounts cannot start in this environment"
fi

if [[ $EUID -eq 0 ]]; then
  ok "running as root"
elif command -v sudo >/dev/null 2>&1 && sudo -n true 2>/dev/null; then
  ok "passwordless sudo is available"
else
  bad "root privileges or non-interactive sudo are required by mkiosroot.sh"
fi

total=0
for f in "$os" "$sysos" "$appos"; do
  if [[ ! -f $f || ! -r $f ]]; then
    bad "input missing or unreadable: $f"
    continue
  fi
  bytes=$(stat -c %s "$f")
  total=$((total + bytes))
  ok "$f ($(numfmt --to=iec "$bytes"))"
  note "  detected format: $(file -b "$f")"
done

outdir=$(dirname "$out")
if [[ ! -d $outdir || ! -w $outdir ]]; then
  bad "output directory is missing or not writable: $outdir"
elif [[ -e $out ]]; then
  bad "output already exists; mkiosroot.sh refuses to overwrite it: $out"
else
  ok "output path is available: $out"
fi

if ! required_bytes=$(numfmt --from=iec "$size" 2>/dev/null); then
  bad "invalid output size: $size (examples: 16G, 18G)"
  required_bytes=0
fi
if [[ -d $outdir ]]; then
  avail=$(df -PB1 "$outdir" | awk 'NR==2 {print $4}')
  note "free space at output: $(numfmt --to=iec "$avail")"
  if [[ $required_bytes -gt 0 && $avail -lt $required_bytes ]]; then
    bad "not enough free space for $size output image"
  fi
fi

if [[ $fail -gt 0 ]]; then
  printf '\nPreflight failed: %d blocker(s). No images were changed.\n' "$fail" >&2
  exit 1
fi

printf '\nPreflight passed: tools, paths and basic FUSE access are present.\n'
printf 'This does not prove that the kernel permits FUSE mounts inside a proot/container.\n'
printf 'Input total: %s bytes; output image: %s.\n' "$total" "$size"
