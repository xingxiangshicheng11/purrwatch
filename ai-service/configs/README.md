# 配置文件说明

| 文件 | 用途 |
|---|---|
| `cam_bowls.yaml` | 第 1 台摄像头（食盆/水盆区）完整模板，含区域事件、进食饮水候选、个体识别、异常规则 |
| `cam_living.yaml` | 第 2 台摄像头（客厅活动区）模板，仅活动/禁入/异常规则，不含进食饮水联动 |

## 约定

- 每路摄像头一份 YAML，`camera_id` 必须与设备/后台中的摄像头编号一致；`client_id` 全局唯一
- 坐标统一为 0~1 归一化值，原点左上角，x 向右、y 向下；多边形顶点按顺序首尾相连
- 运行方式（P1 骨架实现后）：

```powershell
# 离线模式：不连 MQTT，输出 JSONL
E:\miniconda3\envs\purrwatch\python.exe -m app.main --config configs\cam_bowls.yaml --dry-run --jsonl outputs\cam_bowls.jsonl

# MQTT 模式：连接 pet/sensor 同一 Broker
E:\miniconda3\envs\purrwatch\python.exe -m app.main --config configs\cam_bowls.yaml
```

- 命令行参数（如 `--source`、`--realtime`、`--dry-run`）优先级高于 YAML 中的同名字段
- 修改阈值/ROI 后先跑 `C001`～`C012` 对应素材回归，确认事件不漏不重再提交
- 字段含义详见 `cam_bowls.yaml` 行内注释；契约字段见 `docs/contracts/mqtt_topics.md`
