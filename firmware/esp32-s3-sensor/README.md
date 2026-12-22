# ESP32-S3 传感器节点骨架

当前仅保留目录与接口约定，真实驱动与采集逻辑待后续实现。

## 计划硬件

- ESP32-S3 DevKit N16R8
- HX711 模块 × 2（3.3V 电平兼容；若模块 5V 供电，DOUT 需电平转换后接 ESP32-S3）
- 5kg 四线称重传感器 × 2（食盆、水盆）
- SHT31 I2C 温湿度模块（3.3V）

## 计划实现

- 读取两路重量与温湿度
- 平时约 1Hz 上传 `pet/sensor/bowls-01/telemetry`
- 收到 `pet/sensor/bowls-01/cmd/sampling` 的 `focus` 指令后切换到 5～10Hz，超时后自动恢复 `normal`
- 心跳与离线状态使用 MQTT LWT
- 通过手机 2.4GHz 热点连接 MQTT Broker（笔记本 IP）

## 引脚与 Topic

具体引脚在硬件接线阶段确认并补充；MQTT 字段见 `docs/contracts/mqtt_topics.md`。
