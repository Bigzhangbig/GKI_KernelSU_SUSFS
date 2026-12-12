# Android-Sim: 安卓模拟器与内核深度定制研究

本仓库用于整理与沉淀安卓模拟器（Android Studio AVD、Cuttlefish、ReDroid 等）环境下，集成现代内核级 Root 与隐蔽方案（如 SukiSU-Ultra、KernelSU、SUSFS、KPM 等）的技术调研与工程指南。

## 核心文档与资源导航

- [**在安卓模拟器中使用 SukiSU GKI 内核深度调研报告**](./docs/sukisu_gki_emulator_research.md)
  - 核心原理与 GKI 2.0 / KMI 标准解析
  - Apple Silicon (ARM64) 宿主直接替换 `kernel-ranchu` 方案
  - x86_64 宿主 LKM 动态模块注入与 Ramdisk 补丁方案
  - Google Cuttlefish 与通用云容器模拟器集成
  - SUSFS 与 NoEmulator 内核级反模拟器/反 Root 检测协同
  - 故障排查与避坑指南 (16KB Page Size、Cold Boot 快照等)

- [**Android GKI 架构解密：真机 5.10 与 AVD 模拟器深度差异及版本选型指南**](./docs/gki_architecture_and_version_comparison.md)
  - 为什么真机 5.10 能无缝刷 GKI，而 AVD 模拟器会遇到 `virtio_blk.ko` 符号版本校验中断？
  - Android 14 vs 15 vs 16/17 在模拟器环境下的内核与反检测生态兼容性全面对比。
  - 为什么现阶段 Android 14 (6.1 内核) 是反检测与模块生态的最佳黄金版本。

- [**AVD 专享 SukiSU + SUSFS 内核 GitHub Actions 自动化编译指南**](./docs/avd_custom_kernel_ci.md)
  - 为什么必须在内核配置中将 VirtIO 驱动内建（Built-in，`=y`）。
  - GitHub Actions 自动化流水线配置说明（[`.github/workflows/build-kernel-avd.yml`](./.github/workflows/build-kernel-avd.yml)）。
  - 编译产物在 Mac 宿主机 AVD 上的三种挂载与无痛替换方法。
