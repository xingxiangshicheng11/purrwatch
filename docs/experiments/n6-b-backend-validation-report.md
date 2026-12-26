# N6-B 三节点后端数据验证与接口可靠性报告

## 最终状态

**`N6_B_READY_WITH_LIMITATIONS`**

核心结论：`env-01`、`pir-01`、`smoke-01` 三节点的 MQTT 到后端 SQLite 入库链路、用户归属、字段隔离、按节点 latest/series 查询、离线/恢复以及异常消息边界已通过隔离测试验证。已对实际发现的后端边界问题完成最小修复，并保留非阻塞已知限制（详见第 11、12、14 节）。本阶段未修改前端、固件、MQTT Topic、烟雾阈值、蜂鸣器驱动或数据库结构，未访问真实设备，未写入真实 demo 数据库，未执行任何 Git 写操作。

---

## 1. Git 执行前状态

### 1.1 分支与提交

- 当前分支：`feat/guobiru-n4-sensor-integration`
- HEAD：`1f47584b648178ff573ff70cee8785806f9d8e99`（`docs: 记录 SF1 蜂鸣器实板测试结果`）
- upstream：`origin/feat/guobiru-n4-sensor-integration`
- upstream HEAD：`1f47584b648178ff573ff70cee8785806f9d8e99`
- ahead/behind：`0/0`

最近 10 条提交：

```text
1f47584 (HEAD -> feat/guobiru-n4-sensor-integration, origin/feat/guobiru-n4-sensor-integration) docs: 记录 SF1 蜂鸣器实板测试结果
612d3c6 test(firmware): 添加 SF1 蜂鸣器安全测试
02e0424 test(backend): 覆盖 N5 MQTT 协议边界
1b8812b docs: 补充 N5 多板型网络交付文档
c20b9d5 feat(firmware): 完成多板型 Wi-Fi MQTT 联网支持
8bd401c feat(firmware): 完成 N4 多板型传感器集成
6b7ab13 feat(backend): 接入烟感异常告警与回放自动标记 (#30)
69da78e Merge pull request #24 from xingxiangshicheng11/feat/guobiru-is1-sensors
070fb33 feat(backend): 接入烟感异常告警与回放自动标记
9ab3234 feat(backend): 第一版范围调整为只识别猫 (#28)
```

### 1.2 工作区执行前状态

- staged：无
- unstaged：无
- untracked：
  - `docs/experiments/n5-g-git-delivery-report.md`
  - `docs/experiments/n5-h-git-delivery-report.md`
  - `docs/experiments/n6-a-integration-audit-report.md`
- 上述三份未跟踪报告均未删除、覆盖或提交。
- `git diff --check`：`RC=0`

### 1.3 本阶段执行后工作区状态

- 已修改（未暂存、未提交）：
  - `backend/app/mqtt_client.py`
  - `backend/app/services/ingest.py`
- 已新增（未跟踪）：
  - `backend/tests/test_n6_sensor_pipeline.py`
  - `docs/experiments/n6-b-backend-validation-report.md`（本报告）
- 原有三份未跟踪报告保持不变。
- `git diff --check`：`RC=0`
- 未执行 `git add`、`commit`、`push`、`reset`、`rebase`、`merge`、`stash`、`clean`。

---

## 2. 后端架构与 MQTT 消息流

### 2.1 当前运行环境（只读确认）

- Docker Compose 定义：`deploy/docker-compose.yml`
- 运行中相关服务：
  - `purrwatch-backend`（镜像 `deploy-backend`，端口 `8000`）
  - `purrwatch-mosquitto`（`eclipse-mosquitto:2`，端口 `1883`）
- 后端容器实际环境：
  - `PURRWATCH_DB_PATH=/app/data/purrwatch.db`
  - `PURRWATCH_STORAGE_DIR=/app/storage`
  - `PURRWATCH_MQTT_ENABLED=true`
  - `PURRWATCH_MQTT_HOST=mosquitto`
  - `PURRWATCH_MQTT_PORT=1883`
- Mosquitto 配置：`listener 1883`、`allow_anonymous true`、`persistence false`、无 TLS。
- 真实数据库：`data/purrwatch.db`，通过宿主机挂载到后端容器 `/app/data/purrwatch.db`。

### 2.2 消息处理链路

