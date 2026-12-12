#!/usr/bin/env bash
# android13-5.10 x86_64 AVD kernel build tree (OrbStack VM `ubuntu`)
# SukiSU-Ultra builtin (source-integrated) + SUSFS, no KPM.
# 运行目录: ~/KernelSU_Action_a13x64
# 用法: ./build.sh <check|source|susfs|ksu|goldfish|config|build|package|all>
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
SRC="$ROOT/android-kernel"
OUT="$SRC/out"
TARBALL="$ROOT/android13-5.10.tar.gz"
OVERLAY="$ROOT/inputs/ranchu-overlay.txt"
FRAGMENT="$ROOT/inputs/ksu-fragment.txt"
PORT="$ROOT/inputs/goldfish-port"
SUSFS_KP="$ROOT/susfs4ksu/kernel_patches"
MAKEARGS="O=out ARCH=x86_64 LLVM=1 LLVM_IAS=1 CC=clang"

log() { echo "=== $* ==="; }

step_source() {
	log "extract kernel source (android13-5.10)"
	[ -s "$TARBALL" ] || { echo "FATAL: tarball missing: $TARBALL"; exit 1; }
	gzip -t "$TARBALL"
	if [ ! -f "$SRC/Makefile" ]; then
		mkdir -p "$SRC"
		tar -xzf "$TARBALL" -C "$SRC"
	fi
	echo "VERSION=$(sed -n 's/^VERSION = //p' "$SRC/Makefile" | head -1) \
PATCHLEVEL=$(sed -n 's/^PATCHLEVEL = //p' "$SRC/Makefile" | head -1) \
SUBLEVEL=$(sed -n 's/^SUBLEVEL = //p' "$SRC/Makefile" | head -1)"
}

