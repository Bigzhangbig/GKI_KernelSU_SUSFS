#!/usr/bin/env bash
# Rebuild the AVD kernel from the *exact* .config of the known-working 11-09 kernel.
#
# The baseline is an ikconfig dump extracted from the running kernel, so it is the
# ground truth for what that build actually enabled -- not a profile guess.
#
# Usage: ./build.sh <step>
#   check    只校验路径与依赖，不碰 out/（安全）
#   prep     重装 baseline .config（会清空 out/，需 FORCE=1）
#   goldfish 安装 goldfish v4 三件套（pipe + sync + address_space）
#   build    编译（增量，保留 out/）
#   kpm      跑 scripts/build.sh check（KPM 补丁 + 产物校验）
#   all      prep -> goldfish -> build
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

export WORKSPACE="${REPO_ROOT}/kernel_workspace"
export GITHUB_ENV="/tmp/github_env"
: > "$GITHUB_ENV"
export KERNEL_DIR="${WORKSPACE}/android-kernel"
BASELINE="${REPO_ROOT}/inputs/baseline/working.config"
PORT_DIR="${REPO_ROOT}/inputs/goldfish-port"
DST="${KERNEL_DIR}/drivers/platform/goldfish"

load_github_env() {
	local env_file="${1:-/tmp/github_env}" key="" val="" in_heredoc=0 eof_marker=""
	while IFS= read -r line || [ -n "$line" ]; do
		if [ "$in_heredoc" -eq 1 ]; then
			if [ "$line" = "$eof_marker" ]; then
				export "$key=$val"; in_heredoc=0; key=""; val=""
			else
				if [ -z "$val" ]; then val="$line"; else val="$val"$'\n'"$line"; fi
			fi
		elif [[ "$line" =~ ^([A-Za-z0-9_]+)\<\<(__GHEOF_.*) ]]; then
			key="${BASH_REMATCH[1]}"; eof_marker="${BASH_REMATCH[2]}"; in_heredoc=1; val=""
		elif [[ "$line" =~ ^([A-Za-z0-9_]+)=(.*) ]]; then
			export "${BASH_REMATCH[1]}=${BASH_REMATCH[2]}"
		fi
	done < "$env_file"
}

STEP="${1:-all}"