```text
BearPi / MQTT 客户端
  -> Mosquitto pet/#
  -> backend/app/mqtt_client.py on_message
       - UTF-8 解码 + json.loads；非法 JSON 直接忽略
       - 调用 _dispatch(topic, payload)
  -> backend/app/services/ingest.py
       - pet/sensor/<node_id>/telemetry -> ingest_telemetry
       - pet/sensor/<node_id>/status    -> ingest_sensor_status
       - 其他 pet/ai、pet/device 主题沿用既有处理
  -> SQLAlchemy / SQLite
       - sensor_nodes（节点身份、owner_id、online、last_seen_ts_ms）
       - sensor_readings（遥测记录）
       - 阈值检查 -> alerts / events（沿用既有逻辑，未改阈值）
  -> HTTP API
       - GET /api/sensor-nodes
       - GET /api/telemetry/latest?node_id=
       - GET /api/telemetry/series?node_id=&hours=
```

### 2.3 本阶段测试隔离方式

- 未向运行中的 Mosquitto 发布真实主题，未连接或操作三块 BearPi 实板。
- 使用独立临时 SQLite 数据库与临时 `PURRWATCH_STORAGE_DIR`，设置 `PURRWATCH_MQTT_ENABLED=false`。
- 通过进程内 `mqtt_client._dispatch(topic, payload)` 注入受控 MQTT 消息，覆盖 `on_message` 解析后的完整后端分发与入库路径。
- 测试结束后真实 `data/purrwatch.db` 的 SHA-256 与执行前一致：
  - `c42615ba455a140fad71be1d7ebd9f313f6e07c779868b8e7900b6b271406899`
  - 大小 `1323008`，mtime `2026-12-26 15:23:23 +0800`
- 只读快照参考：真实 demo 库中 `env-01`、`pir-01`、`smoke-01` 均归属 `owner_id=1`（`demo`）；各节点历史记录存在，烟感当前无烟雾告警；本阶段未修改真实 demo 库任何记录。
- 注意：本次只修改了工作区源码，未重建或重启运行中的 `purrwatch-backend` 容器；新代码运行于隔离测试进程。后续进入联调阶段时需在授权后重建/重启服务才能让运行中容器使用本阶段修复。

---

## 3. 三节点身份及用户归属

| 节点 | Node ID | 设备 | MQTT Topic（规范） | 主要字段 |
|---|---|---|---|---|
| IA1 | `env-01` | BearPi A | `pet/sensor/env-01/telemetry` / `status` | `temp_c`、`humidity`、`illuminance` |
| IS1 | `pir-01` | BearPi B | `pet/sensor/pir-01/telemetry` / `status` | `pir_motion` |
| SF1 | `smoke-01` | BearPi C | `pet/sensor/smoke-01/telemetry` / `status` | `smoke_mv` |

验证结果：

- 隔离测试库中三节点均已注册，`owner_id` 指向 `demo`（或隔离测试用户）。
- 节点 ID 为主键唯一；未关联用户（`owner_id=NULL`）的节点消息被拒绝。
- 消息必须同时满足：
  - Topic 第 3 段节点 ID 与 payload 中 `node_id` 字符串完全一致；
  - `node_id` 非空字符串；
  - 节点存在且已关联用户。
- 不满足任一条件时不写入遥测、不更新节点在线状态、不写入其他节点。
- B3 中三节点 latest/series 均只返回本节点数据；使用另一个已注册普通用户访问时，节点列表不含 demo 节点，demo 节点 latest 返回 404，series 返回 `[]`，无跨用户数据泄露。
- 语义约束保持：
  - `env-01`：温度、湿度、光照。
  - `pir-01`：人体/热源活动状态，不代表猫识别。
  - `smoke-01`：未经标定的 MQ-2 原始 ADC mV，不代表 ppm 或准确烟雾浓度。
  - 三节点 `food_g`、`water_g` 不产生真实称重记录。
  - `smoke_alarm` 不会因普通 ADC 数值自动置为 `true`。

---

## 4. 三节点数据入库结果

### 4.1 实际节点 ID 受控验证（隔离数据库）

在隔离数据库中注册实际节点 ID `env-01`、`pir-01`、`smoke-01`（归属 demo），每节点连续发送 3 条受控 telemetry 消息（时间间隔 1 秒）：

| 节点 | 发送数 | 成功入库 | 拒绝 | 数据库记录数 | 实际字段 |
|---|---:|---:|---:|---:|---|
| `env-01` | 3 | 3 | 0 | 3 | `temp_c` 24.5→24.7、`humidity` 50.0→52.0、`illuminance` 300.0→302.0；其余字段 NULL |
| `pir-01` | 3 | 3 | 0 | 3 | `pir_motion` True/False/False；其余字段 NULL |
| `smoke-01` | 3 | 3 | 0 | 3 | `smoke_mv` 61.0→63.0；`smoke_alarm` NULL；其余字段 NULL |

