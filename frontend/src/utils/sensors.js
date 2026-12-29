import { formatTime } from './format.js'

export const DATA_SOURCE = { REAL: 'REAL', MOCK: 'MOCK' }

export const NODE_STATUS = {
  ONLINE: 'ONLINE',
  OFFLINE: 'OFFLINE',
  UNKNOWN: 'UNKNOWN',
  STALE: 'STALE'
}

export const SMOKE_DISCLAIMER = '未经标定的原始 ADC 读数，不代表 ppm 或准确烟雾浓度。'

export const SIMULATED_WEIGHT_NOTICE =
  '食盆/水盆重量为软件模拟数据（SIMULATED，非真实硬件称重），本页不展示模拟重量，也不触发真实低重量告警。'

export const SENSOR_NODE_DEFS = {
  'env-01': { name: '环境监测设备', board: 'E53-IA1', kind: 'env', description: '温度、湿度、光照' },
  'pir-01': { name: '活动监测设备', board: 'E53-IS1', kind: 'pir', description: 'PIR 人体/热源活动检测' },
  'smoke-01': { name: '烟感监测设备', board: 'E53-SF1', kind: 'smoke', description: 'MQ-2 原始 ADC 电压读数' }
}

const PREFERRED_ORDER = ['env-01', 'pir-01', 'smoke-01']

const SENSOR_KIND_BY_PREFIX = {
  env: { board: 'E53-IA1', kind: 'env', description: '温度、湿度、光照' },
  pir: { board: 'E53-IS1', kind: 'pir', description: 'PIR 人体/热源活动检测' },
  smoke: { board: 'E53-SF1', kind: 'smoke', description: 'MQ-2 原始 ADC 电压读数' }
}

export function inferSensorKind(nodeId) {
  const id = String(nodeId || '')
  const prefix = id.split('-')[0]
  return SENSOR_KIND_BY_PREFIX[prefix] ? prefix : ''
}

export function isSupportedSensorNodeId(nodeId) {
  return Boolean(inferSensorKind(nodeId))
}

export function getNodeDef(nodeId) {
  if (SENSOR_NODE_DEFS[nodeId]) return SENSOR_NODE_DEFS[nodeId]
  const kind = inferSensorKind(nodeId)
  if (kind) {
    return {
      name: nodeId || '未知节点',
      ...SENSOR_KIND_BY_PREFIX[kind]
    }
  }
  return {
    name: nodeId || '未知节点',
    board: '未知板型',
    kind: 'unknown',
    description: '未识别设备'
  }
}

export function sortSensorNodes(nodes = []) {
  return [...nodes].sort((a, b) => {
    const ai = PREFERRED_ORDER.indexOf(a.node_id)
    const bi = PREFERRED_ORDER.indexOf(b.node_id)
    if (ai !== -1 || bi !== -1) return (ai === -1 ? 999 : ai) - (bi === -1 ? 999 : bi)
    return String(a.node_id || '').localeCompare(String(b.node_id || ''))
  })
}

export function filterSensorNodes(nodes = []) {
  return nodes.filter((node) => Boolean(SENSOR_NODE_DEFS[node.node_id] || inferSensorKind(node.node_id)))
}

export function nodeStatusCode(online) {
  if (online === true) return NODE_STATUS.ONLINE
  if (online === false) return NODE_STATUS.OFFLINE
  return NODE_STATUS.UNKNOWN
}

export function describeNodeStatus(online) {
  if (online === true) return '在线 · ONLINE'
  if (online === false) return '离线 · OFFLINE'
  return '状态未知 · UNKNOWN'
}

export function buildSensorCards(nodes = []) {
  const bearPiNodes = filterSensorNodes(nodes)
  return sortSensorNodes(bearPiNodes).map((node) => {
    const def = getNodeDef(node.node_id)
    return {
      node_id: node.node_id,
      name: node.name || def.name,
      board: def.board,
      kind: def.kind,
      description: def.description,
      online: node.online === true,
      status_code: nodeStatusCode(node.online),
      last_seen_ts_ms: finiteOrNull(node.last_seen_ts_ms),
      sampling_mode: node.sampling_mode || null,
      data_source: DATA_SOURCE.REAL
    }
  })
}

export function finiteOrNull(value) {
  if (typeof value !== 'number' || !Number.isFinite(value)) return null
  return value
}

export function formatNumber(value, digits = 1) {
  const number = finiteOrNull(value)
  if (number === null) return '--'
  return number.toFixed(digits).replace(/\.?0+$/, '')
}

export function formatPirState(value) {
  if (value === true) return '检测到人体/热源活动'
  if (value === false) return '未检测到人体/热源活动'
  return '暂无有效数据'
}

