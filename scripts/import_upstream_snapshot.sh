#!/usr/bin/env bash
# 把 gitiles +archive 下载的源码 tarball 导入内核树，并精确重建上游 commit 对象。
#
# 背景：GitHub aosp-mirror 已被重置为空 commit；权威上游是
# android.googlesource.com/kernel/common。git 协议在本网络下常被 SSL 重置，
# 但 gitiles 的 +archive/<commit>.tar.gz 静态接口稳定。tarball 不带 .git，
# 本脚本用 git commit-tree + 上游元数据重建出 hash 完全一致的 commit。
#
# 用法: import_upstream_snapshot.sh <tarball> <commit-json>
#   commit-json: gitiles ?format=JSON 的响应（含 tree/parents/author/committer/message）
#
# 保留不动：KernelSU/（pinned 克隆）、out/（增量缓存）、drivers/kernelsu 软链。
# 会丢弃：工作区里所有已跟踪文件的本地改动（须先 git diff 备份）、
#         流水线生成的未跟踪文件（susfs 源码、goldfish 三件套，之后重装）。
set -euo pipefail

TARBALL=${1:?usage: import_upstream_snapshot.sh <tarball> <commit-json>}
JSON=${2:?usage: import_upstream_snapshot.sh <tarball> <commit-json>}
TARBALL=$(cd "$(dirname "$TARBALL")" && pwd)/$(basename "$TARBALL")
JSON=$(cd "$(dirname "$JSON")" && pwd)/$(basename "$JSON")
KERNEL_DIR=${KERNEL_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../kernel_workspace/android-kernel" && pwd)}
cd "$KERNEL_DIR"

[ -f "$TARBALL" ] || { echo "tarball missing: $TARBALL"; exit 1; }
[ -f "$JSON" ] || { echo "json missing: $JSON"; exit 1; }

# --- 0. 解析上游元数据 -------------------------------------------------------
eval "$(python3 - "$JSON" <<'PY'
import json, shlex, sys
d = json.load(open(sys.argv[1]))
def q(s): return shlex.quote(s)
print(f"UP_COMMIT={q(d['commit'])}")
print(f"UP_TREE={q(d['tree'])}")
print(f"UP_PARENT={q(d['parents'][0])}")
print(f"UP_AUTHOR_NAME={q(d['author']['name'])}")
print(f"UP_AUTHOR_EMAIL={q(d['author']['email'])}")
print(f"UP_AUTHOR_DATE={q(d['author']['time'])}")
print(f"UP_COMMITTER_NAME={q(d['committer']['name'])}")
print(f"UP_COMMITTER_EMAIL={q(d['committer']['email'])}")
print(f"UP_COMMITTER_DATE={q(d['committer']['time'])}")
open('/tmp/upstream-commit-message.txt', 'w').write(d['message'])
PY
)"
echo "target commit: $UP_COMMIT"
echo "target tree:   $UP_TREE"

# --- 1. 备份当前分支指向 -----------------------------------------------------
OLD_HEAD=$(git rev-parse HEAD)
git branch -f backup/pre-import-$(date +%Y%m%d) "$OLD_HEAD"
echo "old HEAD $OLD_HEAD saved to backup/pre-import-$(date +%Y%m%d)"

# --- 2. 清理流水线生成的未跟踪文件（之后由 prep/goldfish 重装） ---------------
rm -f fs/susfs.c include/linux/susfs.h include/linux/susfs_def.h \
      drivers/platform/goldfish/goldfish_sync.c \
      drivers/platform/goldfish/goldfish_sync.h \
      drivers/platform/goldfish/goldfish_address_space.c \
      drivers/platform/goldfish/goldfish_address_space.h

# --- 3. 解包 tarball（覆盖工作区；不删 KernelSU/ out/ .git） ------------------
# gitiles +archive 无顶层目录前缀；如有前缀则 strip。
tar -tzf "$TARBALL" > /tmp/tarball-files-raw.txt
PREFIX=$(head -1 /tmp/tarball-files-raw.txt | cut -d/ -f1)
if head -20 /tmp/tarball-files-raw.txt | rg -q "^${PREFIX}/Makefile$"; then
	STRIP=1
else
	STRIP=0
fi
echo "tarball prefix: ${PREFIX:-<none>} (strip=$STRIP)"
tar -xzf "$TARBALL" --strip-components="$STRIP"

# --- 4. 删除上游已移除的旧跟踪文件 -------------------------------------------
sed "s@^${PREFIX}/@@" /tmp/tarball-files-raw.txt | LC_ALL=C sort -u > /tmp/tarball-files.txt
git -c core.quotepath=false ls-tree -r "$OLD_HEAD" --name-only | LC_ALL=C sort -u > /tmp/old-tracked.txt
LC_ALL=C comm -23 /tmp/old-tracked.txt /tmp/tarball-files.txt > /tmp/removed-upstream.txt
echo "files removed upstream: $(wc -l < /tmp/removed-upstream.txt)"
while IFS= read -r f; do rm -f -- "$f"; done < /tmp/removed-upstream.txt