三节点均成功更新：`online=true`、`last_seen_ts_ms` 等于最后一条时间戳、`sampling_mode=normal`；每节点 `owner_id` 正确；`food_g`、`water_g` 全为 NULL；`bowls-01` 记录数未被这些消息污染。

### 4.2 字段缺失、null、无效字段、未知/未归属节点

- 字段缺失（如 `pir-01` 仅 `node_id`/`ts_ms`）：创建一条全传感器字段为 NULL 的记录，节点在线；这是当前协议处理规则，已记录为限制。
- 字段显式为 `null`（`temp_c: null`、`smoke_mv: null`）：写入 NULL，不报错、不产生告警。
- 无效字段类型（字符串、布尔、`NaN`、数组等）：对应数值字段归一化为 NULL，不导致入库异常或后续 API 序列化失败。
- 未知节点（未注册）：拒绝，无传感器记录。
- 未关联用户节点（`owner_id=NULL`）：拒绝，无传感器记录。
- 跨板型非法字段注入（例如向 `env-01` 发送 `smoke_mv=1800`、`food_g=12`）：修复后被忽略，不写入、不触发告警（详见第 5 节）。
- 本阶段未使用真实烟雾、加热 MQ-2 或伪造真实称重数据。

---

## 5. 三节点字段隔离结果

### 5.1 修复前实测风险

在临时数据库中通过原始入库路径构造跨板型字段注入，修复前实际结果为：

- 向 `env-01-x` 发送 `smoke_mv=1800`、`food_g=12`、`water_g=34`：记录被写入，并触发 `食盆重量偏低`、`水盆重量偏低`、`烟雾异常` 告警。
- 向 `pir-01-x` 发送 `smoke_mv=1801`、`smoke_alarm=true`：记录被写入并触发 `烟雾异常`。
- 向 `smoke-01-x` 发送 `temp_c=27`、`illuminance=999`、`pir_motion=true`：这些字段被写入烟感节点记录。

风险：后端按 payload 全部字段入库，若节点被错误配置或消息被污染，可能把跨板型字段当成有效数据，甚至产生虚假称重/烟雾告警。

### 5.2 最小修复规则

在 `backend/app/services/ingest.py` 增加基于节点 ID 前缀的板型字段白名单（不改数据库结构、不改 MQTT Topic）：

| 节点前缀 | 允许的传感器字段 | 其余字段处理 |
|---|---|---|
| `env-` | `temp_c`、`humidity`、`illuminance` | 忽略（按缺失/null 处理） |
| `pir-` | `pir_motion` | 忽略（按缺失/null 处理） |
| `smoke-` | `smoke_mv`、`smoke_alarm`（保留既有显式报警兼容） | 忽略（按缺失/null 处理） |
| 旧式或无前缀节点（如 `bowls-01`、`weight-test`） | 保持原有行为，不过滤 | 保持兼容 |

说明：

- 三块 N5/N6 BearPi 节点的 `food_g`、`water_g` 被过滤为 NULL，不会产生真实称重记录或低重量告警。
- `smoke-` 前缀保留显式 `smoke_alarm` 解析，是因为现有 N5 冒烟/协议测试与旧固件兼容要求仍依赖该字段；SF1 当前固件不发该字段，普通 `smoke_mv` 不会自动产生 `smoke_alarm=true`。
- 修复后实测跨板型注入：`env-01-x` 仅保留 `temp_c=25.0`、其余越权字段为 NULL；`pir-01-x` 仅保留 `pir_motion=true`；`smoke-01-x` 仅保留 `smoke_mv=80.0`、`smoke_alarm=NULL`；三节点均无告警。

### 5.3 正常消息字段隔离结论

- `env-01` 仅存温度/湿度/光照；`pir_motion`、`smoke_mv`、`smoke_alarm` 为 NULL。
- `pir-01` 仅存 `pir_motion`；温度/湿度/光照/烟雾字段为 NULL。
- `smoke-01` 仅存 `smoke_mv`，`smoke_alarm` 在普通 ADC 数据下为 NULL；温度和 PIR 字段为 NULL。
- 正常烟雾读数 61–70 mV 不触发烟雾告警；现有 1500 mV 阈值未修改。

---

## 6. 最新数据 API 测试

