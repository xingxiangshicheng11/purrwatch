<script setup>
import { computed, onMounted, ref } from 'vue'
import { api } from '../api/client'
import { categoryLabel, eventTypeLabel, formatTime } from '../utils/format'

const cameras = ref([])
const latest = ref(null)
const events = ref([])
const alerts = ref([])
const loading = ref(true)

const onlineCameras = computed(() => cameras.value.filter((item) => item.status === 'online').length)
const unreadAlerts = computed(() => alerts.value.filter((item) => !item.read).length)

async function load() {
  loading.value = true
  const [cameraData, latestData, eventData, alertData] = await Promise.all([
    api.getCameras(),
    api.getLatestTelemetry(),
    api.getEvents(),
    api.getAlerts()
  ])
  cameras.value = cameraData
  latest.value = latestData
  events.value = eventData
  alerts.value = alertData
  loading.value = false
}

function eventTagClass(category) {
  if (category === 'eating') return 'ok'
  if (category === 'drinking') return ''
  return 'danger'
}

onMounted(load)
</script>

<template>
  <div>
    <h2 class="page-title">首页概览</h2>
    <div class="grid">
      <div class="card">
        <div class="card-title">摄像头</div>
        <div class="metric">
          {{ onlineCameras }}<span class="metric-unit">/ {{ cameras.length }} 在线</span>
        </div>
        <div class="muted">共 {{ cameras.length }} 路摄像头</div>
      </div>
      <div class="card">
        <div class="card-title">室内温度</div>
        <div class="metric">{{ latest?.temp_c ?? '-' }}<span class="metric-unit">℃</span></div>
        <div class="muted">湿度 {{ latest?.humidity ?? '-' }}%</div>
      </div>
      <div class="card">
        <div class="card-title">食盆重量</div>
        <div class="metric">{{ latest?.food_g ?? '-' }}<span class="metric-unit">g</span></div>
        <div class="muted">更新于 {{ formatTime(latest?.ts_ms) }}</div>
      </div>
      <div class="card">
        <div class="card-title">水盆重量</div>
        <div class="metric">{{ latest?.water_g ?? '-' }}<span class="metric-unit">g</span></div>
        <div class="muted">1g ≈ 1mL</div>
      </div>
    </div>

    <div class="grid-2" style="margin-top: 12px">
      <div class="card">
        <div class="row between">
          <h3 class="card-title">最新事件</h3>
          <RouterLink to="/events" class="btn small">查看全部</RouterLink>
        </div>
        <div v-if="loading" class="empty">加载中...</div>
        <div v-else-if="!events.length" class="empty">暂无事件</div>
        <div v-else class="list">
          <div v-for="event in events.slice(0, 5)" :key="event.id" class="list-item">
            <div class="list-item-main">
              <div class="list-item-title">
                <span class="tag" :class="eventTagClass(event.category)">{{ categoryLabel(event.category) }}</span>
                {{ eventTypeLabel(event.event_type) }}
              </div>
              <div class="list-item-desc">
                {{ formatTime(event.start_ts_ms) }} · 摄像头 {{ event.camera_id }} · 身份
                {{ event.cat_id || 'unknown' }}
              </div>
            </div>
            <span class="muted">{{ Math.round((event.confidence || 0) * 100) }}%</span>
          </div>
        </div>
      </div>

      <div class="card">
        <div class="row between">
          <h3 class="card-title">告警提醒</h3>
          <RouterLink to="/events" class="btn small">查看告警</RouterLink>
        </div>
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
      </div>
    </div>

    <div class="card" style="margin-top: 12px">
      <h3 class="card-title">快捷入口</h3>
      <div class="row">
        <RouterLink to="/live" class="btn primary">实时监控</RouterLink>
        <RouterLink to="/playback" class="btn">回放与事件标记</RouterLink>
        <RouterLink to="/cats" class="btn">猫档案</RouterLink>
        <RouterLink to="/environment" class="btn">环境曲线</RouterLink>
        <RouterLink to="/devices" class="btn">设备控制与授权</RouterLink>
      </div>
    </div>
  </div>
</template>
