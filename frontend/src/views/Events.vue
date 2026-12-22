<script setup>
import { computed, onMounted, ref } from 'vue'
import { api } from '../api/client'
import { categoryLabel, eventTypeLabel, formatTime } from '../utils/format'

const events = ref([])
const alerts = ref([])
const activeCategory = ref('')
const selectedEvent = ref(null)
const message = ref('')
const loading = ref(true)

const filteredEvents = computed(() =>
  events.value.filter((item) => !activeCategory.value || item.category === activeCategory.value)
)

function tagClass(event) {
  if (event.category === 'eating') return 'ok'
  if (event.category === 'drinking') return ''
  return 'danger'
}

async function load() {
  loading.value = true
  const [eventData, alertData] = await Promise.all([api.getEvents(), api.getAlerts()])
  events.value = eventData
  alerts.value = alertData
  loading.value = false
}

async function markRead(alert) {
  if (alert.read) return
  try {
    await api.markAlertRead(alert.id)
    alert.read = true
    message.value = '告警已标记为已读'
  } catch (error) {
    message.value = `标记失败：${error.message}`
  }
}

function selectEvent(event) {
  selectedEvent.value = event
}

onMounted(load)
</script>

<template>
  <div>
    <h2 class="page-title">事件与告警</h2>
    <div v-if="message" class="card" style="margin-bottom: 10px">{{ message }}</div>

    <div class="card" style="margin-bottom: 12px">
      <div class="row between">
        <h3 class="card-title">告警提醒</h3>
        <button class="btn small" @click="load">刷新</button>
      </div>
      <div v-if="!alerts.length" class="empty">暂无告警</div>
      <div v-else class="list">
        <div v-for="alert in alerts" :key="alert.id" class="list-item">
          <div class="list-item-main">
            <div class="list-item-title">
              <span
                class="tag"
                :class="alert.level === 'critical' ? 'danger' : alert.level === 'warning' ? 'warn' : ''"
              >
                {{ alert.title }}
              </span>
            </div>
            <div class="list-item-desc">{{ alert.message }} · {{ formatTime(alert.created_ts_ms) }}</div>
          </div>
          <button class="btn small" :disabled="alert.read" @click="markRead(alert)">
            {{ alert.read ? '已读' : '标记已读' }}
          </button>
        </div>
      </div>
    </div>

    <div class="card">
      <div class="row between" style="margin-bottom: 8px">
        <h3 class="card-title">事件记录</h3>
        <div class="row">
          <button class="btn small" :class="{ active: activeCategory === '' }" @click="activeCategory = ''">
            全部
          </button>
          <button class="btn small" :class="{ active: activeCategory === 'eating' }" @click="activeCategory = 'eating'">
            进食
          </button>
          <button
            class="btn small"
            :class="{ active: activeCategory === 'drinking' }"
            @click="activeCategory = 'drinking'"
          >
            饮水
          </button>
          <button
            class="btn small"
            :class="{ active: activeCategory === 'anomaly' }"
            @click="activeCategory = 'anomaly'"
          >
            异常
          </button>
        </div>
      </div>

      <div v-if="loading" class="empty">加载中...</div>
      <div v-else class="list">
        <div
          v-for="event in filteredEvents"
          :key="event.id"
          class="list-item"
          style="cursor: pointer"
          @click="selectEvent(event)"
        >
          <div class="list-item-main">
            <div class="list-item-title">
              <span class="tag" :class="tagClass(event)">{{ categoryLabel(event.category) }}</span>
              {{ eventTypeLabel(event.event_type) }}
              <span v-if="event.identity === 'uncertain'" class="tag warn">身份不确定</span>
            </div>
            <div class="list-item-desc">
              {{ formatTime(event.start_ts_ms) }} · 摄像头 {{ event.camera_id }} · 猫 {{ event.cat_id || 'unknown' }} ·
              置信度 {{ Math.round((event.confidence || 0) * 100) }}%
            </div>
          </div>
          <span class="muted">{{ event.clip_path ? '有片段' : '-' }}</span>
        </div>
        <div v-if="!filteredEvents.length" class="empty">暂无该类型事件</div>
      </div>

      <div v-if="selectedEvent" class="card" style="margin-top: 12px; box-shadow: none">
        <div class="row between">
          <strong>事件详情：{{ eventTypeLabel(selectedEvent.event_type) }}</strong>
          <span class="tag">{{ categoryLabel(selectedEvent.category) }}</span>
        </div>
        <p class="muted">
          开始：{{ formatTime(selectedEvent.start_ts_ms) }}；结束：{{ formatTime(selectedEvent.end_ts_ms) }}
        </p>
        <p class="muted">
          重量变化：{{ selectedEvent.weight_change_g ?? '-' }} g；片段：{{ selectedEvent.clip_path || '无' }}
        </p>
        <p class="muted">标记说明：疑似进食/饮水/异常自动标记仅作为关注提示，不作为疾病诊断结论。</p>
      </div>
    </div>
  </div>
</template>
