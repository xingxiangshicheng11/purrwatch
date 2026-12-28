# PurrWatch P1 — AI 双运行时联调

## 边界
以 f79e08a 隔离合并提交为基础。桌面使用用户的单类猫 YOLO26n PyTorch 权重和 ByteTrack；Pi 使用现有 C.7 NCNN FP16 640 和 standalone ByteTrack、Picamera2。共享 Python MQTT/规则适配层。第一版不加载身份模型（Pi ORT 预留），所有业务消息 cat_id=null、identity=uncertain；track_id 是临时 ID。
不需要称重传感器，不发送称重 focus 指令，不从重量生成进食/饮水或水盆倾倒事件。旧 API/DB 可空字段保留兼容，不清除历史数据。进食饮水只表示 ROI 内停留，不能证明吞咽/摄入量；物品倾倒不在当前可识别范围。多猫重叠访问合并成一条疑似事件，活动记录仍逐 track；不跨会话识别猫。

## 接口
- AI→Broker: pet/ai/{camera}/tracking (QoS0, 不 retain, 空帧也发 []), zone/event (QoS1, 不 retain)。归一化 xywh、Unix epoch ms；事件 ID 加 session 后缀。zone 携带 session_id。
- Backend→AI: pet/ai/{camera}/config/roi (QoS1 retain)。后台 PUT /api/settings/roi 管理食盆、水盆单矩形和多个禁区矩形；AI 只接受匹配 camera_id、递增 updated_ts_ms 和合法坐标。未收到 ROI 时只进行 tracking 与无区域依赖的运动规则；更新时结束旧区域活动记录，不生成假进食。
- 断线 tracking 不排队；zone/event 有限内存排队（1000 条，满丢旧），恢复连接补发；退出时最多等待 2 秒确认。不承诺断电、队列溢出或长期离线的可靠送达。
- 视频流仍由原项目媒体链路独立提供，MQTT 不发送视频或图像。Pi LCD 显示已推理的帧和临时 ID，不是 30 FPS 的独立预览流。

## 本地运行
在独立 clone 的 ai-service/ 中复制 configs/p1_cam_bowls.yaml 为 p1_local.yaml；改为实际 camera_id（后台已注册）、Broker LAN IP、端口、账户（不要提交密码）、桌面 weights 绝对路径。Pi 和桌面对同一个 camera_id 不可同时发布。Pi 用原有 C.7 运行时目录及 640 模型，不能仅将输入尺寸改成 384。配置模板的本地区域只供 dry-run。在线以后台 ROI 为准。

桌面（原项目 Python 环境，已装 PyTorch/Ultralytics/OpenCV/Paho）：
```powershell
python -m app.main --config configs/p1_local.yaml --source "E:\path\test.mp4" --dry-run --jsonl outputs/p1_desktop.jsonl --max-frames 100
python -m app.main --config configs/p1_local.yaml --source "E:\path\test.mp4"
```
使用 live 文件模式请保持 realtime=true，避免未来时间戳。真实 GPU/权重未随 bundle 提供。

Pi（复制 ai-service/app 和配置到独立 ~/purrwatch_p1_edge，不覆盖 C.7）：
```bash
cd ~/purrwatch_p1_edge
source ~/purrwatch_pi_runtime/.venv/bin/activate
python -c "import paho.mqtt.client, yaml, cv2, ncnn, picamera2"
python -m app.pi_main --config configs/p1_local.yaml \
  --runtime-src ~/purrwatch_pi_lightweight_pipeline_eval/src \
  --model-dir ~/purrwatch_pi_lightweight_pipeline_eval/models/yolo26n_cat_ncnn_fp16_640 \
  --max-frames 100 --dry-run --jsonl outputs/pi_probe.jsonl --display
```
Paho 缺失时，在现有 venv 中安装 paho-mqtt>=2,<3（不要重装 OpenCV）。在线移除 --dry-run；LCD 先用 `cat /proc/fb` 确认 `fb_ili9486` 编号，再以 `--framebuffer /dev/fb0` 或 `/dev/fb1` 指定，须有写权限，必要时使用 video 组并重新登录；先停止旧 run_camera.py，以免摄像头冲突。

Backend：启用 PURRWATCH_MQTT_ENABLED=true，PURRWATCH_MQTT_HOST 和 PORT 指向组内 Broker，使用测试库。Frontend 使用原项目启动方式、登录并绑定对应摄像头。后台保存 ROI 后检查活动、事件和跟踪 WebSocket。
本机可选真实 Broker 测试：在 backend/ 下安装 amqtt，运行 python -m pytest tests/test_p1_mqtt.py -q；测试通过仅表示合成帧→本地 Broker→后台，不能替代实机验收。

## 组内验收
建议 Backend 负责人组织 Broker/接口及端到端记录；AI/Pi 负责人（你）负责实际检测与 LCD、JSONL；Frontend 负责人验证 ROI 编辑及跟踪/事件页面；共同签字确认同一场景和数据，IoT 同学负责 Broker 配置/网络与环境传感器，不再提供称重。
