#!/usr/bin/env bash
# Build the UMI iOS 16.7.16 HFS+ root image directly from the three
# already-exported APFS trees. No APFS/FUSE mounts and no loop mounts.
#
# Usage:
#   bash tools/mkiosroot-from-exports.sh [OUT.img] [SIZE]
#
# Defaults match the existing, audited exports on the user's Termux device.
# The script never overwrites an export, staging tree, or output image.
set -euo pipefail

OS=${OS_EXPORT:-/root/ios16-export-test/OS-iofix-0087}
SYSOS=${SYSTEMOS_EXPORT:-/root/ios16-export-test/SystemOS-iofix-0082}
APPOS=${APPOS_EXPORT:-/root/ios16-export-test/AppOS-iofix-0076}
OUT=${1:-/root/ios16-images/ios16-root-from-exports.img}
SIZE=${2:-16G}
# Optional: resume image creation from an already populated, validated staging tree.
RESUME_STAGE=${IOSROOT_STAGE:-}
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
REPO_ROOT=$(cd -- "$SCRIPT_DIR/.." && pwd)
VALIDATOR="$REPO_ROOT/tools/check-ios-rootfs.py"
TWEAKS="$REPO_ROOT/tools/sweet-root-tweaks.py"

die() { echo "ERROR: $*" >&2; exit 1; }
need() { command -v "$1" >/dev/null 2>&1 || die "missing command: $1"; }

for cmd in rsync python3 df find install ln cp mkdir stat numfmt awk chown mv; do need "$cmd"; done
[[ -d "$OS" && ! -L "$OS" ]] || die "OS export is not a real directory: $OS"
[[ -d "$SYSOS" && ! -L "$SYSOS" ]] || die "SystemOS export is not a real directory: $SYSOS"
[[ -f "$VALIDATOR" && -f "$TWEAKS" ]] || die "run this from the updated umi-bringup checkout"
if [[ -n "$RESUME_STAGE" ]]; then
  [[ -d "$RESUME_STAGE" && ! -L "$RESUME_STAGE" ]] || die "resume staging path is not a real directory: $RESUME_STAGE"
  RESUME_STAGE=$(realpath -e -- "$RESUME_STAGE")
else
  [[ -d "$OS" && ! -L "$OS" ]] || die "OS export is not a real directory: $OS"
  [[ -d "$SYSOS" && ! -L "$SYSOS" ]] || die "SystemOS export is not a real directory: $SYSOS"
  [[ -d "$APPOS" && ! -L "$APPOS" ]] || die "AppOS export is not a real directory: $APPOS"
fi
[[ ! -e "$OUT" ]] || die "refusing to overwrite existing output: $OUT"

OUT_DIR=$(dirname -- "$OUT")
mkdir -p "$OUT_DIR"
OUT=$(realpath -m -- "$OUT")
[[ ! -e "$OUT" ]] || die "refusing to overwrite existing output: $OUT"

# fstool 0.6.1 writes HFS+ without mounting it. Its HFS+ writer supports
# symlinks, hard links, uid/gid/modes, extended attributes and a clean
# journal stub. Build only the CLI + HFS+ backend to keep dependencies small.
if ! command -v fstool >/dev/null 2>&1 || ! fstool --version 2>/dev/null | grep -q '0\.6\.1'; then
  need cargo
  if command -v rustup >/dev/null 2>&1; then
    echo "Installing pinned fstool 0.6.1 with the stable Rust toolchain..."
    rustup toolchain install stable
    cargo +stable install --locked --force --version 0.6.1 --no-default-features \
      --features cli,hfs-plus fstool
  else
    need rustc
    rustc --version | grep -Eq '1\.(9[5-9]|[1-9][0-9])\.' ||
      die "fstool 0.6.1 needs Rust 1.95+; install rustup or update the system Rust toolchain"
    cargo install --locked --force --version 0.6.1 --no-default-features \
      --features cli,hfs-plus fstool
  fi
fi
fstool --version | grep -q '0\.6\.1' || die "fstool 0.6.1 is required"

# Keep the intermediate tree so a failed build can be diagnosed and resumed.
if [[ -n "$RESUME_STAGE" ]]; then
  STAGE="$RESUME_STAGE"
  echo "Resuming from existing staging tree: $STAGE"
