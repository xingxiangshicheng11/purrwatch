import assert from 'node:assert/strict'
import test from 'node:test'

import {
  buildChartOption,
  buildSensorCards,
  buildSensorSummary,
  describeNodeStatus,
  describeOffline,
  formatNumber,
  formatPirState,
  formatSmokeAlarm,
  getNodeDef,
  isSupportedSensorNodeId,
  resolveLastActivityTs,
  SIMULATED_WEIGHT_NOTICE,
  SMOKE_DISCLAIMER
} from '../src/utils/sensors.js'
import { createPoller } from '../src/utils/polling.js'

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms))

test('三节点列表按设备定义映射板型、在线状态和真实数据来源', () => {
  const cards = buildSensorCards([
    { node_id: 'bowls-01', online: true, last_seen_ts_ms: 1700000000000 },
    { node_id: 'smoke-01', online: false, last_seen_ts_ms: 1700000000000 },
    { node_id: 'env-01', online: true, last_seen_ts_ms: 1700000001000 },
    { node_id: 'pir-01', online: true, last_seen_ts_ms: null }
  ])
  assert.deepEqual(
    cards.map((item) => item.node_id),
    ['env-01', 'pir-01', 'smoke-01']
  )
  assert.equal(cards[0].board, 'E53-IA1')
  assert.equal(cards[1].board, 'E53-IS1')
  assert.equal(cards[2].board, 'E53-SF1')
  assert.equal(cards[0].online, true)
  assert.equal(cards[0].status_code, 'ONLINE')
  assert.equal(cards[2].online, false)
  assert.equal(cards[2].status_code, 'OFFLINE')
  assert.equal(cards[2].data_source, 'REAL')
  assert.equal(describeOffline(false), '离线')
  assert.equal(describeOffline(true), '在线')
  assert.equal(describeNodeStatus(true), '在线 · ONLINE')
  assert.equal(describeNodeStatus(false), '离线 · OFFLINE')
  assert.equal(describeNodeStatus(null), '状态未知 · UNKNOWN')
  assert.equal(buildSensorCards([{ node_id: 'env-01', online: undefined }])[0].status_code, 'UNKNOWN')
})

test('env-* / pir-* / smoke-* 自定义节点动态识别，未知节点和 bowls-01 不进入三节点卡片', () => {
  const cards = buildSensorCards([
    { node_id: 'env-02', name: '二号环境节点', online: true },
    { node_id: 'pir-02', online: false },
    { node_id: 'smoke-02', online: true },
    { node_id: 'bowls-01', online: true },
    { node_id: 'test_ui_sensor_01', online: true }
  ])
  assert.deepEqual(
    cards.map((item) => item.node_id),
    ['env-02', 'pir-02', 'smoke-02']
  )
  assert.equal(cards[0].name, '二号环境节点')
  assert.equal(cards[0].kind, 'env')
  assert.equal(cards[0].board, 'E53-IA1')
  assert.equal(cards[1].kind, 'pir')
  assert.equal(cards[2].kind, 'smoke')
  assert.equal(getNodeDef('env-03').kind, 'env')
  assert.equal(getNodeDef('unknown-01').kind, 'unknown')
  assert.equal(isSupportedSensorNodeId('env-02'), true)
  assert.equal(isSupportedSensorNodeId('pir-02'), true)
  assert.equal(isSupportedSensorNodeId('smoke-02'), true)
  assert.equal(isSupportedSensorNodeId('test_ui_sensor_01'), false)
})

test('三节点字段映射正确，null 不替换为 0', () => {
  assert.deepEqual(
    buildSensorSummary('env', { temp_c: 24.7, humidity: 52, illuminance: 302.4 }).map((item) => [
      item.key,
      item.value,
      item.unit
    ]),
    [
      ['temp_c', '24.7', '℃'],
      ['humidity', '52', '%RH'],
      ['illuminance', '302.4', 'lux']
    ]
  )
  assert.deepEqual(
    buildSensorSummary('env', { temp_c: null, humidity: null, illuminance: null }).map((item) => item.value),
    ['--', '--', '--']
  )
  assert.equal(formatNumber(0), '0')
  assert.equal(formatNumber(null), '--')
  assert.equal(formatNumber(Number.NaN), '--')

  assert.equal(formatPirState(true), '检测到人体/热源活动')
  assert.equal(formatPirState(false), '未检测到人体/热源活动')
  assert.equal(formatPirState(null), '暂无有效数据')
  assert.equal(formatPirState(false).includes('猫'), false)

  assert.deepEqual(
    buildSensorSummary('smoke', { smoke_mv: 63.4 }).map((item) => [item.key, item.value, item.unit]),
    [['smoke_mv', '63.4', 'mV']]
  )
  assert.equal(formatSmokeAlarm(null), '暂无有效数据')
  assert.equal(formatSmokeAlarm(true).includes('后端规则'), true)
  assert.equal(SMOKE_DISCLAIMER, '未经标定的原始 ADC 读数，不代表 ppm 或准确烟雾浓度。')
})