接口：`GET /api/telemetry/latest?node_id=<node_id>`（需要 `Authorization: Bearer <token>`）

实际响应结构：

```json
{
  "id": 27,
  "node_id": "env-01",
  "ts_ms": 1798270185084,
  "food_g": null,
  "water_g": null,
  "temp_c": 24.7,
  "humidity": 52.0,
  "illuminance": 302.0,
  "pir_motion": null,
  "smoke_mv": null,
  "smoke_alarm": null,
  "sampling_mode": "normal"
}
```

验证结果：

| 请求 | 状态码 | 结果 |
|---|---:|---|
| `latest?node_id=env-01` | 200 | 仅返回 env-01 最后一条，`temp_c=24.7`、`humidity=52.0`、`illuminance=302.0`，其他字段 NULL |
| `latest?node_id=pir-01` | 200 | 仅返回 pir-01，`pir_motion=false`，其他传感器字段 NULL |
| `latest?node_id=smoke-01` | 200 | 仅返回 smoke-01，`smoke_mv=63.0`、`smoke_alarm=NULL` |
| 未注册节点 | 404 | `no telemetry readings` |
| demo 节点 + 未授权其他用户 | 404 | 不泄露其他用户数据 |
| 传入 `food_g`/`water_g` 为 null 的三节点记录 | 200 | 响应中均为 `null`，无模拟重量 |

注意：后端在请求不传 `node_id` 时仍返回当前用户全局最新一条；N6-C 必须显式按节点传 `node_id`，不得依赖全局 latest 混合多板数据。

---

## 7. 历史数据 API 测试

接口：`GET /api/telemetry/series?node_id=<node_id>&hours=<1..720>`

验证结果：

- `hours=24` 对三节点均返回 200，每节点 3 条记录，`node_id` 均为请求节点，无跨节点混合。
- 时间序列按 `ts_ms` 升序返回：`[base, base+1000, base+2000]`。
- 字段与最新接口一致，`food_g`/`water_g` 为 NULL，烟雾节点 `smoke_alarm` 为 NULL。
- 非法 `hours`：`0`、`721` 返回 `422`；后端 Pydantic 约束为 `1 <= hours <= 720`。
- 未授权用户查询其他用户节点：返回 200 和空数组 `[]`，不返回他人数据。
- 未注册节点查询：当前返回 200 和空数组（后端没有对 series 的 node_id 存在性单独报 404）。
- 已知限制：仅支持 `hours` 回看，不支持任意起止时间、分页或游标。

---

## 8. 重复消息与乱序消息结果

### 8.1 重复消息

- 相同 `node_id` + 相同 `ts_ms` 的第二条 telemetry 不重复插入，返回既有记录；不会用新 payload 覆盖旧值。
- 实测：`smoke-01` 在 `base+2000` 写入 `smoke_mv=63.0` 后，再发送同时间戳 `smoke_mv=99.0`，数据库该时间戳记录仍为 1 条且值保持 `63.0`。
- 重复 telemetry 会确保节点 `online=true`，`last_seen_ts_ms` 仅在时间戳更大时推进。
- 重复离线状态（`online=false`）只产生一条 `传感器离线` 告警，不重复告警。
- 已知限制：幂等检测依赖查询后插入，数据库未增加 `(node_id, ts_ms)` 唯一约束；单线程 MQTT 消费下已验证，极端并发多写者场景仍可能产生竞争性重复。

### 8.2 乱序消息

- 先到 `base+2000`（25.0），后到 `base+1000`（20.0）：
  - 两条均保存在历史中，顺序正确；
  - 最新数据仍为 `base+2000` 的 25.0；
  - `last_seen_ts_ms` 保持 `base+2000`，不回退；
  - 节点保持 online。
- 状态乱序：先 `online=true, ts=base+10000`，后到 `online=true, ts=base+1000`，`last_seen_ts_ms` 保持 `base+10000`。
- 修复前 stale online 状态会把 `last_seen_ts_ms` 从 `base+10000` 回退到 `base+1000`；本阶段已修复。

---

## 9. 时间戳边界测试

实际处理规则（已写入 `backend/app/services/ingest.py::_parse_ts_ms`）：

