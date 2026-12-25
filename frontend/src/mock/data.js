const now = Date.now()

export const cameras = [
  {
    id: 'cam_bowls',
    name: '食盆水盆区',
    location: '餐厅食盆水盆附近',
    rtsp_url: 'rtsp://192.168.1.64:554/Streaming/Channels/101',
    hls_url: 'http://127.0.0.1:8888/cam_bowls/index.m3u8',
    status: 'online',
    created_ts_ms: now
  },
  {
    id: 'cam_living',
    name: '客厅活动区',
    location: '客厅',
    rtsp_url: 'rtsp://192.168.1.65:554/Streaming/Channels/101',
    hls_url: 'http://127.0.0.1:8888/cam_living/index.m3u8',
    status: 'offline',
    created_ts_ms: now
  }
]

export const cats = [
  { id: 1, name: '猫A', breed: '橘猫', age: 2, weight_kg: 4.5, reference_images: [], created_ts_ms: now },
  { id: 2, name: '猫B', breed: '奶牛猫', age: 3, weight_kg: 4.1, reference_images: [], created_ts_ms: now },
  { id: 3, name: '猫C', breed: '三花猫', age: 1, weight_kg: 3.2, reference_images: [], created_ts_ms: now }
]

export const events = [
  {
    id: 'evt-demo-0001',
    camera_id: 'cam_bowls',
    event_type: 'suspected_eating',
    category: 'eating',
    cat_id: null,
    identity: 'uncertain',
    confidence: 0.86,
    start_ts_ms: now - 8 * 60 * 1000,
    end_ts_ms: now - 4 * 60 * 1000,
    weight_change_g: -18.0,
    clip_path: 'storage/clips/evt-demo-0001.mp4',
    meta: { zone: 'food', duration_s: 240 },
    created_ts_ms: now
  },
  {
    id: 'evt-demo-0002',
    camera_id: 'cam_bowls',
    event_type: 'suspected_drinking',
    category: 'drinking',
    cat_id: null,
    identity: 'uncertain',
    confidence: 0.81,
    start_ts_ms: now - 26 * 60 * 1000,
    end_ts_ms: now - 24 * 60 * 1000,
    weight_change_g: -32.0,
    clip_path: 'storage/clips/evt-demo-0002.mp4',
    meta: { zone: 'water', duration_s: 120 },
    created_ts_ms: now
  },
  {
    id: 'evt-demo-0003',
    camera_id: 'cam_bowls',
    event_type: 'suspected_eating',
    category: 'eating',
    cat_id: null,
    identity: 'uncertain',
    confidence: 0.42,
    start_ts_ms: now - 58 * 60 * 1000,
    end_ts_ms: now - 55 * 60 * 1000,
    weight_change_g: -9.0,
    clip_path: 'storage/clips/evt-demo-0003.mp4',
    meta: { zone: 'food', duration_s: 180 },
    created_ts_ms: now
  },
  {
    id: 'evt-demo-0004',
    camera_id: 'cam_living',
    event_type: 'anomaly_temp_high',
    category: 'anomaly',
    cat_id: null,
    identity: 'uncertain',
    confidence: 0.95,
    start_ts_ms: now - 41 * 60 * 1000,
    end_ts_ms: now - 40 * 60 * 1000,
    weight_change_g: null,
    clip_path: null,
    meta: { threshold_c: 30.0 },
    created_ts_ms: now
  },
  {
    id: 'evt-demo-0005',
    camera_id: 'cam_bowls',
    event_type: 'anomaly_bowl_tipped',
    category: 'anomaly',
    cat_id: null,
    identity: 'uncertain',
    confidence: 0.78,
    start_ts_ms: now - 74 * 60 * 1000,
    end_ts_ms: now - 73 * 60 * 1000,
    weight_change_g: -420.0,
    clip_path: 'storage/clips/evt-demo-0005.mp4',
    meta: { zone: 'water' },
    created_ts_ms: now
  },
  {
    id: 'evt-demo-0006',
    camera_id: 'cam_bowls',
    event_type: 'anomaly_smoke',
    category: 'anomaly',
    cat_id: null,
    identity: 'uncertain',
    confidence: 1.0,
    start_ts_ms: now - 12 * 60 * 1000,
    end_ts_ms: now - 12 * 60 * 1000,
    weight_change_g: null,
    clip_path: null,
    meta: { source: 'smoke_sensor', node_id: 'smoke-01', smoke_mv: 1800.0, threshold_mv: 1500.0 },
    created_ts_ms: now
  }
]

