#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")"
export WORKSPACE="${PWD}/kernel_workspace"
export GITHUB_ENV="/tmp/github_env"
: > "$GITHUB_ENV"

load_github_env() {
    local env_file="${1:-/tmp/github_env}"
    local key="" val="" in_heredoc=0 eof_marker=""
    while IFS= read -r line || [ -n "$line" ]; do
        if [ "$in_heredoc" -eq 1 ]; then
            if [ "$line" = "$eof_marker" ]; then
                export "$key=$val"
                in_heredoc=0
                key=""
                val=""
            else
                if [ -z "$val" ]; then val="$line"; else val="$val"$'\n'"$line"; fi
            fi
        elif [[ "$line" =~ ^([A-Za-z0-9_]+)\<\<(__GHEOF_.*) ]]; then
            key="${BASH_REMATCH[1]}"
            eof_marker="${BASH_REMATCH[2]}"
            in_heredoc=1
            val=""
        elif [[ "$line" =~ ^([A-Za-z0-9_]+)=(.*) ]]; then
            export "${BASH_REMATCH[1]}=${BASH_REMATCH[2]}"
        fi
    done < "$env_file"
}

echo "=== 1. Resolve configuration ==="
bash scripts/config.sh
load_github_env "$GITHUB_ENV"

echo "=== 2. Set up toolchain ==="
bash scripts/toolchain.sh
load_github_env "$GITHUB_ENV"

echo "=== 3. Fetch kernel source ==="
bash scripts/source.sh
load_github_env "$GITHUB_ENV"

echo "=== 4. Install KernelSU ==="
if [ "${KSU_VARIANT:-none}" != 'none' ]; then
    bash scripts/kernelsu.sh
    load_github_env "$GITHUB_ENV"
fi

echo "=== 5. Apply kernel patches ==="
bash scripts/patches.sh all
load_github_env "$GITHUB_ENV"

echo "=== 6. Build kernel ==="
bash scripts/build.sh all
load_github_env "$GITHUB_ENV"

echo "=== 7. Package artifacts ==="
bash scripts/package.sh all
load_github_env "$GITHUB_ENV"

echo "=== BUILD COMPLETE! ==="
ls -lh "${WORKSPACE}/android-kernel/out/arch/arm64/boot/Image"
