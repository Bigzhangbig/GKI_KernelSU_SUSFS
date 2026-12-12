# AVD 专享 SukiSU + SUSFS 内核 GitHub Actions 编译与部署指南

本方案通过 GitHub Actions 自动化构建适用于 Android Studio 官方模拟器（AVD arm64-v8a）的定制 6.1 内核，直接将 VirtIO 驱动内建（Built-in），并深度集成 SukiSU-Ultra 与 SUSFS 模块，彻底解决驱动符号校验（`virtio_blk.ko` mismatch）问题。

---

## 1. 为什么必须将 VirtIO 设为 Built-in？

在 Android 模拟器（AVD Ranchu）上：
- 官方分发的 AVD 将 `virtio_blk.ko` 放在 `ramdisk.img` 中。
- 替换通用 GKI 会导致 `disagrees about version of symbol module_layout` 错误，导致无法挂载虚拟硬盘。
- **解法**：在内核源码编译时，通过配置将虚拟化块设备与总线驱动直接设为内建（`=y`）：
  ```ini
  CONFIG_VIRTIO=y
  CONFIG_VIRTIO_PCI=y
  CONFIG_VIRTIO_PCI_LEGACY=y
  CONFIG_VIRTIO_PCI_MODERN_DEV=y
  CONFIG_VIRTIO_BALLOON=y
  CONFIG_VIRTIO_BLK=y
  CONFIG_VIRTIO_NET=y
  CONFIG_VIRTIO_CONSOLE=y
  CONFIG_VIRTIO_INPUT=y
  CONFIG_DRM_VIRTIO_GPU=y
  CONFIG_GOLDFISH_PIPE=y
  CONFIG_GOLDFISH_SYNC=y
  CONFIG_GOLDFISH_BATTERY=y
  ```
  这样内核启动时就天然具备挂载 VirtIO 虚拟硬盘的能力，完全绕过对外部 `.ko` 驱动的依赖。

---

## 2. GitHub Actions 构建工作流说明

工作流定义位于 [`.github/workflows/build-kernel-avd.yml`](file:///.github/workflows/build-kernel-avd.yml)。

### 2.1 核心构建步骤
1. **源码同步**：
   使用 AOSP `repo` 工具拉取 Google 官方通用内核仓库 `common-android14-6.1` 分支（深度为 1，提升拉取速度）。
2. **源码级注入 SukiSU-Ultra**：
   通过官方安装脚本 `setup.sh` 将 SukiSU-Ultra 驱动与用户空间接口接入内核树。
3. **注入 SUSFS 补丁**：
   从 `susfs4ksu` 仓库（`gki-android14-6.1` 分支）拉取内核补丁集，修补 `fs/`、`include/linux/` 与 `KernelSU`，开启以下高强度隐匿特性：
   - `CONFIG_KSU_SUSFS=y`
   - `CONFIG_KSU_SUSFS_SUS_MOUNT=y`
   - `CONFIG_KSU_SUSFS_TRY_UMOUNT=y`
   - `CONFIG_KSU_SUSFS_OPEN_REDIRECT=y`
   - `CONFIG_KSU_SUSFS_SPOOF_UNAME=y`
4. **编译与产物输出**：
   调用 Google 官方 `build/build.sh` 配合预置 Clang-17 工具链执行构建，生成标准的未压缩内核镜像 `Image`。

---

## 3. 在 GitHub 上触发编译的操作步骤

1. **推送代码至 GitHub 仓库**：
   将本项目代码推送到你个人的 GitHub 仓库。
2. **手动触发 Action**：
   - 进入 GitHub 仓库的 **Actions** 标签页。
   - 在左侧选择 **Build SukiSU + SUSFS Kernel for AVD (Android 14)**。
   - 点击 **Run workflow**：
     - `AOSP Common Kernel Branch`: `android14-6.1`（默认）
     - `SUSFS Branch`: `gki-android14-6.1`（默认）
     - `Enable KernelPatch Module (KPM)`: `true`（默认）
   - 点击确认运行。
3. **下载构建产物**：
   - 构建完成后（通常耗时约 35~50 分钟），在任务页面底部的 **Artifacts** 区域下载 `avd-sukisu-susfs-kernel-arm64.tar.gz`。
   - 解压后即可得到定制内核镜像文件：`Image` 与 `kernel-ranchu`。

---

## 4. 在 Mac 上将定制内核应用到 AVD 模拟器

在宿主机 Mac 上，你可以选择以下任一方式使用新内核：

### 方式 A：启动参数直接指定（无侵入推荐）
无需替换 SDK 系统文件，直接在启动命令行通过 `-kernel` 参数传入定制内核：
```bash
emulator @Pixel_8_A14_PlayStore -kernel /path/to/downloaded/Image -no-snapshot-load
```

### 方式 B：替换系统镜像中的原装内核
将编译出的 `kernel-ranchu` 直接替换到 Android SDK 的系统镜像目录中：
```bash
# 备份原厂内核
cp /opt/homebrew/share/android-commandlinetools/system-images/android-34/google_apis_playstore/arm64-v8a/kernel-ranchu \
   /opt/homebrew/share/android-commandlinetools/system-images/android-34/google_apis_playstore/arm64-v8a/kernel-ranchu.stock.bak

# 替换为定制内核
cp /path/to/downloaded/kernel-ranchu \
   /opt/homebrew/share/android-commandlinetools/system-images/android-34/google_apis_playstore/arm64-v8a/kernel-ranchu
```

### 方式 C：修改 AVD 实例配置
在 `~/.android/avd/Pixel_8_A14_PlayStore.avd/config.ini` 中追加指定内核路径：
```ini
kernel.path = /Users/harvey/github/Android-Sim/kernel/Image
```

---

## 5. 验证 SukiSU 与 SUSFS 激活状态

启动模拟器后执行验证命令：
```bash
# 1. 验证内核版本与编译者信息
adb shell uname -a

# 2. 检查 SUSFS 内核节点
adb shell "ls -l /proc/susfs_*"

# 3. 检查 SukiSU Manager 客户端
# 打开 SukiSU-Ultra 客户端，状态应显示为 "已激活 / Working (GKI Mode)"

# 4. 验证 Root 权限
adb shell su -c "id"
# 返回: uid=0(root) gid=0(root) groups=0(root) context=u:r:su:s0
```
