# 上游源码快照输入

GitHub `aosp-mirror/kernel_common` 已被重置（`android14-6.1-2025-12`、`android14-6.1-lts`
等分支指向空 commit `648e1379` "Initial empty commit"，**不可用**）。
权威上游是 `https://android.googlesource.com/kernel/common`。

## 当前快照

| 项 | 值 |
| --- | --- |
| 分支 | `android14-6.1`（主分支，AVD android-34 对应内核家族） |
| 上游 commit | `73a29528cf4d9297a39ec81393081a4192ac3783`（2026-11-10） |
| 版本 | 6.1.177（tarball 内 Makefile 实测；查询期间上游又推进了 sublevel） |
| tarball | `kernel_common-73a29528.tar.gz`（228MB，不入库，见 SHA256SUMS） |
| 元数据 | `commit-73a29528.json`（gitiles ?format=JSON 原始响应） |

## 重新下载

git 协议在本网络下常被 SSL 重置；gitiles 的 `+archive` 静态接口稳定，走本机 aria2：

```bash
curl -s http://127.0.0.1:6800/jsonrpc -d '{"jsonrpc":"2.0","id":"k","method":"aria2.addUri",
  "params":["token:<rpc-secret>",
    ["https://android.googlesource.com/kernel/common/+archive/<commit>.tar.gz"],
    {"dir":"~/Downloads","out":"kernel_common-<short>.tar.gz","split":"1"}]}'
```

注意：`split=1`（gitiles 动态生成 archive，不支持 Range 分段）；
codeload.github.com 的 tarball 流在本网络下会被截断成 217 字节，不要用。

## 导入

```bash
KERNEL_DIR=$PWD/kernel_workspace/android-kernel \
  bash scripts/import_upstream_snapshot.sh \
  inputs/upstream/kernel_common-<short>.tar.gz inputs/upstream/commit-<short>.json
```

脚本验证解包后的 git 树哈希与上游 `tree` 字段逐字节一致，然后做快照 commit
（parent = 旧 HEAD，消息记录上游身份）。导入前自动备份旧 HEAD 到
`backup/pre-import-<date>` 分支；本地改动须先 `git diff` 存档。

导入后跑 `scripts/reapply_after_import.sh` 重放 KSU 接线 / SUSFS / 基线配置，
再 `./build.sh goldfish && ./build.sh build`。