else
  STAGE=$(mktemp -d "$OUT_DIR/.ios16-root-stage.XXXXXX")
  echo "Staging rootfs at: $STAGE"

  echo "[1/6] Copying the existing OS export..."
  rsync -aH --numeric-ids "$OS/" "$STAGE/"

  echo "[2/6] Adding the SystemOS and AppOS cryptexes..."
  mkdir -p "$STAGE/private/preboot/Cryptexes/OS" "$STAGE/private/preboot/Cryptexes/App"
  rsync -aH --numeric-ids "$SYSOS/" "$STAGE/private/preboot/Cryptexes/OS/"
  rsync -aH --numeric-ids "$APPOS/" "$STAGE/private/preboot/Cryptexes/App/"

  echo "[3/6] Creating dyld cache aliases and cryptex root aliases..."
  dsc="$STAGE/private/preboot/Cryptexes/OS/System/Library/Caches/com.apple.dyld"
  [[ -d "$dsc" ]] || die "SystemOS dyld cache directory is missing: $dsc"
  cache="$STAGE/System/Library/Caches/com.apple.dyld"
  mkdir -p "$cache"
  shopt -s nullglob
  for src in "$dsc"/*; do
    dst="$cache/${src##*/}"
    if [[ ! -e "$dst" && ! -L "$dst" ]]; then ln "$src" "$dst"; fi
  done

  for cryptex in OS App; do
    base="$STAGE/private/preboot/Cryptexes/$cryptex"
    while IFS= read -r -d '' src; do
      rel=${src#"$base"/}
      dst="$STAGE/$rel"
      if [[ ! -e "$dst" && ! -L "$dst" ]]; then
        mkdir -p "$(dirname -- "$dst")"
        if [[ -L "$src" ]]; then cp -P -- "$src" "$dst"; else ln -- "$src" "$dst"; fi
      fi
    done < <(find "$base" -mindepth 1 ! -type d -print0)
  done

  echo "[4/6] Creating the log directories and system keybag..."
  db="$STAGE/private/var/db"
  install -d -o 272 -g 272 -m 0751 "$db/diagnostics"
  install -d -o 272 -g 272 -m 0755 "$db/uuidtext" "$db/diagnostics/timesync"
  for d in diagnostics uuidtext diagnostics/timesync; do
    install -o 272 -g 272 -m 0644 /dev/null "$db/$d/.migrated"
  done
  install -d -m 0700 -o 0 -g 0 "$STAGE/private/var/keybags"
  cat > "$STAGE/private/var/keybags/systembag.kb" <<'KEYBAG'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict><key>KeyBagKeys</key><data>U1dFRVQ=</data></dict></plist>
KEYBAG
  chown 0:0 "$STAGE/private/var/keybags/systembag.kb"
  chmod 0600 "$STAGE/private/var/keybags/systembag.kb"
fi

echo "[5/6] Checking the staged tree and applying UMI bring-up tweaks..."
python3 "$VALIDATOR" "$STAGE"
python3 "$TWEAKS" "$STAGE"

required=$(numfmt --from=iec "$SIZE") || die "invalid image size: $SIZE"
available=$(df -PB1 "$OUT_DIR" | awk 'NR==2 {print $4}')
(( available >= required )) || die "not enough free space: need $(numfmt --to=iec "$required"), have $(numfmt --to=iec "$available")"

TMP_OUT="$OUT.partial"
[[ ! -e "$TMP_OUT" ]] || die "refusing to overwrite partial output: $TMP_OUT"

echo "[6/6] Writing HFS+ image with fstool (no mounts required)..."
fstool create -t hfsplus "$STAGE" -o "$TMP_OUT" --size "$SIZE" \
  -O journaled=true,case_sensitive=true,volume_name=iOSRoot

echo "Checking image structure..."
fstool info "$TMP_OUT"
fstool ls "$TMP_OUT" /System/Library/CoreServices
if command -v fsck.hfsplus >/dev/null 2>&1; then
  fsck.hfsplus -f -n "$TMP_OUT"
else
  echo "WARNING: fsck.hfsplus is unavailable; fstool's own HFS+ readback completed."
fi

mv -n -- "$TMP_OUT" "$OUT"
[[ -f "$OUT" && ! -e "$TMP_OUT" ]] || die "could not publish final image without overwriting: $OUT"

echo
echo "ROOTFS IMAGE CREATED: $OUT"
echo "Staging tree retained at: $STAGE"
echo "This validates the filesystem image, not a successful XNU/userspace boot."
