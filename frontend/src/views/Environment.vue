<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import * as echarts from 'echarts'
import { api } from '../api/client'
import { formatTime } from '../utils/format'
import {
  buildChartOption,
  buildSensorCards,
  buildSensorSummary,
  describeLastActivity,
  describeNodeStatus,
  filterSensorNodes,
  formatPirState,
  formatSmokeAlarm,
  getNodeDef,
  resolveLastActivityTs,
  SIMULATED_WEIGHT_NOTICE,
  SMOKE_DISCLAIMER
} from '../utils/sensors'

const HOUR_OPTIONS = [1, 6, 24, 72]
const DEFAULT_NODE_IDS = ['env-01', 'pir-01', 'smoke-01']

const selectedNodeId = ref('env-01')
const hours = ref(24)
const nodes = ref([])
const latest = ref(null)
const series = ref([])
const loading = ref(true)
const errorMessage = ref('')
const updatedAt = ref(null)
const lastActivityTs = ref(null)
const loadedNodeId = ref('')
const loadedHours = ref(null)
const chartRef = ref(null)
let chart = null
let controller = null
let requestSequence = 0

const nodeOptions = computed(() => {
  const cards = buildSensorCards(nodes.value)
  if (cards.length) return cards
  return DEFAULT_NODE_IDS.map((nodeId) => buildSensorCards([{ node_id: nodeId, online: false }])[0])
})

const selectedNode = computed(() => nodes.value.find((item) => item.node_id === selectedNodeId.value) || null)
const selectedDef = computed(() => getNodeDef(selectedNodeId.value))
const selectedCard = computed(() => buildSensorCards(nodes.value).find((item) => item.node_id === selectedNodeId.value))
const hasCurrentData = computed(() => loadedNodeId.value === selectedNodeId.value && loadedHours.value === hours.value)
const currentLatest = computed(() => (hasCurrentData.value ? latest.value : null))
const currentSeries = computed(() => (hasCurrentData.value ? series.value : []))
const currentUpdatedAt = computed(() => (hasCurrentData.value ? updatedAt.value : null))
const chartTitle = computed(() => {
  if (selectedDef.value.kind === 'env') return '温度 / 相对湿度 / 光照趋势'
  if (selectedDef.value.kind === 'pir') return 'PIR 人体/热源活动历史'
  if (selectedDef.value.kind === 'smoke') return 'MQ-2 原始 ADC(mV) 历史'
  return '历史数据'
})

function handleResize() {
  chart?.resize()
}

function ensureChart() {
  if (!chartRef.value) return null
  if (chart && chart.getDom() !== chartRef.value) {
    chart.dispose()
    chart = null
  }
  if (!chart) chart = echarts.init(chartRef.value)
  return chart
}

function renderChart() {
  if (!currentSeries.value.length) {
    if (chart) chart.clear()
    return
  }
  const instance = ensureChart()
  if (!instance) return
  instance.setOption(buildChartOption(selectedNodeId.value, currentSeries.value), true)
}

async function loadData() {
  controller?.abort()
  const currentController = new AbortController()
  controller = currentController
  const sequence = ++requestSequence
  const requestedNode = selectedNodeId.value
  const requestedHours = hours.value
  const queryChanged = loadedNodeId.value !== requestedNode || loadedHours.value !== requestedHours
  if (queryChanged) {
    latest.value = null
    series.value = []
    updatedAt.value = null
    loadedNodeId.value = ''
    loadedHours.value = null
    await nextTick()
    renderChart()
  }

  loading.value = true
  errorMessage.value = ''
  try {
    const [nodeData, latestResult, seriesData] = await Promise.all([
      api.getSensorNodes({ signal: currentController.signal }),
      api.getLatestTelemetry(requestedNode, { signal: currentController.signal }).catch((error) => {
        if (error?.status === 404) return null
        throw error
      }),
      api.getTelemetrySeries(requestedNode, requestedHours, { signal: currentController.signal })
    ])
    if (sequence !== requestSequence) return
    nodes.value = filterSensorNodes(Array.isArray(nodeData) ? nodeData : [])
    latest.value = latestResult || null
    series.value = Array.isArray(seriesData) ? seriesData : []
    loadedNodeId.value = requestedNode
    loadedHours.value = requestedHours
    updatedAt.value = Date.now()
    lastActivityTs.value = requestedNode === 'pir-01' ? resolveLastActivityTs(latest.value, lastActivityTs.value) : null
    errorMessage.value = ''
    await nextTick()
    renderChart()
  } catch (error) {
    if (error?.name === 'AbortError') return
    if (sequence !== requestSequence) return
    if (error?.status === 401) errorMessage.value = '登录已过期，请重新登录'
    else errorMessage.value = error?.message || '历史数据加载失败，请稍后重试'
  } finally {
    if (sequence === requestSequence) loading.value = false
  }
}

function retry() {
  loadData()
}

watch([selectedNodeId, hours], () => {
  loadData()
})

onMounted(async () => {
  await loadData()
  window.addEventListener('resize', handleResize)
})

