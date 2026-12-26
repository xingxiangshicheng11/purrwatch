# N5 实板验收证据索引

> 证据文件当前仅保存在本机临时目录 `C:\Users\郭\AppData\Local\Temp\opencode\`（以及被 `.gitignore` 忽略的 `firmware/bearpi-hm-nano2/build/`）。**这些文件未进入 Git，不得将临时日志、真实配置、数据库文件、Token 或无关日志复制进仓库。** 本索引只记录路径与结论对应关系；数据库证据来自本地运行库 `A:\桌面\purrwatch\data\purrwatch.db`（同样不提交）。

## 1. 实板验收证据

| 结论 | 证据文件（临时目录下） | 关键结果 |
|---|---|---|
| N5-C IA1 启动联网、1Hz、字段隔离、5min 连续运行 | `n5c_a_boot.log`、`n5c_ia1_5min.log`、`n5c_ia1_5min_summary.txt` | 330 条 N4/tx，间隔 1.0000s，QMAX=0，drop=0，`ts_ms` 单调；后端累计新增 499 条；原烧录固件 SHA-256 `fa5b3fe390abc630a4eb3bb02da5b5822cdc71aa7879988a518177350225a7d3` |
| N5-C IA1 热点恢复 | `n5c_d_hotspot_recovery.log`、`n5c_d_hotspot_recovery2.log`、`n5c_d_hotspot_recovery2_summary.txt` | `SAW_DISCONNECT=True`，`RECONNECT_ONLINE=True`，17.02s 恢复，恢复后 5 条 tx |
| N5-C IA1 Mosquitto 重启恢复 | `n5c_e_mosquitto_restart.log`、`n5c_e_mosquitto_restart_summary.txt`、`n5c_mosquitto_full.log`、`n5c_backend_full.log` | Broker 重启后 9.72s 内恢复 ONLINE 与 8 条 tx |
| N5-D1 IS1 启动、联网、PIR 触发、字段隔离 | `n5d_is1_boot.log`、`n5d_is1_run.log`、`n5d_is1_run_summary.txt` | `[N4] board=IS1`、`node=pir-01`；复位后 76 条样本（seq 1–76），PIR `IDLE 72 / MOTION 4`，tx 中 `pir_motion true 4/false 72`，其他字段 null；后端累计 248 条（true 9） |
| N5-D1 IS1 热点恢复 | `n5d_is1_d_recovery.log`、`n5d_is1_d_recovery_summary.txt` | 79.49s 恢复 ONLINE；退避 2→4→8→16→30s；drops 累计 51；恢复后连续 tx |
| N5-D1 IS1 Mosquitto 重启恢复 | `n5d_is1_e_mosq_restart.log`、`n5d_is1_e_mosq_restart_summary.txt` | 4.22s ONLINE，10.12s 内 8 条 tx |
| N5-D1 SF1 启动、联网、MQ-2 ADC、字段隔离 | `n5d_sf1_boot.log`、`n5d_sf1_run.log`、`n5d_sf1_run_summary.txt` | `node=smoke-01`；90/90 样本，ADC 68–71mV（平均 69.86mV），`beep=OFF` 全程；QMAX=0，drops=0；`smoke_alarm` 不发送；后端累计 202 条，烟雾相关告警 0 |
| N5-D1 SF1 热点恢复 | `n5d_sf1_d_recovery.log`、`n5d_sf1_d_recovery_summary.txt` | 46.36s 恢复 ONLINE；drops 20→22；恢复后连续 tx |
| N5-D1 SF1 Mosquitto 重启恢复 | `n5d_sf1_e_mosq_restart.log`、`n5d_sf1_e_mosq_restart_summary.txt` | 4.33s ONLINE，9.73s 内 8 条 tx |
| N5-D1 串口/烧录成功记录 | `A:\BurnTool_H3863\optLog\optLog_20261225100909.txt`（仅本地工具日志） | IS1 COM4 `烧写成功`（15:50:33–15:51:17）；SF1 COM5 `烧写成功`（16:15:40–16:16:12） |
| N5-D2 三板并发 30 分钟采集 | `n5d2_concurrent_ia1.log`、`n5d2_concurrent_is1.log`、`n5d2_concurrent_sf1.log`、`n5d2_concurrent_summary.txt`、`n5d2_capture.py` | 三节点各 1800 条 N4/tx，平均间隔 1.0000s，seq 连续，QMAX=0，稳态 drops 新增 0，status 180 次；DB 各新增 1800 条；跨板/重量字段 0 非空；串口无错误/无重启 |
| N5-D2 三板热点断线恢复 | `n5d2_hotspot_ia1.log`、`n5d2_hotspot_is1.log`、`n5d2_hotspot_sf1.log`、`n5d2_hotspot_summary.txt`、`n5d2_hotspot.py` | 三节点均检测到断线并退避；恢复后 46.00–46.37s 均 ONLINE；ring full 20/20/21 次；drops 0→1 / 0→1 / 20→22 |
| N5-D2 三板 Mosquitto 重启恢复 | `n5d2_mosq_ia1.log`、`n5d2_mosq_is1.log`、`n5d2_mosq_sf1.log`、`n5d2_mosq_summary.txt`、`n5d2_mosq.py`、`n5d_mosquitto_full.log`（历史日志位于 `n5d_mosquitto_full.log`，D2 重启后以串口/后端核对为主） | 三节点约 4.27–4.33s ONLINE，9.69–9.95s 内各恢复 ≥8 条 tx；无 Reset |
| N5 运行库后端核对（运行期快照，非仓库文件） | `A:\桌面\purrwatch\data\purrwatch.db`；`n5d_backend_full.log`（D1 后端日志） | D2 窗口三节点各 1800 条、owner_id=1、字段隔离；D2 测试后 `env-01/pir-01/smoke-01` 均在线；烟雾相关告警 0；仅测试触发的“传感器离线”告警 |
| 已烧录固件归档（本地，不提交） | `firmware/bearpi-hm-nano2/build/n5c/purrwatch_n5c_ia1.fwpkg`、`build/n5d/purrwatch_n5d_is1.fwpkg`、`build/n5d/purrwatch_n5d_sf1.fwpkg` 及 `.sha256` | IA1 `fa5b3fe3…a7d3`（1,514,220 bytes）；IS1 `1165cb9a…b09d`（1,510,700 bytes）；SF1 `ddb3e9bc…8bc7`（1,514,284 bytes） |

## 2. N5-EF 测试与构建证据

| 结论 | 证据文件 | 结果 |
|---|---|---|
| N4 原有主机测试 | `n5ef_host/n4.log` | 226 checks，0 failures，`N4_B_TESTS_PASSED` |
| N5-B Payload + Ring 主机测试 | `n5ef_host/n5b.log` | 7890 checks，0 failures，`N5_B_TESTS_PASSED` |
| N5-C Policy 主机测试 | `n5ef_host/policy.log` | 22 checks，0 failures，`N5_C_POLICY_TESTS_PASSED` |
| N5-D 板型隔离主机测试 | `n5ef_host/board_IA1.log`、`board_IS1.log`、`board_SF1.log` | IA1 85、IS1 88、SF1 88 checks，全部 0 failures，`N5_D_BOARD_TESTS_PASSED` |
| 后端新增 N5 协议回归测试 | `n5ef_backend_n5test/pytest.log` | 7 passed |
| 后端全量测试（隔离临时 DB，82 原有 + 7 新增） | `n5ef_backend_full/pytest.log`、`n5ef_backend_pytest.log`（原有 82 项） | 89 passed，1 warning（第三方 Starlette/httpx 弃用提示），0 failed / 0 skipped |
| EF-4 三固件构建 | `firmware/bearpi-hm-nano2/build/n5ef/n5ef_ia1_build.log`、`n5ef_ia1_build_meta.txt`、`purrwatch_n5ef_ia1.fwpkg(.sha256)`；`n5ef_is1_*`；`n5ef_sf1_*`；`n5ef/build_result.txt` | 三配置 `hb build -f --gn-args 'n4_board="<board>" n5_net=true'` 均 `EXIT_CODE=0` / `build success`；零 PurrWatch 源码警告；无 paho/mqtt_al 日志；SDK ADC 文件与本地配置哈希构建前后一致 |
| SDK 同步与独立工作区核验 | 构建脚本 `C:\Users\郭\AppData\Local\Temp\opencode\n5ef_build.py`（未入库） | SDK HEAD `d8da441c85f2a5c38c5438bc63baa3116f1399bb`；35/35 仓库源码与 SDK app 目录哈希一致；SDK 独立工作区不混入 PurrWatch 仓库 |

## 3. SHA-256 对照

| 构建/归档 | 大小（bytes） | SHA-256 | 用途 |
|---|---:|---|---|
| 已烧录 IA1（N5-C） | 1,514,220 | `fa5b3fe390abc630a4eb3bb02da5b5822cdc71aa7879988a518177350225a7d3` | N5-C 实板验收证据 |
| N5-EF 重建 IA1（当前源码） | 1,514,860 | `8e6f8f787badc128f03d56af6d4d711cdf75cf707ff64c1a56a9d435e0b057d0` | EF-4 构建核验；未重新烧录 |
| 已烧录 IS1（N5-D1） | 1,510,700 | `1165cb9a88fd4f244afb96191288d72277a47194f5c7ec9ff2eeb7f52485b09d` | N5-D1 实板验收证据 |
| EF-4 重建 IS1（当前源码） | 1,510,700 | `768a41929b44223f8ba4d3712c58fa78edf17f07a69649fe7fde8961ee91b168` | EF-4 构建核验；未重新烧录 |
| 已烧录 SF1（N5-D1） | 1,514,284 | `ddb3e9bc9759fe3aa36b2fcc4910a02bc8a65f673879edc4c93422b54d158bc7` | N5-D1 实板验收证据 |
| EF-4 重建 SF1（当前源码） | 1,514,284 | `3ebe6d198ab32e242e2a77c1a9a3bfd7db555456a90b73d7efb3af7f09828086` | EF-4 构建核验；未重新烧录 |

说明：EF-4 重建的 IS1/SF1 与已烧录归档字节数一致，但 SHA-256 不同；仓库源码与 SDK 源码 35/35 哈希一致，差异来自构建环境嵌入的构建时间/元数据（未逐字节拆分）。IA1 当前源码已包含 N5-D 统一 identity 改动，因此重建大小/哈希与 N5-C 归档不同；本阶段未重新烧录任何板卡，实板验收结论仍对应当时烧录归档。