export function formatSmokeAlarm(value) {
  if (value === true) return '现有后端规则：告警'
  if (value === false) return '现有后端规则：未告警'
  return '暂无有效数据'
}

export function resolveLastActivityTs(latest, previousTs = null) {
  if (latest?.pir_motion === true && Number.isFinite(latest.ts_ms)) return latest.ts_ms
  return previousTs ?? null
}

export function describeLastActivity(tsMs) {
  return tsMs ? `最近活动时间：${formatTime(tsMs)}` : '本次页面会话尚未检测到活动'
}

export function buildSensorSummary(kind, latest) {
  if (!latest) return []
  if (kind === 'env') {
    return [
      { key: 'temp_c', label: '温度', value: formatNumber(latest.temp_c, 1), unit: '℃' },
      { key: 'humidity', label: '相对湿度', value: formatNumber(latest.humidity, 1), unit: '%RH' },
      { key: 'illuminance', label: '光照', value: formatNumber(latest.illuminance, 1), unit: 'lux' }
    ]
  }
  if (kind === 'pir') {
    return [{ key: 'pir_motion', label: 'PIR 人体/热源活动', text: formatPirState(latest.pir_motion) }]
  }
  if (kind === 'smoke') {
    return [{ key: 'smoke_mv', label: 'MQ-2 原始 ADC', value: formatNumber(latest.smoke_mv, 1), unit: 'mV' }]
  }
  return []
}

export function describeOffline(online) {
  return online ? '在线' : '离线'
}

export function formatShortTime(tsMs) {
  const ts = finiteOrNull(tsMs)
  if (ts === null) return ''
  const d = new Date(ts)
  const pad = (n) => String(n).padStart(2, '0')
  return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

export function buildChartOption(nodeId, rows = []) {
  const kind = getNodeDef(nodeId).kind
  const sorted = [...rows].sort((a, b) => (a.ts_ms || 0) - (b.ts_ms || 0))
  const times = sorted.map((item) => formatShortTime(item.ts_ms))
  const base = {
    tooltip: { trigger: 'axis' },
    grid: { left: 56, right: 56, top: 42, bottom: 32 },
    xAxis: { type: 'category', data: times, boundaryGap: false },
    dataZoom: sorted.length > 60 ? [{ type: 'inside' }, { type: 'slider', height: 16 }] : undefined
  }

  if (kind === 'env') {
    return {
      ...base,
      legend: { data: ['温度(℃)', '相对湿度(%RH)', '光照(lux)'] },
      yAxis: [
        { type: 'value', name: '℃ / %RH' },
        { type: 'value', name: 'lux' }
      ],
      series: [
        {
          name: '温度(℃)',
          type: 'line',
          yAxisIndex: 0,
          showSymbol: false,
          connectNulls: false,
          data: sorted.map((item) => finiteOrNull(item.temp_c))
        },
        {
          name: '相对湿度(%RH)',
          type: 'line',
          yAxisIndex: 0,
          showSymbol: false,
          connectNulls: false,
          data: sorted.map((item) => finiteOrNull(item.humidity))
        },
        {
          name: '光照(lux)',
          type: 'line',
          yAxisIndex: 1,
          showSymbol: false,
          connectNulls: false,
          data: sorted.map((item) => finiteOrNull(item.illuminance))
        }
      ]
    }
  }

  if (kind === 'pir') {
    return {
      ...base,
      grid: { left: 56, right: 24, top: 42, bottom: 32 },
      legend: { data: ['PIR 活动'] },
      yAxis: {
        type: 'value',
        min: 0,
        max: 1,
        interval: 1,
        axisLabel: { formatter: (value) => (value === 1 ? '检测到' : value === 0 ? '未检测到' : '') }
      },
      series: [
        {
          name: 'PIR 活动',
          type: 'line',
          step: 'end',
          showSymbol: false,
          connectNulls: false,
          data: sorted.map((item) => (typeof item.pir_motion === 'boolean' ? (item.pir_motion ? 1 : 0) : null))
        }
      ]
    }
  }

  if (kind === 'smoke') {
    return {
      ...base,
      grid: { left: 64, right: 24, top: 42, bottom: 32 },
      legend: { data: ['MQ-2 原始 ADC(mV)'] },
      yAxis: { type: 'value', name: 'mV' },
      series: [
        {
          name: 'MQ-2 原始 ADC(mV)',
          type: 'line',
          showSymbol: false,
          connectNulls: false,
          data: sorted.map((item) => finiteOrNull(item.smoke_mv))
        }
      ]
    }
  }

  return { ...base, series: [] }
}
