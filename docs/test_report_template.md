# 测试报告模板

> 使用说明：括号里的内容是填写提示，最后交付时全部删掉。
> **数字一律来自真实执行结果**，跑了几条就写几条，不要凑数；没跑的说“未执行”，不要写“通过”。

## 1. 基本信息

| 项 | 内容 |
|---|---|
| 项目 | 基于嵌入式 AI 的居家猫监测与远程管理系统（第一版只识别“猫”，不做多猫个体身份识别）（PurrWatch） |
| 版本 / 提交 | （例如 `main@a1b2c3d`，填真实的 commit） |
| 测试阶段 | （单元 / 集成 / 端到端 / 验收，可多选） |
| 测试人 | （姓名） |
| 测试时间 | （YYYY-MM-DD HH:MM ~ HH:MM） |
| 报告版本 | （v1） |

## 2. 测试环境

| 项 | 实际值 | 备注 |
|---|---|---|
| 操作系统 | （Windows 11） | |
| Python | （3.13.16） | `python -V` |
| Node / npm | （22.23.2 / 10.9.8） | `node -v`、`npm -v` |
| Mosquitto | （2.1.x，服务 Running） | `Get-Service mosquitto` |
| 后台 | （uvicorn 0.58.0，8000，`PURRWATCH_MQTT_ENABLED=true`） | |
| 前端 | （Vite 6.4.6，5173） | |
| 数据库 | （SQLite，`data/purrwatch.db`，种子数据） | |
| 硬件 | （无 / 有，如实写：例如 BearPi-HM Nano 2 三节点 E53-IA1/IS1/SF1 或模拟器；摄像头/AI 是否接入） | |

## 3. 测试范围

- 覆盖：（例如 MQTT 链路、遥测入库、设备指令与 ack、AI 事件融合、告警生成、录像清理）
- 不覆盖：（例如前端页面交互、真实硬件采集、真实 ffmpeg 切片、AI 推理精度）—— 写明原因

## 4. 用例执行统计

| 层级 | 用例数 | 通过 | 失败 | 跳过 | 执行方式 |
|---|---|---|---|---|---|
| 单元（纯函数） | （） | （） | （） | （） | `pytest simulator\tests\test_sensor_sim.py test_virtual_devices.py` |
| 端到端（MQTT + HTTP） | （） | （） | （） | （） | `pytest simulator\tests\test_e2e_mqtt.py` |
| 断连重连 | （） | （） | （） | （） | `pytest simulator\tests\test_reconnect.py` |
| 后端接口/服务 | （） | （） | （） | （） | `pytest backend\tests` |
| 手工验收（前端） | （） | （） | （） | （） | 按 `simulator/tests/test_plan.md` 第 4 节清单 |

粘贴实际执行输出（原文，不改）：

```text
（例如：54 passed in 62.25s (0:01:02)）
```

## 5. 用例明细

| 编号 | 场景 | 预期结果 | 实际结果 | 结论 | 证据 |
|---|---|---|---|---|---|
| TC-01 | 传感器遥测经 MQTT 入库 | `food_g/water_g/temp_c/humidity/sampling_mode` 与契约一致 | （粘贴 `/api/telemetry/latest` 返回） | 通过/失败 | 日志/截图路径 |
| TC-02 | 虚拟设备上线与离线 | `devices.online` 同步；离线生成“智能设备离线”告警 | | | |
| TC-03 | 手动指令闭环 | `pending → success`，状态刷新，ack 回写 | | | |
| TC-04 | 指令执行失败 | 指令置 `failed` + “智能设备控制失败”告警 | | | |
| TC-05 | AI 进食融合 | `suspected_eating`，`weight_change_g≈-18`，有 `clip_path`；第一版 `cat_id=null`、`identity=uncertain` | | | |
| TC-06 | 进入禁区 | `zone_intrusion` 事件 + “进入禁区”告警 | | | |
| TC-07 | 多猫同框 | 两条 `identity=uncertain` 活动记录，`cat_id=null`；若重量变化达标只生成一条带 `meta.shared=true` 的整体事件 | | | |
| TC-08 | 异常事件 | 入库 + “疑似猫冲突”告警 | | | |
| TC-09 | Broker 断连重连 | Broker 重启后节点自动恢复上报 | | | |
| TC-10 | 烟感异常 | `smoke_mv` 超阈值或 `smoke_alarm=true` → critical“烟雾异常”告警 + `anomaly_smoke` 事件可出现在回放时间轴；60 秒内同节点去重 | | | | |

## 6. 缺陷记录

| 编号 | 描述 | 等级 | 复现步骤 | 影响范围 | 状态 |
|---|---|---|---|---|---|
| BUG-01 | （例：事件页点击事件不会跳转到回放，只有本页详情） | 一般 | 打开 `/events` → 点任一事件 | 前端交互 | 未修复/已修复 |
| BUG-02 | | | | | |

等级建议：致命（主流程不可用）/ 严重（关键功能错误）/ 一般（体验或次要功能）/ 提示（文案、样式）。

## 7. 未覆盖项与风险

| 项 | 原因 | 风险 | 计划 |
|---|---|---|---|
| 真实硬件采集 | 开发板未到货 | 实物链路的时序、供电、Wi-Fi 稳定性未验证 | 硬件到货后补一轮 |
| AI 推理精度 | 无摄像头与训练数据 | 只能保证报文契约，不能保证识别准确率 | 接入视频源后单独评测 |
| 真实录像切片 | 无录像源 | 片段接口逻辑已测，真实 ffmpeg 切片未跑 | 配合第 5 项脚本验证 |
| 前端交互 | 属前端任务 | 点击跳转未实现 | 按 test_plan 第 4 节清单验收 |

## 8. 结论

- （一句话结论，例如：本轮 MQTT 链路、设备控制、事件融合与告警共 N 条用例通过，发现 N 个缺陷，其中 N 个已修复；核心链路可用于答辩演示。）
- 遗留问题：（列出未修复缺陷编号，以及为什么可以带风险演示）

## 9. 附录

- 执行命令与输出：`（粘贴）`
- 截图目录：`（例如 docs/evidence/2026-12-24/）`
- 相关文档：`deploy/README.md`、`simulator/tests/test_plan.md`、`docs/contracts/mqtt_topics.md`
