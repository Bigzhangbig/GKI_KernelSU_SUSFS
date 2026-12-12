#!/usr/bin/env bash
# SUSFS 隐藏作业脚本（春秋 Native check 非 keybox 项）
#
# 说明：内核伪装与 inode 伪装已固化为 KSU 模块 /data/adb/modules/avd_hide/，
#       开机自动执行。本脚本现在只作只读检查/复测（check / verify）用，
#       其余子命令留作手工应急。
#
# 作用域：仅 uname 伪装 + /data/local/tmp 元数据伪装。
# 不涉及：keybox / attestation（AOSP 密钥、Tampered Attestation Key）。
# 前提：模拟器已在运行（adb device 在线），且用户允许操作。
#
# 用法：
#   bash scripts/susfs-hide.sh check     # 只读：打印当前暴露面（不改任何东西）
#   bash scripts/susfs-hide.sh kernel    # 写 post-fs-data.sh 的 set_uname（含备份，不重启）
#   bash scripts/susfs-hide.sh inode     # 打印 stat，给出 add_sus_kstat_statically 建议命令（默认不执行）
#   bash scripts/susfs-hide.sh inode-apply 100   # 以假 inode=100 执行 kstat 伪装
#   bash scripts/susfs-hide.sh verify    # 复测三路 uname + /proc/version + tmp 元数据
#
# 注意：
#  1) set_uname 只影响 uname(2)，/proc/version 不会变 —— 只做 kernel 会暴露"三路不一致"
#     （春秋有专门一条 "检测到内核版本欺骗"）。要彻底解决需再对 /proc/version 做 open_redirect，
#     见脚本末尾的 TODO 说明，默认不启用。
#  2) SUSFS 的 open_redirect 无 remove 命令，本 boot 内不可逆，只能重启撤销。

set -u

ADB="${ADB:-adb}"
KS="/data/adb/ksu/bin/ksu_susfs"
MOD="/data/adb/modules/susfs4ksu"
STOCK_RELEASE="6.1.23-android14-4-00257-g7e35917775b8-ab9964412"
STOCK_VERSION="#1 SMP PREEMPT Mon Apr 17 20:50:58 UTC 2023"

die() { echo "ERROR: $*" >&2; exit 1; }
sh_() { "$ADB" shell su -c "$1"; }

require_device() {
  [ "$("$ADB" get-state 2>/dev/null)" = "device" ] || die "设备不在线（先启动模拟器）"
  [ "$("$ADB" shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')" = "1" ] || die "系统未 boot 完成"
}

cmd_check() {
  require_device
  echo "===== uname 三路 ====="
  echo -n "uname -r        : "; "$ADB" shell uname -r | tr -d '\r'
  echo -n "uname -v        : "; "$ADB" shell uname -v | tr -d '\r'
  echo -n "/proc/version   : "; "$ADB" shell cat /proc/version | tr -d '\r'
  echo
  echo "===== ksu_susfs ====="
  sh_ "ls -la $KS 2>/dev/null || echo 'MISSING: $KS'"
  sh_ "$KS 2>&1 | head -20"
  echo
  echo "===== susfs4ksu 模块 ====="
  sh_ "ls -la $MOD 2>/dev/null | head -15"
  echo
  echo "===== /data/local/tmp 元数据 ====="
  sh_ "ls -ldn /data/local/tmp; stat -c 'inode=%i mode=%a owner=%U:%G dev=%d' /data/local/tmp 2>/dev/null"
  echo
  echo "===== 关键属性（应保持 green/locked）====="
  for k in ro.boot.verifiedbootstate ro.boot.flash.locked ro.boot.vbmeta.device_state; do
    echo -n "$k = "; "$ADB" shell getprop "$k" | tr -d '\r'
  done
}