# --- 5. 建索引并核对树哈希 ---------------------------------------------------
git add -A -- . ':(exclude)KernelSU' ':(exclude)drivers/kernelsu'
TREE=$(git write-tree)
echo "local tree:  $TREE"
if [ "$TREE" != "$UP_TREE" ]; then
	echo "ERROR: tree hash mismatch -- tarball 内容与上游树不一致，中止。"
	echo "（git diff --cached 可查差异；分支未动。）"
	exit 3
fi
echo "tree hash MATCHES upstream"

# --- 6. 重建 commit 对象 -----------------------------------------------------
# 首选：parent 对象在本地存在时，用上游元数据精确重建（hash 完全一致）。
# 现实：tarball 导入拿不到 parent 对象，SHA-1 内容寻址无法伪造，
# 退而求其次做"快照 commit"：树与上游逐字节一致（第 5 步已验证），
# commit 消息完整记录上游身份，另打 tag 供追溯。
if git cat-file -e "$UP_PARENT" 2>/dev/null; then
	NEW=$(GIT_AUTHOR_NAME="$UP_AUTHOR_NAME" GIT_AUTHOR_EMAIL="$UP_AUTHOR_EMAIL" \
	      GIT_AUTHOR_DATE="$UP_AUTHOR_DATE" \
	      GIT_COMMITTER_NAME="$UP_COMMITTER_NAME" GIT_COMMITTER_EMAIL="$UP_COMMITTER_EMAIL" \
	      GIT_COMMITTER_DATE="$UP_COMMITTER_DATE" \
	      git commit-tree "$TREE" -p "$UP_PARENT" < /tmp/upstream-commit-message.txt)
	echo "rebuilt:     $NEW"
	[ "$NEW" = "$UP_COMMIT" ] || { echo "ERROR: commit hash mismatch"; exit 4; }
	echo "commit hash MATCHES upstream -- 真实上游 commit 已重建"
else
	echo "parent $UP_PARENT 不在本地对象库 -- 采用快照 commit（树已验证一致）"
	{
		printf 'UPSTREAM SNAPSHOT: android14-6.1 @ %s\n\n' "$UP_COMMIT"
		printf 'Source: https://android.googlesource.com/kernel/common\n'
		printf 'Tarball: +archive/%s.tar.gz\n' "$UP_COMMIT"
		printf 'Tarball SHA256: %s\n' "$(sha256sum "$TARBALL" | cut -d' ' -f1)"
		printf 'Tree verified identical to upstream tree %s\n' "$UP_TREE"
		printf 'Upstream parent: %s (not imported)\n\n' "$UP_PARENT"
		printf -- '--- original upstream commit message ---\n'
		cat /tmp/upstream-commit-message.txt
	} > /tmp/snapshot-message.txt
	NEW=$(GIT_AUTHOR_NAME="${GIT_AUTHOR_NAME:-Haoyan Zhang}" \
	      GIT_AUTHOR_EMAIL="${GIT_AUTHOR_EMAIL:-78358414+Bigzhangbig@users.noreply.github.com}" \
	      GIT_COMMITTER_NAME="${GIT_COMMITTER_NAME:-Haoyan Zhang}" \
	      GIT_COMMITTER_EMAIL="${GIT_COMMITTER_EMAIL:-78358414+Bigzhangbig@users.noreply.github.com}" \
	      git commit-tree "$TREE" -p "$OLD_HEAD" < /tmp/snapshot-message.txt)
	# 注意：不要在这里打 tag。setlocalversion 会命中 HEAD 上的 tag，
	# 导致 release 串丢失 -g<hash> 后缀（实测 6.1.177-dirty 无 hash）。
	# 上游身份由 commit 消息 + inputs/upstream/ 元数据追溯。
	echo "snapshot commit: $NEW (parent = old HEAD $OLD_HEAD)"
fi

# --- 7. 移动分支 + （仅精确重建时）记录 shallow 边界 -------------------------
git update-ref refs/heads/android14-6.1 "$NEW"
git symbolic-ref HEAD refs/heads/android14-6.1
if [ "$NEW" = "$UP_COMMIT" ]; then
	touch .git/shallow
	rg -q "^$NEW$" .git/shallow 2>/dev/null || echo "$NEW" >> .git/shallow
else
	# 快照模式：若旧 HEAD 曾被登记为 shallow 边界，清掉——
	# 否则 setlocalversion 走 shallow 分支，release 串丢 -g<hash>。
	if [ -f .git/shallow ]; then
		rg -v "^$OLD_HEAD$" .git/shallow > .git/shallow.new 2>/dev/null || true
		mv .git/shallow.new .git/shallow
		[ -s .git/shallow ] || rm -f .git/shallow
	fi
fi
git reset -q  # 索引对齐新 HEAD（工作区保持上游原样）
echo "=== done: android14-6.1 -> $NEW ==="
git log -1 --format="%h %ad %s" --date=short