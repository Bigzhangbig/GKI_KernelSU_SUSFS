# 当前 AVD 运行内核的编译来源考证

> 调研时间：2026-11-12
> 对象：`/opt/homebrew/share/android-commandlinetools/system-images/android-34/google_apis_playstore/arm64-v8a/kernel-ranchu`

## 一、结论先说

当前能让 Pixel_8_A14_PlayStore 正常进桌面的内核，是 **2026-11-09 本地编译、11-09 21:57 部署** 的产物，来源文件为：

```
kernels/a14-sukisu-working/kernel-ranchu-sukisu-susfs-a14-6.1.155-g498f91c17b08-dirty-20261109-WORKING-boots-desktop.gz
```

| 属性 | 值 |
| --- | --- |
| 部署文件 SHA256 | `f3dc9231eb2741ca…` |
| 文件大小 | 14,473,234 B |
| 解压后 Image SHA256 | `e9de2ca80dcdf7a7…` |
| 解压后大小 | 36,104,704 B |
| `uname -r` | `6.1.155-g498f91c17b08-dirty` |
| linux_banner | `Linux version 6.1.155-g498f91c17b08-dirty (harvey@ubuntu) (Ubuntu clang version 18.1.8 (20ubuntu8), Ubuntu LLD 18.1.8)` |
| 内核源码 | `aosp-mirror/kernel_common @ android14-6.1`，commit `498f91c17` |
| 编译器 | VM 系统 clang **18.1.8 (20ubuntu8)** + LLD 18.1.8（apt 包，不是 AOSP prebuilt） |
| Root 方案 | SukiSU-Ultra `builtin` @ `1cfa573`，`v4.3.0-r2`，内建编译 |
| 隐藏方案 | SUSFS **v2.4.0**，`susfs4ksu` 分支 `gki-android14-6.1` |
| KPM | 开启（Image 经 `patch_linux` 二次改写） |
| 构建入口 | `~/KernelSU_Action/build_local.sh`（7 步流水线） |

## 二、身份是怎么钉死的

三步互相独立的证据，全部对得上：

1. **哈希链**：SDK 里的 `kernel-ranchu` 与 `kernels/a14-sukisu-working/…gz` 的 SHA256 完全相同（`f3dc9231…`），且与 11-09 15:58 的备份 `kernel-ranchu.bak.20261109155806` 也完全一致 → 部署后从未被改动。
2. **排除法**：`kernels/builds/` 下三个 11-12 产物（`43ab2e82` / `7f772775` / `96b2d01a`）与 `a14-sukisu-builtin/Image`（`07088977`）的哈希**都不等于**运行内核解压后的 `e9de2ca8` → 运行内核不是这些构建中的任何一个。
3. **内嵌配置**：运行内核带 `CONFIG_IKCONFIG=y`，在 Image 偏移 `0x10e3658` 处有一份 gzip 压缩的 `.config`（205,912 B / 7,585 行）。直接解出来，即第三节表格 —— 这不是猜测，是内核自己记录的构建配置。

> 顺带一个坑：`kernels/a14-sukisu-builtin/` 里那对 `Image` + `kernel-ranchu-…dirty-20261109.gz` 对应的其实是 `archive/…-bootable-nographics`，**进不了桌面**。目录名容易误导，只有 `a14-sukisu-working/` 里那份才是真正跑起来的。

## 三、真实构建配置（从运行内核 ikconfig 提取）

以下逐项来自内核内嵌 `.config`，非推测。