cmd_kernel() {
  require_device
  sh_ "test -x $KS" || die "ksu_susfs 不存在，停止"
  sh_ "$KS 2>&1 | grep -q set_uname" || die "该 ksu_susfs 无 set_uname 子命令，停止"

  local ts; ts="$(date +%Y%m%d-%H%M%S)"
  echo "[1/3] 备份 post-fs-data.sh"
  sh_ "cp -f $MOD/post-fs-data.sh $MOD/post-fs-data.sh.bak.$ts && ls -la $MOD/post-fs-data.sh.bak.$ts"

  echo "[2/3] 追加真实调用（heredoc 之外）"
  # shellcheck disable=SC2016
  sh_ "grep -q 'spoof kernel uname to stock emulator baseline' $MOD/post-fs-data.sh && echo 'ALREADY PRESENT, skip' || cat >> $MOD/post-fs-data.sh <<'EOS'

# --- 2026-11-09 spoof kernel uname to stock emulator baseline ---
[ -x \"\$SUSFS_BIN\" ] && \"\$SUSFS_BIN\" set_uname '$STOCK_RELEASE' '$STOCK_VERSION'
EOS"

  echo "[3/3] 立即生效并验证"
  sh_ "$KS set_uname '$STOCK_RELEASE' '$STOCK_VERSION'"
  echo -n "uname -r : "; "$ADB" shell uname -r | tr -d '\r'
  echo -n "uname -v : "; "$ADB" shell uname -v | tr -d '\r'
  echo -n "/proc/version : "; "$ADB" shell cat /proc/version | tr -d '\r'
  echo
  echo "提示：/proc/version 仍是真实值（SUSFS set_uname 不改它）。"
  echo "      若春秋报「检测到内核版本欺骗」，再考虑 open_redirect（见文件末尾 TODO）。"
}

cmd_inode() {
  require_device
  sh_ "stat -c '当前: inode=%i dev=%d mode=%a owner=%U:%G' /data/local/tmp"
  echo
  echo "参考：Suspicious Surroundings (b) 判据是 inode > 10000；"
  echo "      (a) 属组须 shell:shell；(c) 权限须 771。"
  echo
  echo "建议先修 (a)(c)："
  echo "  adb shell su -c 'chown shell:shell /data/local/tmp && chmod 771 /data/local/tmp'"
  echo
  echo "工具用法（先看真实参数顺序，别照抄）："
  sh_ "$KS add_sus_kstat_statically 2>&1 | head -20"
  echo
  echo "确认参数后再执行：bash scripts/susfs-hide.sh inode-apply 100"
}

cmd_inode_apply() {
  local fake_ino="${1:-100}"
  require_device
  sh_ "$KS add_sus_kstat_statically '/data/local/tmp' '$fake_ino' default default default default default default default default default default default" \
    || die "add_sus_kstat_statically 失败，请先用 inode 子命令核对参数个数"
  echo "已提交假 inode=$fake_ino（对 uid>=10000 的进程生效）"
  echo "验证需以应用身份读取，root/adb shell 看到的是真实 inode。"
}

cmd_verify() {
  require_device
  echo "===== uname 三路 ====="
  "$ADB" shell uname -r | tr -d '\r'
  "$ADB" shell uname -v | tr -d '\r'
  "$ADB" shell cat /proc/version | tr -d '\r'
  echo
  echo "===== /data/local/tmp ====="
  sh_ "stat -c 'inode=%i dev=%d mode=%a owner=%U:%G' /data/local/tmp"
  echo
  local out="/tmp/cq_after_$(date +%H%M%S).png"
  echo "===== 截图（需你手动在 App 里触发检测）====="
  "$ADB" exec-out screencap -p > "$out" 2>/dev/null && echo "saved: $out"
}

case "${1:-}" in
  check)        cmd_check ;;
  kernel)       cmd_kernel ;;
  inode)        cmd_inode ;;
  inode-apply)  cmd_inode_apply "${2:-100}" ;;
  verify)       cmd_verify ;;
  *) sed -n '1,30p' "$0" ;;
esac

# --- TODO: 若要一并伪装 /proc/version（解决三路一致）----------------------------
# 1) 造底稿：cp /proc/version /data/local/tmp/fake_version
#    仅替换 "Linux version <release>" 段为 $STOCK_RELEASE，其余保持原样
#    （version 段必须与 set_uname 的 $STOCK_VERSION 逐字节相同，否则 uname -a 与文件互相打脸）
# 2) chmod 644，并确保 app 域可读（SELinux label 需可读，如 system_file；shell_data_file 应用读不到）
# 3) 重定向，uid_scheme 必须 >=2（0/1 覆盖不到 uid>=10000 的应用）：
#      ksu_susfs add_open_redirect /proc/version /data/local/tmp/fake_version 3
#      ksu_susfs add_open_redirect /proc/sys/kernel/osrelease .../fake_osrelease 3
#      ksu_susfs add_open_redirect /proc/sys/kernel/version    .../fake_kversion  3
# 4) 无 remove 命令，只能重启撤销；且 root/adb shell 仍看到真实值，
#    同一 shell 内 `uname -r` 与 `cat /proc/version` 会自相矛盾，测试时注意别自己踩。
