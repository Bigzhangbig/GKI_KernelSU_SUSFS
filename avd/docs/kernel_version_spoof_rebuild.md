# 内核版本伪装重编译记录 (stock version-string rebuild)

> 日期：2026-11-14 ｜ 上游：android14-6.1 @ 73a29528 (6.1.177) → 伪装 release `6.1.23-android14-4-00257-g7e35917775b8-ab9964412`
> 动机：春秋检测 4.6.3 报「伪装内核 / 检测到内核版本欺骗」——`uname(2)` 已被 SUSFS `set_uname` 伪装，但 `/proc/version`、`/proc/sys/kernel/{osrelease,version}` 仍泄露真实自编内核信息（见 [chunqiu_native_check_emulator_crash.md](./chunqiu_native_check_emulator_crash.md) 第五节）。
> 产物：`kernels/builds/20261114-verspoof/kernel-ranchu-verspoof.gz`（SHA-256 `ffe04819...d32011a`，14,540,172 B）

## 一、方案选型

调研结论（2026-11-14，VM `ubuntu` 源码树实测）：

1. 6.1 的版本装配链：`UTS_RELEASE` ← `include/config/kernel.release`（`KERNELVERSION` + `scripts/setlocalversion`）；`UTS_VERSION` ← `init/Makefile` 的 `filechk_uts_version`（`KBUILD_BUILD_VERSION`/`KBUILD_BUILD_TIMESTAMP`，失败时用计数器/当前时间）；`LINUX_COMPILE_BY/HOST` ← `scripts/mkcompile_h`（`KBUILD_BUILD_USER/HOST`）；`LINUX_COMPILER` ← `mkcompile_h` 的 `$(CONFIG_CC_VERSION_TEXT) + $(LD -v)`。`init/version-timestamp.c` 用这些宏装配 `init_uts_ns`（uname + `/proc/sys/kernel/osrelease|version` 的源）和 `linux_banner`（`/proc/version`、dmesg 首行的源）。
2. **全树 grep 证实**：SUSFS/KSU/vendor 代码只有 `KERNEL_VERSION(6,1,0)` 级别的检查，无 6.1.x 亚版本级分支 → 理论上可安全改 `SUBLEVEL`。
3. **最终采用更小爆炸半径的方案：不改 `SUBLEVEL`/`LINUX_VERSION_CODE`（保持 6.1.177），硬编码 `include/config/kernel.release`** —— 内核内部逻辑零变化，仅对外可见的四个路径变成 stock 串；顺带彻底绕开 `setlocalversion`（git 树历史残缺也不再有 `-dirty` 风险）。

## 二、补丁集（三处，全部已提交进 VM 树 `fd1a71e43`）

| 文件 | 改动 | 作用 |
| --- | --- | --- |
| `Makefile` `filechk_kernel.release` | `echo "6.1.23-android14-4-00257-g7e35917775b8-ab9964412"`（原为 `KERNELVERSION + setlocalversion`） | `UTS_RELEASE`/`init_uts_ns.release`/`/proc/sys/kernel/osrelease`/vermagic 全部 = stock release |
| `scripts/mkcompile_h` | `LINUX_COMPILER` 硬编码为 `Android (9796371, based on r487747) clang version 17.0.0 (...), LLD 17.0.0` | `/proc/version` 的编译器段（真实 clang 18.1.8 → stock clang 17 串） |
| `scripts/from_baseline.sh` | `KBUILD_BUILD_USER=build-user`、`KBUILD_BUILD_HOST=build-host`、`KBUILD_BUILD_VERSION=1`、`KBUILD_BUILD_TIMESTAMP="Mon Apr 17 20:50:58 UTC 2023"` | banner 的编译者段与 `UTS_VERSION`（`#1 SMP PREEMPT <timestamp>`） |

`git add -A && git commit`（排除内嵌 `KernelSU/` 仓库）使树干净——即使将来重开 `LOCALVERSION_AUTO` 也不会出现 `-dirty`。

补丁脚本：VM `/tmp/ver_spoof_patch.py`（精确替换 + 命中断言）。

## 三、构建与部署

- 增量构建：`cd ~/KernelSU_Action && ./build.sh build`（10 核 + ccache，约 5 分钟；`Image.gz` 在链接阶段即产出，BTF 收尾不影响产物）。
- 产物校验（VM 侧 + Mac 侧 sha256 一致）：
  - `out/include/config/kernel.release` = `6.1.23-android14-4-00257-g7e35917775b8-ab9964412`
  - `strings Image | grep "Linux version"` = **逐字节等于原厂 banner**
  - 镜像内残留 `6.1.177` / `harvey@ubuntu` 计数 = **0**
- 部署：`kernel-ranchu` 替换（旧内核备份为 `kernel-ranchu.bak.20261114-023123-preverspoof`），冷启动 `-no-snapshot-load`，12.8s boot completed。

## 四、上机验证（2026-11-14 02:31）

| 检查 | 结果 |
| --- | --- |
| `uname -a` | `Linux localhost 6.1.23-android14-4-00257-g7e35917775b8-ab9964412 #1 SMP PREEMPT Mon Apr 17 20:50:58 UTC 2023 aarch64` ✓（原生值，不再依赖 set_uname） |
| `/proc/version` | 逐字节 = 原厂串 ✓ |
| `/proc/sys/kernel/osrelease` | stock release ✓（此前泄露 `6.1.177-g5369054d2606-dirty`） |
| `/proc/sys/kernel/version` | `#1 SMP PREEMPT Mon Apr 17 20:50:58 UTC 2023` ✓（此前泄露真实构建时间 `#10 ... Nov 12 ... 2026`） |
| SukiSU root | `su -c id` = `uid=0(root) ... context=u:r:ksu:s0` ✓ |
| goldfish 三件套 | `/dev/goldfish_pipe_dprctd` / `goldfish_sync` / `goldfish_address_space` 齐全 ✓（图形栈正常） |
| 桌面渲染 | 正常（截图 `kernel_verspoof_boot_desktop.png`） |
| 春秋 4.6.3 复扫 | **「伪装内核」项消失**，异常 7 → 5；应用稳定运行无 guard 退出（截图 `chunqiu_verspoof_rescan_5anomalies.png` 等） |

复扫后剩余 5 项（均与内核版本无关）：`Miscellaneous Check(5)`、`Miscellaneous Check(8)`、`Tampered Attestation Key(31)`、`找到了 TEESimulator`（密钥模块自身痕迹，安装 TEESimulator/TrickyStore 的预期暴露）、`TEE 伪造(9)`。
注：本次运行未再出现 `Evil services` 与 `Trusted Attestation Key(21)`（侧信道类，运行间存在波动）；`找到了 TEESimulator` 为本运行新出现——模块痕迹类项随扫描轮次/模块状态波动，属正常。

## 五、注意事项

1. SUSFS `set_uname` 仍在生效（值与原生值相同，无冲突），保留作为兜底；如需关闭也一致。
2. `kernel.release` 硬编码后，`make kernelrelease`、MODLIB 目录名等也显示 stock 串——无功能影响。
3. vendor `.ko` 依旧因 `module_layout` CRC 不匹配无法加载（与此前一致，三件套必须内建，见 `vm_build_tree_layout.md`）。
4. `/proc/config.gz` 仍为 world-readable 且含 KSU/SUSFS 配置项——如需消除，需在构建时对 IKCONFIG 嵌入的 config 做脱敏（未实施，待办）。
5. 回滚：`cp kernel-ranchu.bak.20261114-023123-preverspoof kernel-ranchu` + 冷启动。