| 类别 | 配置项 | 值 | 意义 |
| --- | --- | --- | --- |
| 版本 | `CONFIG_LOCALVERSION` | `""` | 不追加自定义后缀 |
| | `CONFIG_LOCALVERSION_AUTO` | `y` | 树脏则追加 `-dirty` |
| 虚拟化 | `CONFIG_VIRTIO` / `_PCI` / `_PCI_LEGACY` | `y` | 必须内建，`=m` 在 AVD 里 insmod 会撞 KMI 符号校验 |
| | `CONFIG_VIRTIO_BLK` / `_NET` / `_CONSOLE` / `_INPUT` | `y` | AVD 的磁盘/网络/串口/输入 |
| | `CONFIG_VIRTIO_MMIO` / `_CMDLINE_DEVICES` | `y` | 部分设备走 MMIO 而非 PCI |
| | `CONFIG_VIRTIO_VSOCKETS` | `y` | adb/host 通信通道 |
| | `CONFIG_DRM_VIRTIO_GPU` | `y` | 图形栈根节点 |
| Goldfish | `CONFIG_GOLDFISH` | `y` | `drivers/platform/goldfish` 总开关（gki_defconfig 默认关） |
| | `CONFIG_GOLDFISH_PIPE` | `y` | 内建 `drivers/platform/goldfish/goldfish_pipe.c`；实测运行内核 `/dev/` 下的节点名为 `goldfish_pipe_dprctd`(10,120)，**没有** `/dev/goldfish_pipe` |
| | `CONFIG_KEYBOARD_GOLDFISH_EVENTS` | `y` | 模拟器输入事件 |
| | `CONFIG_BATTERY_GOLDFISH` / `CONFIG_RTC_DRV_GOLDFISH` | `y` | SystemUI 健康/时钟 |
| | `CONFIG_SERIO_AMBAKMI` | `y` | 键盘控制器 |
| Root | `CONFIG_KSU` | `y` | 内建（builtin 模式），非 LKM |
| | `CONFIG_KSU_FEATURE_ADBROOT` | `y` | `adb root` 可用 |
| | `CONFIG_KPM` | `y` | 内核模块热插拔（需完整 kallsyms） |
| 隐藏 | `CONFIG_KSU_SUSFS` + 10 个子项 | `y` | SUS_PATH / SUS_MOUNT / SUS_KSTAT / SPOOF_UNAME / ENABLE_LOG / HIDE_KSU_SUSFS_SYMBOLS / SPOOF_CMDLINE_OR_BOOTCONFIG / OPEN_REDIRECT / SUS_MAP / PRIORITY_UID_FILTER |
| 基础设施 | `CONFIG_KALLSYMS_ALL` | `y` | KPM 运行时解析符号的前提 |
| | `CONFIG_OVERLAY_FS` | `y` | 模块挂载与 system 写入 |
| | `CONFIG_MODULES` / `CONFIG_KPROBES` / `CONFIG_KRETPROBES` | `y` | hook 与 LKM 生态 |
| | `CONFIG_TMPFS_XATTR` / `CONFIG_TMPFS_POSIX_ACL` | `y` | SUSFS 重定向所需 |
| | `CONFIG_LTO_NONE` | `y` | **未开 LTO**（不是 thin/full） |
| | `CONFIG_DEBUG_INFO_BTF` | `y` | pahole 生成 BTF |
| | `# CONFIG_CC_WERROR is not set` | — | 上游告警不致中断构建 |

## 四、编译流水线（7 步）

入口 `~/KernelSU_Action/build_local.sh`，每步通过 `/tmp/github_env` 文件把变量传给下一步（模拟 GitHub Actions 的 `$GITHUB_ENV` 语义，便于本地与 CI 共用同一套脚本）。

```
1 config.sh     读 config/avd-a14-sukisu-builtin-susfs.env → 展开默认值 → 校验
2 toolchain.sh  clang 获取（本次走 CUSTOM_CLANG_SOURCE=system，直接用 VM 里的 clang-18）
3 source.sh     git clone aosp-mirror/kernel_common @ android14-6.1
4 kernelsu.sh   跑 SukiSU 的 kernel/setup.sh → 克隆到 KernelSU/ → 切 builtin → 软链 drivers/kernelsu
5 patches.sh    susfs4ksu @ gki-android14-6.1 → 拷源码 + 打 6.1 补丁 + 依 Kconfig 启用 11 个 SUSFS 选项
6 build.sh      prepare_defconfig（注入 KSU/SUSFS/VIRTIO/GOLDFISH/OVERLAYFS/KPROBES）
                → make gki_defconfig → make -j$(nproc) LLVM=1 LLVM_IAS=1
                → check_output：pahole 补 BTF → patch_linux 打 KPM
7 package.sh    组装 AnyKernel3（BUILD_BOOT_IMG=false，不出 boot.img）
```

关键细节：

- **defconfig 是"原版 + 增量"**：`KERNEL_CONFIG=gki_defconfig` 先复制成 `defconfig.orig`，然后在原文件上逐项 `kconf_set`，最后 `diff -u` 打印全部改动，可审计。
- **`EXTRA_DEFCONFIG` 是 AVD 适配的核心**：`CONFIG_VIRTIO*=y`、`CONFIG_GOLDFISH=y`、`CONFIG_GOLDFISH_PIPE=y` 全在这一个变量里。上游 `gki_defconfig` 里 GOLDFISH 是关闭的，不显式打开就没有 `/dev/goldfish_pipe`。
- **`-dirty` 的来源**：SUSFS/KSU 补丁改了 60 个 tracked 文件，`LOCALVERSION_AUTO=y` 于是把 `-dirty` 追加进 release。`KERNEL_NAME` 为空 → 没有触发 `setlocalversion` 改造，所以后缀保留下来。
- **产物转换**：`out/arch/arm64/boot/Image` → `Image.gz`（`GZIP` 步骤）→ 改名为 `kernel-ranchu`。gz 头为 `mtime=0 / XFL=2`，即无时间戳的最大压缩；内层就是纯 Image，无任何额外封装。传输到 Mac 时必须走 base64 或 `scp`，直接二进制重定向会破坏 gz 流。

