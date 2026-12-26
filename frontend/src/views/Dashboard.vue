<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { api } from '../api/client'
import { categoryLabel, eventTypeLabel, formatTime } from '../utils/format'
import { createPoller } from '../utils/polling'
import {
  buildSensorCards,
  buildSensorSummary,
  describeLastActivity,
  describeNodeStatus,
  filterSensorNodes,
  formatPirState,
  formatSmokeAlarm,
  resolveLastActivityTs,
  SIMULATED_WEIGHT_NOTICE,
  SMOKE_DISCLAIMER
} from '../utils/sensors'

const SENSOR_POLL_INTERVAL_MS = 5000

const cameras = ref([])
const events = ref([])
const alerts = ref([])
const overviewLoading = reactive({ cameras: true, events: true, alerts: true })
const overviewErrors = reactive({ cameras: '', events: '', alerts: '' })

const nodes = ref([])
const latestByNode = ref({})
const nodeErrors = ref({})
const lastActivityByNode = ref({})
const sensorLoading = ref(true)
const sensorRefreshing = ref(false)
const sensorsError = ref('')
const sensorsUpdatedAt = ref(null)

const overviewController = new AbortController()

const onlineCameras = computed(() => cameras.value.filter((item) => item.status === 'online').length)
const unreadAlerts = computed(() => alerts.value.filter((item) => !item.read).length)
const cards = computed(() =>
  buildSensorCards(nodes.value).map((card) => ({
    ...card,
    latest: latestByNode.value[card.node_id] || null,
    error: nodeErrors.value[card.node_id] || ''
  }))
)

async function loadSensors({ signal, manual = false } = {}) {
  if (manual) sensorRefreshing.value = true
  try {
    const nodeData = await api.getSensorNodes({ signal })
    const list = filterSensorNodes(Array.isArray(nodeData) ? nodeData : [])
    const settled = await Promise.allSettled(list.map((node) => api.getLatestTelemetry(node.node_id, { signal })))

    const unauthorized = settled.find((result) => result.status === 'rejected' && result.reason?.status === 401)
    if (unauthorized) {
      sensorsError.value = '登录已过期，请重新登录'
      return
    }

    const nextLatest = { ...latestByNode.value }
    const nextErrors = {}
    const nextActivity = { ...lastActivityByNode.value }
    let successCount = 0
    list.forEach((node, index) => {
      const result = settled[index]
      if (result.status === 'fulfilled') {
        nextLatest[node.node_id] = result.value
        nextActivity[node.node_id] = resolveLastActivityTs(result.value, nextActivity[node.node_id])
        successCount += 1
      } else if (result.reason?.name === 'AbortError') {
        nextErrors[node.node_id] = ''
      } else {
        nextErrors[node.node_id] = result.reason?.message || '最新数据获取失败'
      }
    })

    nodes.value = list
    latestByNode.value = nextLatest
    nodeErrors.value = nextErrors
    lastActivityByNode.value = nextActivity
    sensorsError.value = ''
    if (list.length === 0 || successCount > 0 || Object.keys(latestByNode.value).length > 0) {
      sensorsUpdatedAt.value = Date.now()
    }
  } catch (error) {
    if (error?.name === 'AbortError') return
    if (error?.status === 401) {
      sensorsError.value = '登录已过期，请重新登录'
    } else {
      sensorsError.value = error?.message || '获取三节点数据失败'
    }
  } finally {
    sensorLoading.value = false
    if (manual) sensorRefreshing.value = false
  }
}

const sensorPoller = createPoller({
  task: ({ signal }) => loadSensors({ signal }),
  intervalMs: SENSOR_POLL_INTERVAL_MS
})

async function loadCameras() {
  overviewLoading.cameras = true
  try {
    cameras.value = (await api.getCameras({ signal: overviewController.signal })) || []
    overviewErrors.cameras = ''
  } catch (error) {
    if (error?.name !== 'AbortError') overviewErrors.cameras = error?.message || '摄像头数据加载失败'
  } finally {
    overviewLoading.cameras = false
  }
}

async function loadEvents() {
  overviewLoading.events = true
  try {
    events.value = (await api.getEvents({}, { signal: overviewController.signal })) || []
    overviewErrors.events = ''
  } catch (error) {
    if (error?.name !== 'AbortError') overviewErrors.events = error?.message || '事件数据加载失败'
  } finally {
    overviewLoading.events = false
  }
}