step_susfs() {
	log "install SUSFS (gki-android13-5.10)"
	[ -f "$SUSFS_KP/fs/susfs.c" ] || { echo "FATAL: susfs kernel_patches missing"; exit 1; }
	[ -f "$SRC/fs/susfs.c" ] || cp "$SUSFS_KP/fs/susfs.c" "$SRC/fs/"
	for h in "$SUSFS_KP"/include/linux/*.h; do
		[ -f "$SRC/include/linux/$(basename "$h")" ] || cp "$h" "$SRC/include/linux/"
	done
	if grep -qs susfs "$SRC/fs/namespace.c"; then
		echo "susfs fs hooks already present, skip patch"
	else
		(cd "$SRC" && patch -p1 --forward < "$SUSFS_KP/50_add_susfs_in_gki-android13-5.10.patch")
	fi
}

step_ksu() {
	log "install SukiSU-Ultra builtin (manual setup.sh replication)"
	rm -rf "$SRC/KernelSU"
	cp -a "$ROOT/SukiSU-Ultra" "$SRC/KernelSU"
	ln -sfn ../KernelSU/kernel "$SRC/drivers/kernelsu"
	grep -q 'CONFIG_KSU) += kernelsu/' "$SRC/drivers/Makefile" || \
		printf '\nobj-$(CONFIG_KSU) += kernelsu/\n' >> "$SRC/drivers/Makefile"
	grep -q 'source "drivers/kernelsu/Kconfig"' "$SRC/drivers/Kconfig" || \
		sed -i '/endmenu/i\source "drivers/kernelsu/Kconfig"' "$SRC/drivers/Kconfig"
	echo "KSU ref: $(git -C "$SRC/KernelSU" log --oneline -1 2>/dev/null || echo unknown)"
}

step_goldfish() {
	# emulator 37 只接受 goldfish_pipe v1 probe;上游 5.10/6.1 都声明 v2 会 probe 失败。
	# inputs/goldfish-port 是 v4 协商驱动三件套(与 6.1 树同源),整目录替换(含 Kconfig/Makefile,
	# 这样 GOLDFISH_SYNC / GOLDFISH_ADDRESS_SPACE 符号在 5.10 上才存在)。
	log "goldfish v4 stack install"
	local v
	v=$(grep -m1 -oE 'PIPE_DRIVER_VERSION[[:space:]]*=?[[:space:]]*[0-9]+' \
		"$SRC/drivers/platform/goldfish/goldfish_pipe.c" 2>/dev/null | grep -oE '[0-9]+$' || echo missing)
	echo "upstream PIPE_DRIVER_VERSION = $v"
	if [ "${SKIP_GOLDFISH:-0}" = "1" ]; then
		echo "SKIP_GOLDFISH=1, leave upstream drivers"
		return 0
	fi
	[ -f "$PORT/goldfish_pipe.c" ] || { echo "FATAL: goldfish-port inputs missing"; exit 1; }
	cp -f "$PORT"/*.c "$PORT"/*.h "$PORT"/Kconfig "$PORT"/Makefile \
		"$SRC/drivers/platform/goldfish/"
	log "installed goldfish v4 stack; symbols now:"
	grep -E '^config' "$SRC/drivers/platform/goldfish/Kconfig"
}

step_config() {
	log "config: gki_defconfig + ranchu overlay + KSU fragment"
	[ -f "$OVERLAY" ] || { echo "FATAL: overlay missing: $OVERLAY"; exit 1; }
	[ -f "$FRAGMENT" ] || { echo "FATAL: fragment missing: $FRAGMENT"; exit 1; }
	mkdir -p "$OUT"
	make $MAKEARGS -C "$SRC" gki_defconfig
	cat "$OVERLAY" "$FRAGMENT" >> "$OUT/.config"
	make $MAKEARGS -C "$SRC" olddefconfig
	log "final key options:"
	grep -E '^CONFIG_(KSU|KPM|LTO_|VIRTIO|GOLDFISH|DRM_VIRTIO|MAC80211_HWSIM|PSTORE_RAM)' "$OUT/.config" | sort
	log "overlay symbols dropped by olddefconfig (missing in 5.10):"
	while read -r line; do
		sym=$(echo "$line" | sed 's/^CONFIG_\([A-Z0-9_]*\)=.*/\1/')
		grep -q "^CONFIG_${sym}=" "$OUT/.config" || echo "  dropped: CONFIG_$sym"
	done < <(grep -vE '^#|^$' "$OVERLAY")
}

step_build() {
	log "build x86_64 bzImage"
	make $MAKEARGS -C "$SRC" -j"$(nproc)" bzImage
}

step_package() {
	local bz="$OUT/arch/x86_64/boot/bzImage"
	log "package"
	[ -f "$bz" ] || { echo "FATAL: bzImage missing"; exit 1; }
	cp "$bz" "$ROOT/kernel-ranchu-a13x64-bzImage"
	file "$ROOT/kernel-ranchu-a13x64-bzImage"
	sha256sum "$ROOT/kernel-ranchu-a13x64-bzImage"
	strings "$ROOT/kernel-ranchu-a13x64-bzImage" | grep -m1 'Linux version' || true
	strings "$ROOT/kernel-ranchu-a13x64-bzImage" | grep -mE 'SukiSU|KernelSU|susfs' || true
}

step_check() {
	log "paths"
	for p in "$TARBALL" "$OVERLAY" "$FRAGMENT" "$ROOT/susfs4ksu" "$ROOT/SukiSU-Ultra" "$PORT"; do
		[ -e "$p" ] && echo "OK  $p" || echo "MISS $p"
	done
	bash -n "$0" && echo "script syntax OK"
}

step="${1:-all}"
case "$step" in
	check) step_check ;;
	source) step_source ;;
	susfs) step_susfs ;;
	ksu) step_ksu ;;
	goldfish) step_goldfish ;;
	config) step_config ;;
	build) step_build ;;
	package) step_package ;;
	all) step_source; step_susfs; step_ksu; step_goldfish; step_config; step_build; step_package ;;
	*) echo "usage: $0 <check|source|susfs|ksu|goldfish|config|build|package|all>"; exit 2 ;;
esac