| 输入 `ts_ms` | 处理结果 |
|---|---|
| 缺失 | 使用服务器接收时间 `_now_ms()` |
| `null` | 使用服务器接收时间 |
| `0` | 使用服务器接收时间（按协议视作未同步/缺省） |
| `""` | 使用服务器接收时间 |
| 正整数 | 原样作为 Unix ms 使用 |
| 正有限浮点数 | 截断为整数 ms |
| 字符串（包括 `"not-a-number"`、`"12345"`） | 拒绝，不写入、不更新节点状态 |
| 负数（如 `-5`） | 拒绝 |
| 布尔值 `true` / `false` | 拒绝（不会被当成 0/1） |
| `NaN`、`Infinity` | 拒绝 |
| 数组、对象 | 拒绝 |

验证结果：

- 缺失/null/0/空字符串均落为服务器接收时间，测试通过。
- 非法 `ts_ms` 在写入前返回，不产生异常回滚；`_dispatch` 的异常保护仍在，单条异常消息不会停止后续消费。
- 非法时间戳消息不改变数据库行数、最新记录或节点 `last_seen_ts_ms`。
- 时间戳为 `null` 的数值/布尔字段（如 `temp_c: "bad-temp"`、`humidity: true`、`illuminance: NaN`、`smoke_alarm: "yes"`、`food_g: "bad"`）归一化为 NULL，latest API 仍可正常返回 200。
- 原始协议中 SNTP 未同步时固件会省略 `ts_ms`，因此服务器时间回退与现有固件行为匹配。
- 已知限制：正数时间戳没有未来时间上界校验；设备若上报错误的正未来时间会直接影响最新排序和 `last_seen`（当前不做时钟偏移修正）。

---

## 10. 节点离线与恢复测试

### 10.1 状态消息与离线恢复

受控 `pet/sensor/<node_id>/status` 消息验证：

1. `online=true, ts=base+10000` -> 节点 online，`last_seen_ts_ms=base+10000`。
2. 乱序旧状态 `online=true, ts=base+1000` -> `last_seen_ts_ms` 保持 `base+10000`（不回退）。
3. 遥测 `base+20000` -> `last_seen_ts_ms=base+20000`。
4. `online=false, ts=base+21000` -> 节点 offline，`last_seen_ts_ms` 保持 `base+20000`，生成 1 条 `传感器离线` 告警。
5. 再次 `online=false, ts=base+22000` -> 不重复生成离线告警。
6. `online=true, ts=base+30000` -> 节点恢复 online，`last_seen_ts_ms=base+30000`。
7. 恢复后 telemetry `base+31000` -> 正常入库，`last_seen_ts_ms=base+31000`。

### 10.2 超时离线与恢复

- `check_offline_sensor_nodes(db, now=base+31000, threshold_s=30)`：节点从 online 变为 offline，生成 1 条离线告警；同一节点再次检查不重复告警。
- 随后状态 `online=true, ts=base+63000`、遥测 `base+64000`：节点恢复 online，最近上报时间正确推进。

### 10.3 LWT 说明

- 本阶段使用受控 `status` 离线 payload 验证 `ingest_sensor_status` 及状态恢复，属于**后端协议层验证**。
- 未执行 BearPi 实板强制断电/LWT 端到端测试，也没有向真实 Mosquitto 发布 LWT；不得据此宣称已完成 N5-D/N6 实板 LWT 验收。

---

## 11. 发现的问题

| 编号 | 问题 | 修复前影响 | 状态 |
|---|---|---|---|
| P1 | Topic 节点段与 payload `node_id` 未交叉校验 | `pet/sensor/env-01/telemetry` 携带 `node_id=pir-01` 时会写入 `pir-01`，存在跨节点错误归属 | 已修复 |
| P2 | 缺失 `node_id` 默认回退 `bowls-01` | 未带 `node_id` 的遥测被静默写入默认节点，污染 `bowls-01` | 已修复 |
| P3 | 在线状态 `last_seen_ts_ms` 缺少单调保护 | 乱序旧 online 状态会让最近上报时间倒退，影响离线判断 | 已修复 |
| P4 | 非法 `ts_ms` 直接 `int()` 转换，异常导致消息处理回滚 | 字符串时间戳会抛 `ValueError`；负数、布尔值可能进入数据层 | 已修复 |
| P5 | 非法数值字段类型/NaN 未统一清洗 | 可能导致 DB 写入异常或 API 序列化失败 | 已修复 |
| P6 | 跨板型字段未按节点过滤 | 向 env/pir/smoke 节点注入跨板型烟雾/称重字段可入库并触发虚假告警 | 已修复（前缀白名单） |
| L1 | `smoke-` 前缀仍接受显式 `smoke_alarm` | 旧协议兼容保留；SF1 固件不发送该字段，普通 ADC 不会自动生成 | 保留限制 |
| L2 | 非前缀旧节点不做字段白名单过滤 | `bowls-01` 等旧设备保持兼容，但边界隔离弱于三块 BearPi | 保留限制 |
| L3 | 重复消息无数据库唯一约束 | 顺序消息幂等已验证，多写者并发下存在理论竞争窗口 | 保留限制 |
| L4 | WebSocket 不推送遥测/节点在线状态 | 前端无法通过 WS 获取三节点实时数据，需轮询 HTTP | 保留限制（符合本阶段不重构 WS 授权范围） |
| L5 | series 仅支持 `hours`，无任意时间区间/分页 | 历史查询能力有限 | 保留限制 |
| L6 | 仅含 `node_id`/`ts_ms` 的空遥测可入库为全 NULL 记录 | 可能覆盖 latest 为全空记录；正常固件不会发送 | 保留限制 |
| L7 | 正未来时间戳无上界保护 | 时钟异常设备可影响排序/离线判断 | 保留限制 |
| L8 | 运行中 Docker 后端未重建，仍为旧镜像 | 工作区修复未注入运行容器；真实 demo 库未受影响 | 需后续授权重建 |

