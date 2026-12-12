# GKI_KernelSU_SUSFS

统一管理的 Android 内核构建工作区（合并原 `GKI_KernelSU_SUSFS` 与 `KernelSU_Action`），保留两套分支的完整 Git 历史。

## 仓库结构

- [`k50/`](k50/README.md) — **Redmi K50 (`rubens`) Android 12 GKI `5.10.209` (2024-05 / r13)**
  - 当前固定基线（[`k50/release-target.json`](k50/release-target.json) / [`k50/base-release-target.json`](k50/base-release-target.json)）：
    - `SukiSU`: `4bec532dd447e2852aa8932afa768255350c103a` (`v4.3.0-r2` / `30007` / UAPI `6` / features `17`)
    - `susfs4ksu`: `b171b24ba026cd9e66f7f99b7ea4852d1bf9c916` (`2.4.0`)
    - `SukiSU_patch`: `4ee085a39e3c95e44c9cac7af040e83bf926e6fa`
    - `KSTAT` inode 生命周期补丁 + `zram/lz4kd/lz4k_oplus`
- [`avd/`](avd/README.md) — **Android Studio AVD 模拟器内核（A14 6.1 arm64 + A13/A12 x86_64）**
  - A14 6.1 `from_baseline` 入口：[`avd/build.sh`](avd/build.sh)、[`avd/scripts/from_baseline.sh`](avd/scripts/from_baseline.sh)（含 `KBUILD_BUILD_*` 原厂身份与 Goldfish v4 栈）
  - 通用 CI 入口与配置：[`avd/build_local.sh`](avd/build_local.sh)、[`avd/config/`](avd/config)
  - x86_64 配方与模拟器验证工具：[`avd/scripts/a12x64/`](avd/scripts/a12x64)、[`avd/scripts/a13x64/`](avd/scripts/a13x64)、[`avd/scripts/tools/`](avd/scripts/tools)
  - AVD 技术文档索引：[`avd/docs/README.md`](avd/docs/README.md)
- [`.github/workflows/`](.github/workflows) — 独立模块化的 CI/CD 工作流
  - K50：`k50-pinned-build.yml`、`k50-kernel-build.yml`、`k50-release-check.yml`、`container-publish.yml`
  - AVD：`avd-build-kernel.yml`、`avd-ci.yml`、`avd-aosp-ci.yml`

## 本地校验命令

```bash
# K50 配方校验与离线单元测试
cmp k50/base-release-target.json k50/release-target.json
python3 -m unittest discover -s k50/tests -v

# AVD 配置与脚本语法检查
(cd avd && for f in config.env config/*.env; do CONFIG_ENV="$f" bash scripts/config.sh >/dev/null && echo "OK: $f"; done)
```
