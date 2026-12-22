export function formatTime(tsMs) {
  if (!tsMs) return '-'
  const d = new Date(tsMs)
  const pad = (n) => String(n).padStart(2, '0')
  return `${d.getMonth() + 1}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`
}

export function formatDateInput(date = new Date()) {
  const pad = (n) => String(n).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}

export function eventTypeLabel(type) {
  const map = {
    suspected_eating: '疑似进食',
    suspected_drinking: '疑似饮水',
    anomaly_temp_high: '温度异常',
    anomaly_bowl_tipped: '疑似水盆倾倒',
    anomaly_cat_conflict: '疑似猫冲突',
    anomaly_leak: '漏水异常',
    anomaly_smoke: '烟雾异常',
    anomaly_device_offline: '设备离线',
    zone_intrusion: '进入禁区',
    prolonged_stay: '疑似被困',
    abnormal_activity: '异常剧烈活动'
  }
  return map[type] || type
}

export function categoryLabel(category) {
  const map = { eating: '进食', drinking: '饮水', anomaly: '异常' }
  return map[category] || category || '-'
}

export function deviceTypeLabel(type) {
  const map = {
    ac: '空调',
    fan: '风扇',
    humidifier: '加湿器',
    dehumidifier: '除湿器',
    pet_feeder: '智能出粮器',
    water_fountain: '智能饮水机'
  }
  return map[type] || type
}