---

## 12. 实际修复内容及文件清单

### 12.1 `backend/app/mqtt_client.py`

- 新增 `_sensor_topic_node(topic, suffix)`：严格解析 `pet/sensor/<node_id>/<telemetry|status>` 四段 Topic，拒绝空节点段和结构不符主题。
- `_dispatch` 将 Topic 中解析出的节点 ID 作为 `expected_node_id` 传入 `ingest_telemetry` / `ingest_sensor_status`。
- 沿用 `try/except` 与 `db.rollback()`，单条消息异常不影响 MQTT 消费循环。

### 12.2 `backend/app/services/ingest.py`

- 新增 `_parse_ts_ms`：缺失/null/0/空串使用服务器时间；非法类型/负数/非有限数拒绝；布尔值明确拒绝。
- 新增 `_parse_finite_float`：数值字段只接受有限 int/float（拒绝 bool、NaN、Inf、字符串），否则归一化为 NULL。
- 新增 `_allowed_sensor_fields` 与 `sensor_field` 过滤：对 `env-`、`pir-`、`smoke-` 三块 BearPi 节点执行板型字段白名单；旧式无前缀节点保持兼容。
- `ingest_telemetry`：
  - 要求 `node_id` 为非空字符串，缺失/错误类型直接返回 `None`，不再默认 `bowls-01`。
  - 校验 `expected_node_id` 与 payload `node_id` 一致。
  - 校验时间戳及数值字段。
  - 保持既有重复时间戳幂等、节点 online 更新、告警/事件逻辑与阈值不变。
- `ingest_sensor_status`：
  - 同样要求有效 `node_id` 并校验 `expected_node_id`。
  - 校验时间戳。
  - 在线状态更新时 `last_seen_ts_ms` 仅在时间戳不小于当前值时推进。
  - 离线告警仅在 online→offline 转换时生成，保持原有去重行为。

### 12.3 `backend/tests/test_n6_sensor_pipeline.py`（新增）

新增 8 个隔离测试：

1. `test_three_board_nodes_ingest_owner_isolation_and_api_queries`
2. `test_topic_payload_mismatch_and_missing_node_id_are_rejected`
3. `test_cross_board_fields_are_ignored_for_three_board_prefixes`
4. `test_duplicate_and_out_of_order_telemetry`
5. `test_status_offline_recovery_and_monotonic_last_seen`
6. `test_offline_timeout_and_recovery`
7. `test_missing_null_fields_unknown_and_unowned_nodes`
8. `test_timestamp_boundaries_invalid_types_and_invalid_fields`

测试使用随机隔离节点 ID、独立临时数据库，并在 `finally` 中清理测试节点/用户/告警，不写入真实 demo 数据库。

### 12.4 未修改项

- 前端代码：未修改
- 固件代码：未修改
- MQTT Topic：未修改
- 烟雾阈值：未修改（仍为 `smoke_mv_threshold=1500.0`）
- 蜂鸣器 PWM 驱动：未修改
- 数据库结构：未修改（无迁移、无新索引/约束）
- 真实 demo 数据库无关记录：未修改
- 实板：未烧录、未操作

---

## 13. 完整回归测试结果

独立测试数据库、禁用真实 MQTT 的测试环境中执行：