test('模拟称重不出现在三节点卡片、摘要或图表中', () => {
  assert.match(SIMULATED_WEIGHT_NOTICE, /模拟数据/)
  assert.match(SIMULATED_WEIGHT_NOTICE, /SIMULATED/)
  assert.match(SIMULATED_WEIGHT_NOTICE, /不展示模拟重量/)
  const envSummary = buildSensorSummary('env', {
    temp_c: 24,
    humidity: 50,
    illuminance: 300,
    food_g: 999,
    water_g: 999
  })
  assert.deepEqual(
    envSummary.map((item) => item.key),
    ['temp_c', 'humidity', 'illuminance']
  )
  const smokeSummary = buildSensorSummary('smoke', { smoke_mv: 60, food_g: 12, water_g: 34 })
  assert.deepEqual(
    smokeSummary.map((item) => item.key),
    ['smoke_mv']
  )
  for (const nodeId of ['env-01', 'pir-01', 'smoke-01']) {
    const option = buildChartOption(nodeId, [
      {
        ts_ms: 1000,
        temp_c: 24,
        humidity: 50,
        illuminance: 300,
        pir_motion: true,
        smoke_mv: 60,
        food_g: 12,
        water_g: 34
      }
    ])
    const names = option.series.map((item) => item.name).join('|')
    assert.equal(names.includes('食盆'), false)
    assert.equal(names.includes('水盆'), false)
  }
})

test('PIR 图表保留 null，不补造 0；最近活动时间只取真实 true 记录', () => {
  const option = buildChartOption('pir-01', [
    { ts_ms: 1000, pir_motion: null },
    { ts_ms: 2000, pir_motion: false },
    { ts_ms: 3000, pir_motion: true }
  ])
  assert.deepEqual(option.series[0].data, [null, 0, 1])
  assert.equal(resolveLastActivityTs({ pir_motion: true, ts_ms: 3000 }, null), 3000)
  assert.equal(resolveLastActivityTs({ pir_motion: false, ts_ms: 4000 }, 3000), 3000)
  assert.equal(resolveLastActivityTs({ pir_motion: null, ts_ms: 5000 }, null), null)
})

test('图表对缺失字段保留 null，且不包含重量系列', () => {
  const envOption = buildChartOption('env-01', [
    { ts_ms: 1000, temp_c: 24, humidity: null, illuminance: null },
    { ts_ms: 2000, temp_c: null, humidity: 50, illuminance: 300 }
  ])
  assert.deepEqual(envOption.series[0].data, [24, null])
  assert.deepEqual(envOption.series[1].data, [null, 50])
  assert.deepEqual(envOption.series[2].data, [null, 300])
  assert.equal(envOption.series.length, 3)

  const smokeOption = buildChartOption('smoke-01', [{ ts_ms: 1000, smoke_mv: null }])
  assert.deepEqual(smokeOption.series[0].data, [null])
  assert.equal(smokeOption.series[0].name.includes('ppm'), false)
})

test('轮询启动、防止请求重叠，并在 stop 后停止', async () => {
  let calls = 0
  let activeCalls = 0
  let maxActive = 0
  const poller = createPoller({
    intervalMs: 10,
    task: async () => {
      calls += 1
      activeCalls += 1
      maxActive = Math.max(maxActive, activeCalls)
      await sleep(25)
      activeCalls -= 1
    }
  })
  poller.start()
  await sleep(70)
  assert.ok(calls >= 2)
  assert.equal(maxActive, 1)
  assert.equal(poller.isRunning(), true)

  poller.stop()
  const countAfterStop = calls
  await sleep(60)
  assert.equal(calls, countAfterStop)
  assert.equal(poller.isRunning(), false)
})

test('轮询失败后自动重试，网络恢复后继续执行，stop 可清理', async () => {
  let attempts = 0
  let errors = 0
  const poller = createPoller({
    intervalMs: 15,
    onError: () => {
      errors += 1
    },
    task: async () => {
      attempts += 1
      if (attempts === 1) throw new Error('network down')
    }
  })
  poller.start()
  await sleep(70)
  poller.stop()
  assert.ok(attempts >= 2)
  assert.equal(errors, 1)
  assert.equal(poller.isRunning(), false)
  const stoppedAttempts = attempts
  await sleep(40)
  assert.equal(attempts, stoppedAttempts)
})