## 五、与 11-12 三次重建的精确差异

把四次构建的内嵌 config 逐行 diff，差异少得惊人 —— 问题不在大面积配置，只在几行：

| 配置项 | working (11-09) | 1425 (ksu 1cfa573) | 1553 (gfport) |
| --- | --- | --- | --- |
| `CONFIG_SERIO_AMBAKMI` | **y** | not set | **not set** |
| `CONFIG_KEYBOARD_GOLDFISH_EVENTS` | **y** | not set | y |
| `CONFIG_BATTERY_GOLDFISH` | **y** | not set | y |
| `CONFIG_RTC_DRV_GOLDFISH` | **y** | not set | y |
| `CONFIG_GOLDFISH_SYNC` | not set | not set | **y** |
| `CONFIG_GOLDFISH_ADDRESS_SPACE` | not set | not set | **y** |
| `CONFIG_KSU` / SUSFS / KPM | 相同 | 相同 | 相同 |
| Image 大小 | 36,104,704 | 35,225,600 | 36,106,384 |

- **1425** 少了 4 个 goldfish 外设（键盘/电池/RTC/SERIO），Image 直接小 0.88 MB。
- **1553**（`gfport`）补齐了大部分，但 `SERIO_AMBAKMI` 仍为 not set，同时新增了 `goldfish_sync` / `goldfish_address_space` 两个驱动。
- 三次构建的 `CONFIG_LOCALVERSION`、LTO、KSU、SUSFS 全部一致 → 差异纯粹来自 defconfig 处理顺序，而非版本升级。

> 注意一处**不矛盾但容易误读**的地方：working 的 config 里 `CONFIG_GOLDFISH_SYNC` / `CONFIG_GOLDFISH_ADDRESS_SPACE` 是 not set，但 11-12 实测运行内核的 `/dev/` 下这两个节点（10,118 / 10,119）确实存在。说明 AVD 里这部分设备并非全部由内核内建提供，vendor ramdisk 里的 `.ko` 也在起作用 —— 判断"某个 goldfish 能力从哪来"时不能只看内核 config。

`1156` 那版唯一额外差异是 `KSU` 从 `1cfa5734` 换到 `6076949f`，需要额外打 `0001-fix-policydb-typo.patch` 才能过 clang。

## 六、复现配方

要编出一个行为等价的运行内核，最少需要：

1. 源码 `aosp-mirror/kernel_common` @ `android14-6.1`，HEAD 落在 `498f91c17`（否则 release 串变化，`avd_hide` 的 `set_uname` 目标 `6.1.23-android14-4-00257-g7e35917775b8-ab9964412` 需重新校准）。
2. SukiSU-Ultra `builtin` @ `1cfa573`（`v4.3.0-r2`）。
3. SUSFS `v2.4.0` @ `gki-android14-6.1`，11 个 Kconfig 子项全开。
4. `EXTRA_DEFCONFIG` 必须含下述**完整**集合（当前 `config/avd-a14-sukisu-builtin-susfs.env` 已丢失 GOLDFISH 两项）：

```
CONFIG_VIRTIO=y CONFIG_VIRTIO_PCI=y CONFIG_VIRTIO_PCI_LEGACY=y
CONFIG_VIRTIO_PCI_MODERN_DEV=y CONFIG_VIRTIO_MMIO=y CONFIG_VIRTIO_MMIO_CMDLINE_DEVICES=y
CONFIG_HW_RANDOM_VIRTIO=y CONFIG_VIRTIO_VSOCKETS=y CONFIG_VIRTIO_VSOCKETS_COMMON=y
CONFIG_VIRTIO_BALLOON=y CONFIG_VIRTIO_BLK=y CONFIG_VIRTIO_NET=y CONFIG_VIRTIO_CONSOLE=y
CONFIG_VIRTIO_INPUT=y CONFIG_DRM_VIRTIO_GPU=y
CONFIG_GOLDFISH=y CONFIG_GOLDFISH_PIPE=y
CONFIG_KSU_SUSFS=y ... (10 子项)
CONFIG_TMPFS_XATTR=y CONFIG_TMPFS_POSIX_ACL=y
```

5. 工具链：Ubuntu clang/LLD 18.1.8（系统包）。注意 `CLANG_BRANCH=main-kernel-build-2024` / `CLANG_VERSION=r510928` 这两个字段**在当前 profile 里并未生效** —— 实际走的是 `CUSTOM_CLANG_SOURCE=system`。

## 七、证据缺口（诚实标注）

