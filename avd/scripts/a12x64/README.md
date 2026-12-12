# x86_64 AVD 内核（SukiSU-Ultra builtin + SUSFS）— android12-5.10

- 日期：2026-11-14；构建机：OrbStack VM `ubuntu`（aarch64，9 核 / 11G，clang 18.1.8，LLVM=1 LLVM_IAS=1 交叉编 x86_64）
- 构建树：VM `~/KernelSU_Action_a12x64`（由 a13x64 参考树复制改造，`build.sh` 已存本目录）

## 产物

| 文件 | 说明 |
| --- | --- |
| `kernel-ranchu-a12-5.10-x64-bzImage` | 18,653,344 B，`file` 识别为 `Linux kernel x86 boot executable, bzImage ... protocol 2.15 ... relocatable` |
| `.config.a12-5.10-x64` | 最终 `out/.config` 副本（olddefconfig 之后） |
| `kernel-ranchu-a12-5.10-x64-bzImage.sha256` | 见下 |
| `build.sh` | 实际使用的构建脚本（含 goldfish v2 官方驱动栈与 vsock 内建） |
| `logs/build-a12x64.log` | 完整构建日志 |
| `logs/qemu-smoke-tail80.log` | qemu 冒烟串口日志尾部 80 行（全量日志在 VM `~/KernelSU_Action_a12x64/logs/qemu-smoke.log`） |

- sha256: `bc97c9b1648ba239278e9b4bfc013e3d1d3381586bb86c2d2df3c6e6d82d4201`
- 版本串: `UTS_RELEASE "5.10.270"`（strings: `Linux version 5.10.270 (harvey@ubuntu) #3 ...`）

## 来源与版本

- 内核源码：googlesource gitiles 静态归档 `kernel/common +archive refs/heads/android12-5.10.tar.gz`（分支无 .git 元数据，故版本串无 `-android12-xxx` 后缀与 commit hash）。tarball sha256 `92047371e1fed64da3ec6e3bf82482d103f12999f044f615c389689582c3eaf4`（Mac aria2 jsonrpc 下载 → scp 进 VM）。
- SukiSU-Ultra（builtin 分支，depth=1）：commit `f9aa2fe`（"kernel: Fix 3.10 build and compile out KPM/cpu_spoof below 5.10"）。
- SUSFS：`gitlab.com/simonpunk/susfs4ksu` 分支 `gki-android12-5.10`，commit `5436438b5cc77f146e04f71070da153dabe17a9d`（"KernelSU: Sync with upstream"）。安装其 `fs/susfs.c`、`include/linux/*.h` 并打 `50_add_susfs_in_gki-android12-5.10.patch`（-p1）。**未打** `10_enable_susfs_for_ksu.patch`（SukiSU builtin 自带 SUSFS 支持，重复会冲突）。

## 配置

`gki_defconfig` → 追加 `inputs/ranchu-overlay.txt` + `inputs/ksu-fragment.txt` → `olddefconfig`（ranchu 原理：原厂 x86_64 GKI 内核驱动全在 vendor.img 模块里，自编内核 module_layout 不匹配，必须内建 virtio/goldfish/virtio-gpu 等）。

最终关键项（`out/.config` grep 验证）：
- `CONFIG_KSU=y` + `CONFIG_KSU_FEATURE_ADBROOT=y`；`CONFIG_KSU_SUSFS=y` 及 SUS_PATH/SUS_MOUNT/SUS_KSTAT/SPOOF_UNAME/ENABLE_LOG/HIDE_KSU_SUSFS_SYMBOLS/SPOOF_CMDLINE_OR_BOOTCONFIG/OPEN_REDIRECT/SUS_MAP/PRIORITY_UID_FILTER 全 `=y`
- `# CONFIG_KPM is not set`（fragment 中显式 `CONFIG_KPM=n`）
- `CONFIG_COMPAT=y`、`CONFIG_LTO_NONE=y`、virtio/goldfish 三件套/DRM_VIRTIO_GPU/MAC80211_HWSIM/VIRT_WIFI 内建
- `CONFIG_ND_VIRTIO`、`CONFIG_GOLDFISH_BATTERY`、`CONFIG_VIRTIO_SND` 在 5.10 ACK 树不存在（olddefconfig 丢弃，符合预期）

## goldfish 移植

整目录替换 `drivers/platform/goldfish/`（`inputs/goldfish-port/` 三件套含自带 Kconfig/Makefile）：上游 5.10 `goldfish_pipe` 声明 `PIPE_DRIVER_VERSION=2`，emulator 37 只回 1 → probe 失败；v4 移植版可协商版本，且其 Kconfig 才有 `GOLDFISH_SYNC`/`GOLDFISH_ADDRESS_SPACE` 符号。

## 相对 a13x64 原型的构建修复（三处）