| 测试范围 | 总数 | 通过 | 失败 | 跳过 | 结果 |
|---|---:|---:|---:|---:|---|
| 新增 N6-B 测试（`tests/test_n6_sensor_pipeline.py`） | 8 | 8 | 0 | 0 | 通过 |
| 既有后端测试（排除新增文件） | 89 | 89 | 0 | 0 | 通过 |
| **完整后端测试套件** | **97** | **97** | **0** | **0** | **通过** |

- 失败原因：无。
- 回归：无既有测试回归。
- 测试警告：1 条 `StarletteDeprecationWarning`（`httpx` 与 `starlette.testclient` 未来弃用提示），非失败、不影响本阶段结论。
- 静态检查：
  - `ruff check backend/app/mqtt_client.py backend/app/services/ingest.py backend/tests/test_n6_sensor_pipeline.py`：`All checks passed`
  - `ruff format --check`：3 个文件均已格式化
- `git diff --check`：`RC=0`

---

## 14. 仍然保留的已知限制

1. **板型隔离按 `node_id` 前缀实现**：`env-` / `pir-` / `smoke-` 生效；`bowls-01` 等旧节点或未来不遵循该前缀的新节点不受白名单限制。数据库没有 `board_type` 字段，本阶段未新增结构变更。
2. **烟感显式报警兼容**：`smoke-` 前缀仍接受显式 `smoke_alarm` 布尔值；SF1 固件不发送该字段，普通 `smoke_mv` 不会自动生成 `smoke_alarm=true`。但后端既有 1500 mV 阈值告警逻辑未修改，原始 ADC ≥1500 mV 仍会触发既有 `烟雾异常` 告警/事件；该阈值语义与未标定 ADC 的校准风险需在后续产品/算法阶段评估。
3. **重复幂等无唯一约束**：依赖 `(node_id, ts_ms)` 查询后判断，顺序消息验证通过；多进程/并发写入场景无数据库级唯一约束保障。
4. **WebSocket 未扩展**：`/ws/events` 仍不广播遥测和节点在线状态；N6-C 需通过 HTTP 轮询 `/api/sensor-nodes`、`/api/telemetry/latest`、`/api/telemetry/series`。
5. **历史查询参数有限**：仅 `hours=1..720`，无 `start_ms/end_ms`、分页或游标；非法 `hours` 返回 422。
6. **空遥测记录**：只有 `node_id`/`ts_ms` 的消息会写入全 NULL 观测值；若该时间戳最新，latest 会返回全 NULL。正常三块固件不会发送这种消息，如需更严格可在后续阶段拒绝无任何有效传感器字段的遥测。
7. **时间戳未来值无上界**：非法/负数/布尔/字符串已拒绝，但正未来时间戳仍可影响排序与 `last_seen`。
8. **LWT 未做实板验证**：仅通过受控 status 消息验证后端离线/恢复协议；真实 BearPi 断电 LWT 仍需后续实板验证。
9. **运行中容器未更新**：Docker 服务仍运行旧镜像；本阶段修复仅在源码和隔离测试环境验证，待后续授权后重建/重启再用于联调。
10. **真实 demo 数据状态**：本阶段只读快照显示 `env-01`、`pir-01`、`smoke-01` 历史记录存在且 smoke 无烟雾告警；测试未向真实库写入。真实设备当前在线状态需由后续联调确认。

---

## 15. N6-C 所需接口字段映射

### 15.1 认证

所有节点与遥测接口均需：

```http
Authorization: Bearer <access_token>
```

N6-C 前端必须先完成登录/Token 保存与请求注入；当前前端缺少该能力并会静默回退 mock，需在 N6-C 处理。

### 15.2 节点列表

`GET /api/sensor-nodes` -> `200`，返回数组：

| 字段 | 类型 | 说明 |
|---|---|---|
| `node_id` | string | `env-01` / `pir-01` / `smoke-01` |
| `name` | string/null | 节点名称 |
| `location` | string/null | 安装位置 |
| `online` | boolean | 在线状态（后端状态消息/遥测更新/离线监控） |
| `last_seen_ts_ms` | int/null | 最近上报时间 |
| `sampling_mode` | string | 通常 `normal` |
| `updated_ts_ms` | int | 节点记录更新时间 |

### 15.3 最新遥测

`GET /api/telemetry/latest?node_id=<node_id>` -> `200 TelemetryOut`；无记录/无权限 -> `404`。

### 15.4 历史遥测

`GET /api/telemetry/series?node_id=<node_id>&hours=24` -> `200 TelemetryOut[]`，按 `ts_ms` 升序；`hours` 范围 `1..720`。

