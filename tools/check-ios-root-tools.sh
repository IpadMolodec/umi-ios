#!/usr/bin/env bash
# Read-only preflight for tools/mkiosroot.sh. Does not mount or modify images.
set -euo pipefail

if [[ $# -lt 3 || $# -gt 4 ]]; then
  echo "Usage: $0 OS.dmg SystemOS.dmg AppOS.dmg [OUTPUT_SIZE]" >&2
  exit 2
fi

os=$1 sysos=$2 appos=$3 size=${4:-16G}
fail=0
warn=0

ok()   { printf '[OK]   %s\n' "$*"; }
bad()  { printf '[FAIL] %s\n' "$*" >&2; fail=$((fail + 1)); }
note() { printf '[INFO] %s\n' "$*"; }

for tool in apfs-fuse mkfs.hfsplus fsck.hfsplus rsync sudo mount mountpoint truncate df file; do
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
  bytes=$(stat -c %s "$f" 2>/dev/null || wc -c < "$f")
  total=$((total + bytes))
  ok "$f ($(numfmt --to=iec "$bytes" 2>/dev/null || echo "$bytes bytes"))"
done

outdir=$(dirname "$os")
avail=$(df -PB1 "$outdir" 2>/dev/null | awk 'NR==2 {print $4}')
if [[ -n ${avail:-} ]]; then
  note "free space beside OS.dmg: $(numfmt --to=iec "$avail" 2>/dev/null || echo "$avail bytes")"
else
  warn=$((warn + 1))
  note "could not determine free space"
fi

if [[ $fail -gt 0 ]]; then
  printf '\nPreflight failed: %d blocker(s), %d warning(s). No images were changed.\n' "$fail" "$warn" >&2
  exit 1
fi

printf '\nPreflight passed: required tools and basic FUSE access are present.\n'
printf 'This does not prove that the kernel permits FUSE mounts inside a proot/container.\n'
printf 'Input total: %s bytes; requested output size: %s.\n' "$total" "$size"
