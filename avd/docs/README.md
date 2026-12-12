# AVD 模拟器内核研究与构建文档索引

本目录整理 Android Studio AVD（arm64 / x86_64）环境下集成 SukiSU-Ultra、SUSFS 与 Goldfish/VirtIO 内建驱动的技术调研、CI 实践与可复现构建记录。

## 核心文档与参考

- [**在安卓模拟器中使用 SukiSU GKI 内核深度调研报告**](./sukisu_gki_emulator_research.md)
  - GKI 2.0 / KMI 标准解析、Apple Silicon (ARM64) `kernel-ranchu` 替换方案与 x86_64 模拟器适配。
- [**Android GKI 架构解密：真机 5.10 与 AVD 模拟器差异及版本选型指南**](./gki_architecture_and_version_comparison.md)
  - `virtio_blk.ko` 符号校验问题分析，以及 Android 14 (6.1 内核) 选型依据。
- [**Android 14~17 模拟器模块兼容性矩与反检测对比**](./android_14_to_17_module_compatibility_matrix.md)
  - Zygisk Next、Shamiko、Tricky Store 等模块在各 AVD API 级别下的兼容性矩阵。
- [**AVD 专享 SukiSU + SUSFS 内核 GitHub Actions 自动化编译指南**](./avd_custom_kernel_ci.md)
  - 内建 VirtIO/Goldfish 驱动说明及工作流参考（[`.github/workflows/avd-aosp-ci.yml`](../../.github/workflows/avd-aosp-ci.yml)）。
- [**GitHub Actions CI 基础设施现代化实践**](./github_actions_runner_modernization.md)
  - 内核编译流水线依赖精简、缓存与大内存交换配置经验。
- [**当前 AVD 运行内核的编译来源考证**](./avd_working_kernel_build_provenance.md)
  - 从正常运行内核的 `ikconfig` 提取的基线配置与 7 步构建流水线考证。
- [**SUSFS 内核补丁移植与编译报错深度剖析**](./susfs_compilation_error_analysis.md)
  - SUSFS 2.4.0 移植至 Android 14 GKI 6.1 时的符号冲突与补丁修复方案。
- [**上游 `73a29528` SukiSU + SUSFS 重构与验证记录**](./upstream_73a29528_build.md)
  - SukiSU 上游提交在 AVD 6.1 下的构建验证与行为分析。
- [**内核版本与构建身份伪装重编译记录**](./kernel_version_spoof_rebuild.md)
  - 对齐原厂 `KBUILD_BUILD_*` 构建身份并在 `avd/scripts/from_baseline.sh` 中固化。
- [**VM 构建树目录布局说明**](./vm_build_tree_layout.md)
  - OrbStack Linux VM 中的工作区路径约定。
- [**Stock AVD 内核配置参考**](./stock_avd_kernel_config.txt)
  - 原厂 AVD 内核 `.config` 完整基线。