# ---------------------------------------------------------------- check ---
# 只读校验：确认重排后的目录结构完整、脚本可解析，绝不触碰 out/。
if [ "$STEP" = "check" ]; then
	echo "=== path / dependency check (read-only) ==="
	rc=0
	for p in "$BASELINE" "$PORT_DIR/goldfish_pipe.c" "$PORT_DIR/goldfish_sync.c" \
	         "$PORT_DIR/goldfish_address_space.c" "$KERNEL_DIR/Makefile" \
	         "$REPO_ROOT/scripts/config.sh" "$REPO_ROOT/scripts/patches.sh" \
	         "$REPO_ROOT/config"; do
		if [ -e "$p" ]; then printf '  ok   %s\n' "$p"
		else printf '  MISS %s\n' "$p"; rc=1; fi
	done
	echo "--- syntax ---"
	for s in "$REPO_ROOT"/scripts/*.sh; do
		bash -n "$s" && printf '  ok   %s\n' "$(basename "$s")" || { echo "  BAD  $s"; rc=1; }
	done
	echo "--- out/ state ---"
	if [ -f "$KERNEL_DIR/out/arch/arm64/boot/Image.gz" ]; then
		ls -l "$KERNEL_DIR/out/arch/arm64/boot/Image.gz"
	else
		echo "  no Image.gz yet (prep + build needed)"
	fi
	exit "$rc"
fi

# ----------------------------------------------------------------- prep ---
if [ "$STEP" = "prep" ] || [ "$STEP" = "all" ]; then
	# 守卫前置：在跑任何 config/toolchain/kernelsu/patches 之前就拦下，
	# 避免"patch 已重打、out/ 却还在"的半破坏状态。
	if [ -d "$KERNEL_DIR/out" ] && [ "${FORCE:-0}" != "1" ]; then
		echo "out/ already exists -- refusing to run prep."
		echo "prep 会 rm -rf out（丢失 2.9G 增量缓存）。确认要重来请: FORCE=1 ./build.sh prep"
		exit 2
	fi

	echo "=== 1. config ==="
	bash scripts/config.sh; load_github_env
	echo "=== 2. toolchain ==="
	bash scripts/toolchain.sh; load_github_env
	echo "=== 3. KernelSU ==="
	if [ "${KSU_VARIANT:-none}" != 'none' ]; then bash scripts/kernelsu.sh; load_github_env; fi
	echo "=== 4. patches ==="
	bash scripts/patches.sh all; load_github_env

	echo "=== 5. install baseline .config ==="
	[ -f "$BASELINE" ] || { echo "baseline missing: $BASELINE"; exit 1; }
	cd "$KERNEL_DIR"
	rm -rf out
	export PATH="${CLANG_PATH:-}:${PATH}"
	make O=out ARCH=arm64 LLVM=1 LLVM_IAS=1 CC=clang gki_defconfig >/tmp/defconfig.log 2>&1 \
		|| { tail -20 /tmp/defconfig.log; exit 1; }
	cp "$BASELINE" out/.config
	make O=out ARCH=arm64 LLVM=1 LLVM_IAS=1 CC=clang olddefconfig >/tmp/olddefconfig.log 2>&1 \
		|| { tail -20 /tmp/olddefconfig.log; exit 1; }

	echo "--- drift vs baseline (empty = identical) ---"
	diff -u "$BASELINE" out/.config > /tmp/config.drift || true
	head -40 /tmp/config.drift
	echo "--- drift line count ---"
	wc -l < /tmp/config.drift
	echo "--- key checks ---"
	for k in CONFIG_GOLDFISH CONFIG_GOLDFISH_PIPE CONFIG_KSU CONFIG_KPM CONFIG_KSU_SUSFS CONFIG_SERIO_AMBAKMI CONFIG_KEYBOARD_GOLDFISH_EVENTS CONFIG_LOCALVERSION_AUTO; do
		printf '%-40s %s\n' "$k" "$(grep -E "^${k}=" out/.config || echo '(absent)')"
	done
	cd "$REPO_ROOT"
fi

# ------------------------------------------------------------- goldfish ---
# all 也走这一步：prep 之后、build 之前，保证干净树一条命令也能带上 v4 驱动。
if [ "$STEP" = "goldfish" ] || [ "$STEP" = "all" ]; then
	echo "=== goldfish v4 stack install ==="
	[ -d "$PORT_DIR" ] || { echo "goldfish-port missing: $PORT_DIR"; exit 1; }
	cp -f "$PORT_DIR"/goldfish_pipe.c "$PORT_DIR"/goldfish_sync.c \
	      "$PORT_DIR"/goldfish_address_space.c \
	      "$PORT_DIR"/goldfish_sync.h "$PORT_DIR"/goldfish_address_space.h "$DST"/
	python3 - "$DST/Makefile" <<'PY'
import sys
open(sys.argv[1], 'w').write(
    '# SPDX-License-Identifier: GPL-2.0-only\n'
    '#\n'
    '# Makefile for Goldfish platform specific drivers\n'
    '#\n'
    'obj-$(CONFIG_GOLDFISH_PIPE)\t+= goldfish_pipe.o\n'
    'obj-y\t\t\t\t+= goldfish_sync.o goldfish_address_space.o\n')
PY
	echo "--- installed ---"
	ls "$DST"
	grep -n 'PIPE_DRIVER_VERSION\|PIPE_CURRENT_DEVICE_VERSION' "$DST/goldfish_pipe.c" | head -3
fi

# ---------------------------------------------------------------- build ---
if [ "$STEP" = "build" ] || [ "$STEP" = "all" ]; then
	echo "=== 6. build ==="
	cd "$KERNEL_DIR"
	export PATH="${CLANG_PATH:-}:${PATH}"
	export KBUILD_BUILD_USER=build-user
	export KBUILD_BUILD_HOST=build-host
	export KBUILD_BUILD_VERSION=1
	export KBUILD_BUILD_TIMESTAMP="Mon Apr 17 20:50:58 UTC 2023"
	make -j"$(nproc --all)" O=out ARCH=arm64 LLVM=1 LLVM_IAS=1 CC="ccache clang" 2>&1 | tail -40
	ls -l out/arch/arm64/boot/Image out/arch/arm64/boot/Image.gz
	cd "$REPO_ROOT"
fi

# ------------------------------------------------------------------ kpm ---
if [ "$STEP" = "kpm" ]; then
	echo "=== KPM patch + verify ==="
	bash scripts/config.sh; load_github_env
	cd "$KERNEL_DIR"
	export PATH="${CLANG_PATH:-}:${PATH}"
	bash "${REPO_ROOT}/scripts/build.sh" check
	ls -l out/arch/arm64/boot/Image
	shasum -a 256 out/arch/arm64/boot/Image
	cd "$REPO_ROOT"
fi
