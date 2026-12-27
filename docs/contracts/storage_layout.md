# 存储路径与文件约定

## 目录

```text
storage/
├─ recordings/{camera_id}/{YYYY-MM-DD}/   普通监控录像分段
├─ clips/{event_id}.mp4                    进食/饮水/异常事件片段
├─ snapshots/{camera_id}/{event_id}.jpg    事件抓拍图片
└─ reference_images/{cat_id}/             猫参考图片（后续个体识别扩展预留，第一版不参与识别）
```

## 录像分段

- 普通监控录像默认按 **1～2 分钟**分段，便于事件片段快速截取
- 保存最近 7 天，超期目录由后台清理任务删除并循环覆盖
- 文件格式优先 MP4（H.264），保证手机/电脑浏览器可回放
- 文件命名建议：`{camera_id}_{YYYYMMDD_HHMMSS}.mp4`
- 每段录像记录 `start_ts_ms`、`end_ts_ms` 写入 recordings 表用于时间轴索引

## 事件片段

- 进食、饮水、异常事件关联片段单独保存到 `storage/clips/{event_id}.mp4`
- 不随 7 天普通录像清理而删除
- 事件记录中保存 `clip_path`，回放页点击事件或时间轴标记时使用
- 后台通过 `/api/events/{event_id}/clip` 返回片段是否可用及播放地址，通过 `/api/events/{event_id}/clip/file` 提供 MP4 文件

## 清理与文件访问

- 录像保留天数读取数据库设置 `recording_retention_days`（默认 7 天），修改设置后下一次清理生效
- 后台定时清理只处理 `storage/recordings/` 下的过期 `.mp4` 文件和对应过期记录，不清理 `storage/clips/`、`storage/snapshots/`、`storage/reference_images/`
- 清理时删除过期录像文件，但保留数据库 `recordings` 记录并将其 `status` 更新为 `deleted`；默认查询不返回已删除记录
- 录像与片段文件只通过后台接口访问，后台校验路径必须位于 `storage_dir` 对应子目录内，不暴露服务器任意路径

## 码率与容量

- 摄像头设置为 H.264 编码：2 路时每路 ≤1.5Mbps，3 路时每路 ≤1Mbps
- 录像总码率控制在约 2.5～3Mbps，7 天约占用 190～230GB
- 当前笔记本 1TB NVMe SSD 可用空间约 489GB，其中 F 盘约 254GB

## 时间与网络

- 所有时间戳使用 epoch 毫秒 `ts_ms`
- 主机、传感器节点（当前 BearPi-HM Nano 2 / 兼容 ESP32-S3）、摄像头、手机热点客户端保持时间同步
- 不采购路由器：使用现有手机 2.4GHz 热点连接笔记本、传感器节点与手机
- 首台摄像头通过网线直连笔记本以太网口，双端配置同网段静态 IP（不设网关）
- 第 2 台摄像头加入时再通过 5 口交换机扩展有线网口