### 15.5 `TelemetryOut` 字段映射

| 字段 | 类型 | 三节点语义 / 前端使用建议 |
|---|---|---|
| `id` | int | 记录主键 |
| `node_id` | string | 所属节点 |
| `ts_ms` | int | 采样时间戳（Unix ms）；未同步时钟时可能为服务器接收时间 |
| `temp_c` | float/null | 仅 `env-01`：温度 °C |
| `humidity` | float/null | 仅 `env-01`：相对湿度 % |
| `illuminance` | float/null | 仅 `env-01`：光照读数（未标定前标注为光照读数/lux 需谨慎） |
| `pir_motion` | bool/null | 仅 `pir-01`：人体/热源活动，不可表述为猫识别 |
| `smoke_mv` | float/null | 仅 `smoke-01`：MQ-2 原始 ADC mV，必须展示“未经标定、不代表 ppm/准确浓度”声明 |
| `smoke_alarm` | bool/null | SF1 正常为 null；不可由普通 ADC 自动推定为 true |
| `food_g` | float/null | 三块 N5/N6 节点恒为 null；N6-C 不得显示为真实称重或模拟重量 |
| `water_g` | float/null | 同上 |
| `sampling_mode` | string | 采样模式 |

### 15.6 N6-C 接口使用要求

- 前端必须分别调用：
  - `GET /api/sensor-nodes` 获取三节点卡片、在线状态、最近上报；
  - `GET /api/telemetry/latest?node_id=env-01`、`...pir-01`、`...smoke-01` 获取各节点最新值；
  - `GET /api/telemetry/series?node_id=<node_id>&hours=24` 获取各自历史图表。
- 严禁省略 `node_id` 取全局 latest/series 后混合展示。
- 前端当前 `api/client.js` 无 Token 注入且 `getWithFallback` 会静默回退 `mock/data.js`；N6-C 必须移除/隔离静默 mock fallback，明确展示真实数据加载中、空数据、离线、401/404/网络错误状态。
- 后端不通过 WebSocket 推送遥测/状态，N6-C 需采用轮询或后续单独授权扩展 WebSocket；轮询间隔应避免高于固件上报频率造成前端过载。

---

## 16. 是否具备进入 N6-C 的条件

**可以进入 N6-C，但必须处理前端自身缺口。**

### 已可靠的后端能力

- 三节点身份、Topic/payload 一致性、用户归属验证。
- 三节点正常遥测入库、字段按板型隔离、无真实称重记录、普通 ADC 不自动置 `smoke_alarm=true`。
- `sensor-nodes`、`telemetry/latest?node_id=`、`telemetry/series?node_id=&hours=` 按用户/按节点查询。
- 重复消息幂等、乱序历史保存与最新/`last_seen` 防倒退。
- 离线/恢复状态处理、离线告警去重、非法消息/时间戳/字段类型防护。
- 全量后端测试 97 项通过，无回归。

### 已修复问题

- P1 Topic/payload 不一致导致错误归属。
- P2 缺失 `node_id` 默认写入 `bowls-01`。
- P3 stale online 状态回退 `last_seen_ts_ms`。
- P4 非法 `ts_ms` 异常/异常值处理。
- P5 非法数值字段类型/NaN 清洗。
- P6 跨板型字段注入及虚假告警。

### 暂时保留的限制

- 前缀式字段白名单与旧节点兼容边界。
- 显式 `smoke_alarm` 旧协议兼容及既有 1500 mV 阈值行为。
- 无数据库唯一约束下的并发幂等窗口。
- WebSocket 不推送遥测/状态。
- series 仅支持 `hours`，无任意区间/分页。
- 全 NULL 空遥测记录、无未来时间上界。
- 未做实板 LWT 验证；运行中容器未重建。

### 前端 N6-C 必须使用的接口与字段

- 接口：`GET /api/sensor-nodes`、`GET /api/telemetry/latest?node_id=`、`GET /api/telemetry/series?node_id=&hours=`，均带 `Authorization: Bearer`。
- 字段：见第 15.5 节表格；核心映射为 `env-01 -> temp_c/humidity/illuminance`、`pir-01 -> pir_motion`、`smoke-01 -> smoke_mv`；`food_g/water_g` 不得作为真实称重展示；`smoke_mv` 必须带未标定原始 ADC 声明；`pir_motion` 仅为人体/热源活动提示。

**最终状态：`N6_B_READY_WITH_LIMITATIONS`。本阶段结束，未自动进入 N6-C，等待审阅与后续授权。**