export const latestTelemetry = {
  id: 24,
  node_id: 'bowls-01',
  ts_ms: now,
  food_g: 320.5,
  water_g: 1250.0,
  temp_c: 24.6,
  humidity: 52.0,
  smoke_mv: 86.0,
  smoke_alarm: false,
  sampling_mode: 'normal'
}

export const telemetrySeries = Array.from({ length: 24 }, (_, i) => {
  const ts = now - (23 - i) * 3600 * 1000
  return {
    id: i + 1,
    node_id: 'bowls-01',
    ts_ms: ts,
    food_g: Number((400 - i * 3.2).toFixed(1)),
    water_g: Number((1300 - i * 4).toFixed(1)),
    temp_c: Number((23.8 + (i % 12) * 0.25).toFixed(1)),
    humidity: Number((48 + (i % 7) * 1.5).toFixed(1)),
    sampling_mode: 'normal'
  }
})

export const recordings = cameras.flatMap((cam) =>
  Array.from({ length: 5 }, (_, i) => ({
    id: cam.id === 'cam_bowls' ? i + 1 : i + 10,
    camera_id: cam.id,
    file_path: `storage/recordings/${cam.id}/demo_${i + 1}.mp4`,
    start_ts_ms: now - (i + 1) * 120 * 1000,
    end_ts_ms: now - i * 120 * 1000,
    size_mb: 12.5,
    status: 'ready'
  }))
)

export const devices = [
  {
    id: 'ac_living',
    name: '客厅空调',
    device_type: 'ac',
    online: true,
    state: { power: 'off', target_temp_c: 26 },
    authorized: true,
    created_ts_ms: now
  },
  {
    id: 'fan_living',
    name: '客厅风扇',
    device_type: 'fan',
    online: true,
    state: { power: 'off' },
    authorized: false,
    created_ts_ms: now
  },
  {
    id: 'humidifier_living',
    name: '加湿器',
    device_type: 'humidifier',
    online: false,
    state: { power: 'off' },
    authorized: false,
    created_ts_ms: now
  },
  {
    id: 'feeder_01',
    name: '智能出粮器',
    device_type: 'pet_feeder',
    online: true,
    state: { power: 'on', last_feed_portions: 0 },
    authorized: false,
    created_ts_ms: now
  }
]

export const alerts = [
  {
    id: 1,
    event_id: 'evt-demo-0004',
    level: 'warning',
    title: '室内温度过高',
    message: '检测到客厅温度超过设定范围，请查看现场情况',
    created_ts_ms: now - 40 * 60 * 1000,
    read: false
  },
  {
    id: 2,
    event_id: 'evt-demo-0005',
    level: 'critical',
    title: '疑似水盆倾倒',
    message: '水盆重量突然下降，建议查看回放片段',
    created_ts_ms: now - 73 * 60 * 1000,
    read: false
  },
  {
    id: 3,
    event_id: 'evt-demo-0001',
    level: 'info',
    title: '猫A疑似进食',
    message: '8 分钟前检测到猫A在食盆区域活动，重量减少 18g',
    created_ts_ms: now - 7 * 60 * 1000,
    read: true
  }
]

export const autoRules = [
  {
    id: 1,
    device_id: 'ac_living',
    description: '室内温度高于 30℃ 自动开启空调',
    condition: { metric: 'temp_c', operator: '>=', value: 30, action: 'turn_on' },
    enabled: true,
    created_ts_ms: now
  },
  {
    id: 2,
    device_id: 'fan_living',
    description: '室内温度高于 28℃ 自动开启风扇',
    condition: { metric: 'temp_c', operator: '>=', value: 28, action: 'turn_on' },
    enabled: false,
    created_ts_ms: now
  }
]

export const commands = [
  {
    id: 1,
    command_id: 'cmd-demo-0001',
    device_id: 'ac_living',
    command: 'turn_off',
    params: {},
    status: 'success',
    message: 'demo command applied',
    issued_ts_ms: now - 20 * 60 * 1000,
    acked_ts_ms: now - 20 * 60 * 1000 + 350
  }
]
