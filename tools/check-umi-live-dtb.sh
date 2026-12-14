#!/usr/bin/env bash
# Validate a private, live Xiaomi Mi 10 FDT without printing device identifiers.
# Usage: tools/check-umi-live-dtb.sh /path/to/umi-live.dtb
set -euo pipefail

if [ "$#" -ne 1 ] || [ ! -f "$1" ]; then
  echo "usage: $0 /path/to/umi-live.dtb" >&2
  exit 2
fi
command -v dtc >/dev/null || { echo "error: dtc is required" >&2; exit 2; }

dtb=$1
tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT

dtc -I dtb -O dts -o "$tmp" "$dtb" 2>/dev/null

fail=0
check() {
  local label=$1 pattern=$2
  if grep -Fq "$pattern" "$tmp"; then
    printf 'PASS  %s\n' "$label"
  else
    printf 'FAIL  %s\n' "$label"
    fail=1
  fi
}

check "Xiaomi Mi 10 model" 'Qualcomm Technologies, Inc. xiaomi umi'
check "SM8250/Kona compatibility" 'qcom,kona'
check "UFS host at 0x1d84000" 'ufshc@1d84000'
check "ST FTS touch node at address 0x49" 'fts@49'
check "reserved-memory node" 'reserved-memory'
check "1080x2340 panel dimensions are represented" '2340'

bytes=$(wc -c < "$dtb" | tr -d ' ')
printf 'DTB size: %s bytes\n' "$bytes"
sha=$(sha256sum "$dtb" | awk '{print $1}')
printf 'SHA-256: %s\n' "$sha"

# Report only the presence of identifier-like properties, never their values.
if grep -Eq '(^|[[:space:]])(serial-number|serialno|androidboot\.serialno)[[:space:]]*=' "$tmp"; then
  echo "NOTICE  identifier-like property exists; keep this DTB out of public Git"
else
  echo "NOTICE  no common serial-number property name detected"
fi

if [ "$fail" -ne 0 ]; then
  echo "DTB validation failed. Do not package this file yet." >&2
  exit 1
fi

echo "DTB structural checks passed. This does not prove boot compatibility."
