# 上游 73a29528 (6.1.177) 内核构建记录

> 日期：2026-11-12
> 产物目录：`kernels/builds/20261112-2208-upstream-73a29528/`

## 一、上游追踪（注意正确分支）

- GitHub `aosp-mirror/kernel_common` **已被重置**：`android14-6.1` 主分支冻结在
  `498f91c17`（2025-02-06），而 `android14-6.1-2025-12`、`android14-6.1-lts` 等分支
  全部指向**空 commit** `648e1379`（"Android Common Kernel: Initial commit"，
  tree 为空树 `4b825dc6`）。**这些分支不可用。**
- 权威上游：`https://android.googlesource.com/kernel/common`，`android14-6.1` 主分支
  活跃，本次锁定 tip **`73a29528cf4d9297a39ec81393081a4192ac3783`**（2026-11-10，
  SUBLEVEL=177）。
- 下载方式：git 协议在本网络下常被 SSL 重置；改用 gitiles `+archive/<commit>.tar.gz`
  静态接口，经本机 aria2 (jsonrpc) 下载（codeload.github.com 的 tarball 流会被截断成
  217 字节，不可用）。
- 完整性：解包后 `git write-tree` = `49b2e73a26ce0f34a46ef90bd842db43819f7ba2`，
  与上游 tree 字段**逐字节一致**。以快照 commit `5369054d2` 导入（parent=旧 HEAD，
  消息记录上游身份）。

## 二、构建配置

| 项 | 值 |
| --- | --- |
| 源码 | googlesource android14-6.1 @ 73a29528（6.1.177） |
| Root | SukiSU-Ultra builtin @ 1cfa5734 |
| 隐藏 | SUSFS gki-android14-6.1 @ 69b8e73 |
| 图形 | goldfish v4 三件套内建（pipe/sync/address_space，obj-y） |
| 配置 | inputs/baseline/working.config 基线 + olddefconfig |
| 工具链 | VM 系统 clang 18.1.8 + LLD，ccache |
| release | `6.1.177-g5369054d2606-dirty` |

配置 drift 仅 6 项：新增 `ARCH_WANTS_DYNAMIC_TASK_STRUCT` /
`GKI_DYNAMIC_TASK_STRUCT_SIZE` / `GKI_TASK_STRUCT_VENDOR_SIZE_MAX=512` /
`ARM64_ERRATUM_4118414` / `CMDLINE_LOG_WRAP_IDEAL_LEN`；
移除 `MEMFD_ASHMEM_SHIM`（上游删除该符号，ashmem 本体 `CONFIG_ASHMEM=y` 仍在）/ `BT_HS`。

## 三、根因：KPM patch_linux 导致无法启动

**现象**：打了 KPM 的 Image.gz 启动后 adb 一直 offline（>180s），无任何串口输出。

**定位**（debugger 子代理 + 二进制交叉验证）：
- 未打 KPM 的原始 Image：adb 6.1s 上线、12.2s boot_completed=1。
- 打了 KPM 的 Image：入口跳转指令（offset 4-7）被 patch_linux 改写，指向末尾追加的
  1680 字节；但该追加段**几乎全零**（1680 字节仅 1 个非零字节，偏移 1536 处 0xAA）。
  入口跳转到全零区域 = 执行未定义指令，内核在 console 初始化前即死。

**结论**：SukiSU_patch 的 `patch_linux` 在 6.1.177 上生成了无效的 KPM 初始化代码段
（在 6.1.155 上正常）。这是 KPM 工具的版本兼容性问题，非上游源码/SUSFS/goldfish 问题。

**当前对策**：交付**未打 KPM** 的内核（`kernel-ranchu-nokpm.gz`）。
代价：无 KPM 模块热插拔能力。**KSU root 与 SUSFS 不受影响**（实测 `su -c id` =
`uid=0(root) context=u:r:ksu:s0`）。

## 四、有头模式测试（PASS）

`scripts/emu_headed_test.py kernel-ranchu-nokpm.gz`（带窗口，非 -no-window）：

| 检查 | 结果 |
| --- | --- |
| adb 上线 | 6s |
| boot_completed | 12s |
| 桌面渲染 | 正常（见 `desktop-headed-test.png`） |
| surfaceflinger | 运行中（pid 3415） |
| bootanim | stopped |
| su root | `uid=0(root) context=u:r:ksu:s0` |
| goldfish 节点 | 三件套齐全：pipe_dprctd(120) + sync(119) + address_space(118)，与 working 内核一致 |
| SELinux | Enforcing |
| 20s 稳定性 | 通过 |

## 五、产物与校验

| 文件 | 说明 | SHA-256 |
| --- | --- | --- |
| `kernel-ranchu-nokpm.gz` | **可启动内核（未打 KPM）** | `a6d24a943204d5c48c987f941ae7ee874be7f5b740408430dab0c3b5a17bbc7d` |
| `Image.nokpm` | 对应未压缩 Image | `80ce526ea370b2c9d4d9cb035d0e35bf672b0045b55ceed69922623831817704` |
| `kernel-ranchu.gz` / `Image` | KPM 故障对照（不可启动） | 见 builds 目录 |
| `desktop-headed-test.png` | 有头桌面截图 | — |
| `headed-test-results.txt` | 测试输出 | — |

## 六、已知差异 / 后续

1. **KPM 未启用**：待 SukiSU_patch 更新 patch_linux，或手动适配 6.1.177 后重打。
   复现 KPM：`cd ~/KernelSU_Action && ./build.sh kpm`，再 `cat Image | gzip -n -f -9 > Image.gz`。
2. **goldfish 三件套已确认齐全**：诊断脚本实测 `/dev/goldfish_address_space`(10,118)、
   `/dev/goldfish_sync`(10,119)、`/dev/goldfish_pipe_dprctd`(10,120) 均在，与 working 内核一致。
   （早期测试脚本误用连字符 `goldfish-address-space` 查询导致误报缺失，已修正为下划线。）
3. 重编未打 KPM 内核：`make O=out ARCH=arm64 LLVM=1 LLVM_IAS=1 CC=clang Image.gz`
   （在 kernel_workspace/android-kernel，PATH 加 ../clang/bin）。