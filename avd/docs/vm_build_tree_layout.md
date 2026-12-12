> 本文件是 OrbStack VM `ubuntu:~/KernelSU_Action/README_AVD.md` 的本地副本（2026-11-12 整理后）。
> VM 上的目录重排后入口统一为 `./build.sh`。

# KernelSU_Action — AVD (android-34 arm64) 内核构建树

在 OrbStack VM `ubuntu` 上重建 AVD 用的 SukiSU + SUSFS 内核。
基线配置来自**运行中内核自带的 ikconfig**，不是 profile 猜测——`olddefconfig` 后漂移应为 0 行。

## 入口

```bash
./build.sh check     # 只读校验：路径、脚本语法、out/ 状态（安全）
./build.sh build     # 增量编译，产出 out/arch/arm64/boot/Image.gz
./build.sh kpm       # 打 KPM 补丁并校验
```

从干净树全量复现（**prep 会清空 out/**，故需显式 FORCE）：

```bash
FORCE=1 ./build.sh prep && ./build.sh goldfish && ./build.sh build
```

`goldfish` 步骤不能省：上游 6.1 的 `goldfish_pipe.c` 声明 `PIPE_DRIVER_VERSION=2`，
而 emulator 37 只回 1，probe 直接 -EINVAL，graphics 栈全断。必须换成 `inputs/goldfish-port/` 里的 v4 驱动。

## 目录地图

| 路径 | 职责 | 归类 |
| --- | --- | --- |
| `build.sh` | 唯一入口，转发到 `scripts/from_baseline.sh` | 入口 |
| `scripts/from_baseline.sh` | 本地可复现构建（check/prep/goldfish/build/kpm） | 入口 |
| `scripts/{config,toolchain,source,kernelsu,patches,build,package,lib}.sh` | CI 与本地共用的 7 步子步骤 | 构建逻辑 |
| `config/config.env` | 主配置（**含 superkey，勿打印**） | 配置 |
| `config/*.env` | 各机型 profile（`CONFIG_ENV=config/xxx.env` 选用） | 配置 |
| `inputs/baseline/working.config` | 11-09 运行内核的 ikconfig 快照 = 唯一真值基线 | 输入 |
| `inputs/goldfish-port/` | goldfish v4 三件套（pipe / sync / address_space） | 输入 |
| `patches/legacy_ksu_hooks.sh` | 旧钩子补丁 | 输入 |
| `kernel_workspace/android-kernel/` | 内核源码（HEAD `498f91c17`，含 KSU/SUSFS 改动未提交） | 工作区 |
| `kernel_workspace/android-kernel/out/` | 编译产物与增量缓存（约 2.9G，**勿删**） | 工作区 |
| `kernel_workspace/{AnyKernel3,SukiSU_patch,susfs4ksu}/` | 打包模板与补丁源 | 工作区 |
| `kernel_workspace/clang/` | 7 个指向系统 clang 18.1.8 的软链 | 工具链 |
| `kernel_workspace/.ccache` | 404M，命中率仅 8.6%——**可删**，收益低（下次全量编译慢一点而已） | 可选清理 |
| `logs/build.log` | 历史 CI 日志（**不是** working 那次，仅存档） | 日志 |
| `boot/boot.img` | 首次 setup 的原厂 boot 镜像，回滚依据 | 归档 |

## 已知坑

- `-kernel` 只吃 `make` 产出的 `Image.gz`；手工 `gzip` 的 Image 会让 emulator 静默不启动（内核日志零行）。
- vendor 的 `goldfish_*.ko` / `virtio_blk.ko` 在任何自编内核下都因 `module_layout` 版本不符加载失败——原厂内核同样如此，不是故障信号。三件套必须内建。
- MCDR 无关，但同理：`/dev/goldfish_pipe*` 别删，删了 surfaceflinger 起不来。