- **working 内核的原始 `build.log` 已丢失**。现存 `~/KernelSU_Action/build.log` 的 banner 是 `kernelsu-action@Github-Action`，而运行内核是 `harvey@ubuntu`，且日志里 `ls` 的 Image 时间戳对不上 → 该日志属于另一次构建，不是 working 这次。
- 由此推断 working 内核**很可能绕过了 `build.sh` 的 `KBUILD_BUILD_USER/HOST` 导出**（手工 make 或环境变量预先设置），但无法进一步确证具体命令。
- working 的 `Image` 本体（`e9de2ca8`）在本地和 VM 都已不存在，仅存 gz 封装。要重新取得干净的 Image 只能解压。
- 11-12 三次构建的 `validation` 结论（`no_graphics` / panic）依赖 `boot_completed` 与 surfaceflinger 日志，非本次调研范围。

## 八、对后续工作的直接启示

1. **改 defconfig 前先 diff 运行内核的 ikconfig**。本次三个"失败变体"与成功版只差 1-4 行配置，靠肉眼比对 profile 文件是看不出来的 —— profile 里根本没写这些项，它们是 `gki_defconfig` 的默认值，被别的 `kconf_set` 顺手改掉了。
2. **`config/avd-a14-sukisu-builtin-susfs.env` 已不能复现成功构型**（缺 `CONFIG_GOLDFISH` / `CONFIG_GOLDFISH_PIPE`）。要留档应把第三节的 ikconfig 关键项固化成一个 `working.config.snapshot`。
3. `SERIO_AMBAKMI` 在两次重建里都掉了，值得单独查是哪一步 `kconf_*` 覆盖掉的。

## 九、补记：重编译为什么会"搞坏图形"（2026-11-12 晚实测）

按第三～五节的结论重编一遍（`.config` 与 working **0 行漂移**、Image 大小与 working 内层完全一致 36,104,704 B），**依然进不了桌面**。所以配置不是唯一变量 —— 真正卡住的是**源码层面的 goldfish 驱动版本**。

依次做的五个变体，每步只改一个因素：

| 版本 | 改动 | 现象 |
| --- | --- | --- |
| v1 | 仅还原 `.config` | `/dev` 下无任何 goldfish 节点，`/sys/class/drm` 只有 `version` |
| v2 | 上游驱动 `miscdev->name` 改为 `goldfish_pipe_dprctd` | 节点出现（10,120），但 probe 返回 `-EINVAL` |
| v3 | 放宽版本检查为 warn | 节点在，但 EGL 报 `HostConnection: Failed to connect to host (QemuPipeStream)` |
| v4 | 补 `goldfish_sync` + `goldfish_address_space`（obj-y 内建） | 三节点齐全，EGL 仍失败 |
| v5 | `goldfish_pipe.c` 换 2024 版（v4 协议） | **版本协商通过，6s 进桌面** |

### 根因

`drivers/platform/goldfish/goldfish_pipe.c` 的 probe 里有一处版本握手：

```c
writel(PIPE_DRIVER_VERSION, base + PIPE_REG_VERSION);
dev->version = readl(base + PIPE_REG_VERSION);
if (WARN_ON(dev->version < PIPE_CURRENT_DEVICE_VERSION))
        return -EINVAL;                      // 实测日志: host pipe version 1 below 2
```

上游 6.1 版驱动声明 `PIPE_DRIVER_VERSION=2`、要求 host ≥ 2，但 emulator 37.2.13 的 pipe 设备只回 **1**，于是 probe 直接失败，一个节点都不注册。2024 版驱动改用 `PIPE_V2_REG_VERSION` 并声明 `DRIVER_VERSION=4`，握手才通过。

因此「重编译搞坏图形」的本质不是配置漂移，而是**上游那份 goldfish_pipe.c 与 emulator 版本不配套**。working 内核里装的是配套版本（`/dev/goldfish_pipe_dprctd` + v4 协议），一旦树被 `git checkout` 还原就丢了。

### 另外两条实测事实

- **vendor 的 `goldfish_*.ko` 在 working 内核下同样加载失败**（`disagrees about version of symbol module_layout`，连 `virtio_blk`、`rfkill` 都失败）。所以三件套**必须内建**，不能指望模块；这也说明"模块加载失败"不是故障判据。
- `goldfish_address_space` 是 **PCI 驱动**，在 working 内核里于 `0000:00:0b.0` 上 probe 成功。它和 `goldfish_sync` 在 working 的 `.config` 里**没有任何 `CONFIG_*` 开关** —— 说明 baseline 树是通过 `Makefile` 的 `obj-y` 无条件编进去的。复现时必须照做，否则 `olddefconfig` 会把多出来的开关丢掉。

复现脚本：VM 上 `./build.sh`（转发 `scripts/from_baseline.sh`），`prep` → `goldfish` → `build`。目录地图见 `README_AVD.md`。