1. `MAKEARGS` 增加 `CROSS_COMPILE=x86_64-linux-gnu-`：android12-5.10 树**没有** `scripts/Makefile.clang`（android13-5.10 有回移），v5.10 风格顶层 Makefile 只在设置 `CROSS_COMPILE` 时才注入 `--target`；不设则 clang 用宿主 aarch64 triple，`-mcmodel=kernel` 报错死于 `scripts/mod/empty.o`。
2. `inputs/ranchu-overlay.txt` 追加 `CONFIG_COMPAT=y`：SukiSU `kernel/runtime/ksud.h` 在 `#ifdef CONFIG_COMPAT` 下使用 `compat_uptr_t`/`compat_ptr`。
3. SukiSU `kernel/runtime/ksud.h` 补 `#include <linux/compat.h>`：x86_64 5.10 的包含链不会间接拉入 asm/compat.h（arm64 生产树可编过纯属其他头间接引入）；纯编译修复，不改语义。

另：a13x64 参考树自身的旧构建（后台 PID 745492）在本次执行前已自行死亡于同一 ksud.h include 问题（`compat_uptr_t` 5 errors），无残留进程，未产出 bzImage，未留档。a13x64 树本身未做任何修改。

## 验证与冒烟

- 静态验证：`file` bzImage 识别正常；`strings` 含 `SukiSU`、`susfs`、`Linux version 5.10.270`；config grep 如上；sha256 见上。
- qemu 冒烟（TCG，aarch64 宿主模拟 x86_64，允许范围内的裸内核测试）：
  `qemu-system-x86_64 -M pc -smp 2 -m 2048 -nographic -no-reboot -kernel kernel-ranchu-a12-5.10-x64-bzImage -append "console=ttyS0 earlyprintk=serial"`
  结果：内核完整启动（earlyprintk、SMP 2 vCPU bring-up、设备枚举、ramdisk 扫描），0.871s 停在
  `Kernel panic - not syncing: VFS: Unable to mount root fs on unknown-block(0,0)`
  —— 无根文件系统时的预期终点（与 "No working init found" 同类），非早期死亡/重启循环。冒烟通过。

## NAS 交付与实机验证

- 镜像交付：`x86_64-34_r14_playstore.zip`（1,510,752,654 B）+ `.sha256` 侧车 → `n97:/volume1/Download/android-avd-images/`（`scp -O`，先 `rm -f` 远端旧文件避免部分残留）。
  - 远端 `sha256sum` = `22e7797a7e14d346bc6ed867d84ed423beaf4364db567edaa97f85a99558cf80`，逐字一致。
- 内核交付：`kernel-ranchu-a12-5.10-x64-bzImage`（18,653,344 B）+ `.sha256` 侧车 → `n97:/volume1/Download/android-avd-images/`（`scp -O`）。
  - 远端 `sha256sum` = `bc97c9b1648ba239278e9b4bfc013e3d1d3381586bb86c2d2df3c6e6d82d4201`，校验 OK。
- **Android 12 实机验证证据（n97 KVM 环境）**：
  - 引导耗时：`Boot completed in 32921 ms`，`sys.boot_completed=1`
  - 内核信息：`Linux localhost 5.10.270 #3 SMP PREEMPT Mon Nov 16 00:02:26 CST 2026 x86_64`
  - 图形渲染：`hwcomposer-2-3` 稳定运行（0 崩溃退出），SurfaceFlinger 正常，1080x2400 桌面渲染完成
  - ADB 通信：`emulator-5554 device` 在线
  - 关键特性：SukiSU 内核钩子与 SUSFS v2.4.0 均成功初始化，Google Play 与 GMS 核心就绪

## 已知差异 / 遗留风险

- 版本串为 `5.10.270`，与原厂 AVD 内核（`5.10.x-android12-...-g<hash>`）不一致；AVD 的 ro.kernel.version 之类只显示版本，emulator 不校验 bzImage 版本串，可正常加载。
- KSU_VERSION 数字为回退值（depth=1 克隆无 git 历史 → Makefile fallback 13000；`KSU_VERSION_FULL` 为 unknown@unknown），不影响功能。
- 无 `CONFIG_VIRTIO_SND`（5.10 ACK 无此选项）→ AVD 声音哑。
- `ND_VIRTIO`/`GOLDFISH_BATTERY` 缺失（5.10 ACK 树不存在）→ 不影响 AVD 基本启动。
- qemu 冒烟仅验证内核能自解压、初始化到挂根；不等于真机 AVD（emulator + ranchu + vendor.img）启动验证，需以 emulator 实测为准。
- SUSFS 为 gki-android12-5.10 分支（KernelSU Sync commit），与 SukiSU builtin 的 SUSFS 接口版本以两仓库当前 tip 为准，未做逐符号兼容性核对（构建+链接通过）。

## 复现

```
# Mac 下载 → VM
curl -s http://127.0.0.1:6800/jsonrpc -d '{"jsonrpc":"2.0","id":"1","method":"aria2.addUri","params":[["https://android.googlesource.com/kernel/common/+archive/refs/heads/android12-5.10.tar.gz"],{"dir":"/tmp/kbuild-src","out":"android12-5.10.tar.gz","max-connection-per-server":"8","split":"8"}]}'
scp /tmp/kbuild-src/android12-5.10.tar.gz ubuntu@orb:KernelSU_Action_a12x64/
# VM 内
cd ~/KernelSU_Action_a12x64 && ./build.sh all
```