onBeforeUnmount(() => {
  controller?.abort()
  window.removeEventListener('resize', handleResize)
  chart?.dispose()
  chart = null
})
</script>

<template>
  <div>
    <div class="row between page-head">
      <div>
        <h2 class="page-title">三节点历史数据</h2>
        <p class="muted">
          数据来源：真实硬件 <span class="tag ok">REAL</span> · 按节点独立查询后端
          <code>/api/telemetry/series</code>，不混合其他节点字段。
        </p>
      </div>
    </div>

    <div class="card" style="margin-bottom: 12px">
      <div class="row controls-row">
        <label class="field-label" for="history-node">设备</label>
        <select id="history-node" v-model="selectedNodeId" :disabled="loading">
          <option v-for="node in nodeOptions" :key="node.node_id" :value="node.node_id">
            {{ node.name }}（{{ node.node_id }} / {{ node.board }}）
          </option>
        </select>
        <label class="field-label" for="history-hours">时间范围</label>
        <select id="history-hours" v-model.number="hours" :disabled="loading">
          <option v-for="option in HOUR_OPTIONS" :key="option" :value="option">最近 {{ option }} 小时</option>
        </select>
        <button class="btn primary small" type="button" :disabled="loading" @click="retry">
          {{ loading ? '查询中...' : '刷新历史' }}
        </button>
      </div>
      <div class="muted" style="margin-top: 8px">
        页面最近成功刷新：{{ formatTime(currentUpdatedAt) }} · 当前查询节点：{{ selectedNodeId }} · 最近
        {{ hours }} 小时
      </div>
    </div>

    <div v-if="errorMessage" class="alert-banner danger">
      {{ errorMessage }}
      <button class="btn small" type="button" @click="retry">重试</button>
    </div>
    <div v-if="errorMessage && currentLatest" class="muted stale-note">
      查询失败时保留上一次成功查询的数据；当前显示的是缓存数据，时间见采样时间。
    </div>

    <div class="grid-2">
      <div class="card">
        <div class="row between">
          <h3 class="card-title">{{ selectedCard?.name || selectedDef.name }}</h3>
          <span v-if="selectedCard" class="tag" :class="selectedCard.online ? 'ok' : 'danger'">
            {{ describeNodeStatus(selectedCard.online) }}
          </span>
        </div>
        <div class="row card-tags">
          <span class="tag">{{ selectedDef.board }}</span>
          <span class="tag ok">数据来源：真实硬件 REAL</span>
        </div>
        <div class="muted">
          Node ID：{{ selectedNodeId }} · 最近上报：{{ formatTime(selectedNode?.last_seen_ts_ms) }}
        </div>
        <div v-if="selectedCard && !selectedCard.online" class="offline-note">
          节点离线（OFFLINE）：以下保留最后一次有效数据（STALE），不是实时数据。
        </div>

        <div v-if="loading && !currentLatest" class="empty">加载中...</div>
        <div v-else-if="!currentLatest" class="empty">该节点暂无有效遥测数据。</div>
        <template v-else>
          <div v-if="selectedDef.kind === 'env' || selectedDef.kind === 'smoke'" class="metric-grid">
            <div v-for="metric in buildSensorSummary(selectedDef.kind, currentLatest)" :key="metric.key">
              <div class="muted">{{ metric.label }}</div>
              <div class="metric">
                {{ metric.value }}<span class="metric-unit">{{ metric.unit }}</span>
              </div>
            </div>
          </div>
          <div v-else-if="selectedDef.kind === 'pir'" class="pir-block">
            <div class="pir-state">{{ formatPirState(currentLatest.pir_motion) }}</div>
            <div class="muted">{{ describeLastActivity(lastActivityTs) }}</div>
            <div class="muted">PIR 仅表示人体/热源活动，不代表猫识别或猫在场判断。</div>
          </div>
          <div class="muted">数据采样时间：{{ formatTime(currentLatest.ts_ms) }}</div>
          <div v-if="selectedDef.kind === 'smoke'" class="disclaimer">
            {{ SMOKE_DISCLAIMER }}
            <div>后端烟雾告警字段：{{ formatSmokeAlarm(currentLatest.smoke_alarm) }}（不代表已完成传感器标定）</div>
          </div>
        </template>
      </div>

      <div class="card">
        <div class="row between">
          <h3 class="card-title">{{ chartTitle }}</h3>
          <span class="muted">{{ currentSeries.length }} 条历史记录</span>
        </div>
        <div v-if="loading && !currentSeries.length" class="empty">加载历史数据中...</div>
        <div v-else-if="!currentSeries.length" class="empty">所选时间范围暂无历史数据。</div>
        <div v-show="currentSeries.length" ref="chartRef" class="chart-box"></div>
        <div v-if="selectedDef.kind === 'smoke'" class="disclaimer" style="margin-top: 8px">
          {{ SMOKE_DISCLAIMER }}
        </div>
      </div>
    </div>

    <p class="muted simulated-note">{{ SIMULATED_WEIGHT_NOTICE }}</p>
  </div>
</template>