async function loadAlerts() {
  overviewLoading.alerts = true
  try {
    alerts.value = (await api.getAlerts({ signal: overviewController.signal })) || []
    overviewErrors.alerts = ''
  } catch (error) {
    if (error?.name !== 'AbortError') overviewErrors.alerts = error?.message || '告警数据加载失败'
  } finally {
    overviewLoading.alerts = false
  }
}

function eventTagClass(category) {
  if (category === 'eating') return 'ok'
  if (category === 'drinking') return ''
  return 'danger'
}

function retrySensors() {
  sensorPoller.refresh()
}

onMounted(() => {
  sensorPoller.start()
  loadCameras()
  loadEvents()
  loadAlerts()
})

onBeforeUnmount(() => {
  sensorPoller.stop()
  overviewController.abort()
})
</script>

<template>
  <div>
    <div class="row between page-head">
      <div>
        <h2 class="page-title">首页概览</h2>
        <p class="muted">真实硬件数据通过 HTTP 轮询刷新，数据来源标识为 REAL。</p>
      </div>
    </div>

    <div class="card sensor-section">
      <div class="row between section-head">
        <div>
          <h3 class="card-title">
            BearPi 三节点真实数据
            <span class="tag ok">REAL</span>
          </h3>
          <div class="muted">
            HTTP 轮询每 {{ SENSOR_POLL_INTERVAL_MS / 1000 }} 秒刷新 · 最近刷新时间：
            {{ formatTime(sensorsUpdatedAt) }}
          </div>
        </div>
        <button class="btn small" type="button" :disabled="sensorRefreshing" @click="retrySensors">
          {{ sensorRefreshing ? '刷新中...' : '立即刷新' }}
        </button>
      </div>

      <div v-if="sensorsError" class="alert-banner danger">
        {{ sensorsError }}
        <button class="btn small" type="button" @click="retrySensors">重试</button>
      </div>
      <div v-if="sensorsError && cards.length" class="muted stale-note">
        网络或服务异常时保留上次有效数据；以下数据不是最新实时数据，请以采样时间为准。
      </div>
      <div v-if="sensorLoading && !cards.length" class="empty">加载三节点数据中...</div>
      <div v-else-if="!cards.length" class="empty">后端未返回任何传感器节点。</div>
      <div v-else class="grid sensor-grid">
        <div v-for="card in cards" :key="card.node_id" class="card sensor-card" :class="{ offline: !card.online }">
          <div class="row between">
            <div class="list-item-title">{{ card.name }}</div>
            <span class="tag" :class="card.online ? 'ok' : 'danger'">{{ describeNodeStatus(card.online) }}</span>
          </div>
          <div class="row card-tags">
            <span class="tag">{{ card.board }}</span>
            <span class="tag ok">数据来源：真实硬件 REAL</span>
          </div>
          <div class="muted">Node ID：{{ card.node_id }} · 最近上报：{{ formatTime(card.last_seen_ts_ms) }}</div>
          <div v-if="!card.online" class="offline-note">
            节点离线（OFFLINE）：以下保留最后一次有效数据（STALE），不是实时数据；最近上报时间
            {{ formatTime(card.last_seen_ts_ms) }}。
          </div>
          <div v-if="card.error" class="inline-error">
            该节点最新数据更新失败：{{ card.error }}。保留上次有效数据（STALE），采样时间
            {{ formatTime(card.latest?.ts_ms) }}。
          </div>
          <div v-if="!card.latest" class="empty">暂无有效遥测数据</div>
          <template v-else>
            <div v-if="card.kind === 'env' || card.kind === 'smoke'" class="metric-grid">
              <div v-for="metric in buildSensorSummary(card.kind, card.latest)" :key="metric.key">
                <div class="muted">{{ metric.label }}</div>
                <div class="metric">
                  {{ metric.value }}<span class="metric-unit">{{ metric.unit }}</span>
                </div>
              </div>
            </div>
            <div v-else-if="card.kind === 'pir'" class="pir-block">
              <div class="pir-state">{{ formatPirState(card.latest.pir_motion) }}</div>
              <div class="muted">{{ describeLastActivity(lastActivityByNode[card.node_id]) }}</div>
              <div class="muted">PIR 仅表示人体/热源活动，不代表猫识别或猫在场判断。</div>
            </div>
            <div class="muted">数据采样时间：{{ formatTime(card.latest.ts_ms) }}</div>
            <div v-if="card.kind === 'smoke'" class="disclaimer">
              {{ SMOKE_DISCLAIMER }}
              <div>后端烟雾告警字段：{{ formatSmokeAlarm(card.latest.smoke_alarm) }}（不代表已完成传感器标定）</div>
            </div>
          </template>
        </div>
      </div>
      <p class="muted simulated-note">{{ SIMULATED_WEIGHT_NOTICE }}</p>
    </div>

    <div class="grid" style="margin-top: 12px">
      <div class="card">
        <div class="row between">
          <div class="card-title">摄像头</div>
          <button class="btn small" type="button" @click="loadCameras">刷新</button>
        </div>
        <div v-if="overviewErrors.cameras" class="inline-error">{{ overviewErrors.cameras }}</div>
        <div v-else-if="overviewLoading.cameras" class="empty">加载中...</div>
        <template v-else>
          <div class="metric">
            {{ onlineCameras }}<span class="metric-unit">/ {{ cameras.length }} 在线</span>
          </div>
          <div class="muted">共 {{ cameras.length }} 路摄像头</div>
        </template>
      </div>
    </div>

    <div class="grid-2" style="margin-top: 12px">
      <div class="card">
        <div class="row between">
          <h3 class="card-title">最新事件</h3>
          <div class="row">
            <button class="btn small" type="button" @click="loadEvents">刷新</button>
            <RouterLink to="/events" class="btn small">查看全部</RouterLink>
          </div>
        </div>
        <div v-if="overviewErrors.events" class="inline-error">{{ overviewErrors.events }}</div>
        <div v-else-if="overviewLoading.events" class="empty">加载中...</div>
        <div v-else-if="!events.length" class="empty">暂无事件</div>
        <div v-else class="list">
          <div v-for="event in events.slice(0, 5)" :key="event.id" class="list-item">
            <div class="list-item-main">
              <div class="list-item-title">
                <span class="tag" :class="eventTagClass(event.category)">{{ categoryLabel(event.category) }}</span>
                {{ eventTypeLabel(event.event_type) }}
              </div>
              <div class="list-item-desc">
                {{ formatTime(event.start_ts_ms) }} · 摄像头 {{ event.camera_id }} · 未知猫（不区分个体）
              </div>
            </div>
            <span class="muted">{{ Math.round((event.confidence || 0) * 100) }}%</span>
          </div>
        </div>
      </div>

      <div class="card">
        <div class="row between">
          <h3 class="card-title">告警提醒</h3>
          <div class="row">
            <button class="btn small" type="button" @click="loadAlerts">刷新</button>
            <RouterLink to="/events" class="btn small">查看告警</RouterLink>
          </div>
        </div>
        <div v-if="overviewErrors.alerts" class="inline-error">{{ overviewErrors.alerts }}</div>
        <div v-else-if="overviewLoading.alerts" class="empty">加载中...</div>
        <template v-else>
          <div class="muted" style="margin-bottom: 8px">未读告警 {{ unreadAlerts }} 条</div>
          <div v-if="!alerts.length" class="empty">暂无告警</div>
          <div v-else class="list">
            <div v-for="alert in alerts.slice(0, 4)" :key="alert.id" class="list-item">
              <div class="list-item-main">
                <div class="list-item-title">
                  <span
                    class="tag"
                    :class="alert.level === 'critical' ? 'danger' : alert.level === 'warning' ? 'warn' : ''"
                  >
                    {{ alert.title }}
                  </span>
                </div>
                <div class="list-item-desc">{{ alert.message }}</div>
              </div>
              <span class="muted">{{ alert.read ? '已读' : '未读' }}</span>
            </div>
          </div>
        </template>
      </div>
    </div>

    <div class="card" style="margin-top: 12px">
      <h3 class="card-title">快捷入口</h3>
      <div class="row">
        <RouterLink to="/live" class="btn primary">实时监控</RouterLink>
        <RouterLink to="/playback" class="btn">回放与事件标记</RouterLink>
        <RouterLink to="/cats" class="btn">猫档案</RouterLink>
        <RouterLink to="/environment" class="btn">三节点历史数据</RouterLink>
        <RouterLink to="/devices" class="btn">设备控制与授权</RouterLink>
      </div>
    </div>
  </div>
</template>
