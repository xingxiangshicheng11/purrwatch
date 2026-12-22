<script setup>
import { computed, onMounted, ref } from 'vue'
import { api } from '../api/client'
import { categoryLabel, eventTypeLabel, formatDateInput, formatTime } from '../utils/format'

const cameras = ref([])
const selectedCameraId = ref('')
const date = ref(formatDateInput())
const events = ref([])
const recordings = ref([])
const selectedEvent = ref(null)
const loading = ref(false)

const dayStart = computed(() => new Date(`${date.value}T00:00:00`).getTime())
const dayEnd = computed(() => dayStart.value + 24 * 3600 * 1000)

const visibleEvents = computed(() =>
  events.value
    .filter((item) => !selectedCameraId.value || item.camera_id === selectedCameraId.value)
    .slice()
    .sort((a, b) => a.start_ts_ms - b.start_ts_ms)
)

const visibleRecordings = computed(() => {
  const filtered = recordings.value.filter((item) => {
    if (selectedCameraId.value && item.camera_id !== selectedCameraId.value) return false
    if (item.end_ts_ms > dayStart.value && item.start_ts_ms < dayEnd.value) return true
    return !date.value
  })
  return filtered.slice().sort((a, b) => a.start_ts_ms - b.start_ts_ms)
})

function markerPosition(tsMs) {
  const total = dayEnd.value - dayStart.value
  const ratio = (tsMs - dayStart.value) / total
  return Math.min(96, Math.max(4, ratio * 100))
}

function selectEvent(event) {
  selectedEvent.value = event
}

async function loadCameras() {
  cameras.value = await api.getCameras()
  if (cameras.value.length && !selectedCameraId.value) {
    selectedCameraId.value = cameras.value[0].id
  }
}

async function selectCamera(cameraId) {
  selectedCameraId.value = cameraId
  await loadPlayback()
}

async function loadPlayback() {
  loading.value = true
  const [eventData, recordingData] = await Promise.all([
    api.getEvents({ camera_id: selectedCameraId.value }),
    api.getRecordings(selectedCameraId.value, date.value)
  ])
  events.value = eventData
  recordings.value = recordingData
  selectedEvent.value = null
  loading.value = false
}

onMounted(async () => {
  await loadCameras()
  await loadPlayback()
})
</script>

<template>
  <div>
    <h2 class="page-title">回放与事件自动标记</h2>

    <div class="card">
      <div class="row" style="margin-bottom: 10px">
        <button
          v-for="camera in cameras"
          :key="camera.id"
          class="btn small"
          :class="{ active: camera.id === selectedCameraId }"
          @click="selectCamera(camera.id)"
        >
          {{ camera.name }}
        </button>
        <input v-model="date" type="date" @change="loadPlayback" />
        <button class="btn small primary" @click="loadPlayback">刷新</button>
      </div>

      <div v-if="loading" class="empty">加载回放数据...</div>
      <template v-else>
        <div class="muted">时间轴（点击标记查看对应事件；演示数据已自动标记进食/饮水/异常）</div>
        <div class="timeline">
          <button
            v-for="event in visibleEvents"
            :key="event.id"
            class="timeline-marker"
            :class="[event.category, { selected: selectedEvent?.id === event.id }]"
            :style="{ left: markerPosition(event.start_ts_ms) + '%' }"
            :title="`${formatTime(event.start_ts_ms)} ${eventTypeLabel(event.event_type)}`"
            @click="selectEvent(event)"
          >
            {{ categoryLabel(event.category) }}
          </button>
        </div>
        <div class="muted">标记说明：绿色=进食，蓝色=饮水，红色=异常；点击事件或标记可定位回放时间点</div>

        <div class="grid-2" style="margin-top: 12px">
          <div>
            <h3 class="card-title">事件标记列表</h3>
            <div v-if="!visibleEvents.length" class="empty">该日期暂无事件</div>
            <div v-else class="list">
              <div
                v-for="event in visibleEvents"
                :key="event.id"
                class="list-item"
                style="cursor: pointer"
                @click="selectEvent(event)"
              >
                <div class="list-item-main">
                  <div class="list-item-title">
                    <span
                      class="tag"
                      :class="event.category === 'eating' ? 'ok' : event.category === 'anomaly' ? 'danger' : ''"
                    >
                      {{ categoryLabel(event.category) }}
                    </span>
                    {{ eventTypeLabel(event.event_type) }}
                  </div>
                  <div class="list-item-desc">
                    {{ formatTime(event.start_ts_ms) }} - {{ formatTime(event.end_ts_ms) }} ·
                    {{ event.cat_id || 'unknown' }}
                    <span v-if="event.identity === 'uncertain'" class="tag warn">身份不确定</span>
                  </div>
                </div>
                <span class="muted">{{ event.clip_path ? '有片段' : '无片段' }}</span>
              </div>
            </div>
          </div>

          <div>
            <h3 class="card-title">事件详情 / 片段</h3>
            <div v-if="!selectedEvent" class="empty">点击左侧事件或时间轴标记查看详情</div>
            <div v-else class="card" style="box-shadow: none">
              <div class="row between">
                <strong>{{ eventTypeLabel(selectedEvent.event_type) }}</strong>
                <span class="tag">{{ categoryLabel(selectedEvent.category) }}</span>
              </div>
              <p class="muted">
                时间：{{ formatTime(selectedEvent.start_ts_ms) }} - {{ formatTime(selectedEvent.end_ts_ms) }}
              </p>
              <p class="muted">
                摄像头：{{ selectedEvent.camera_id }} · 猫：{{ selectedEvent.cat_id || 'unknown' }} · 置信度：{{
                  Math.round((selectedEvent.confidence || 0) * 100)
                }}%
              </p>
              <p class="muted">重量变化：{{ selectedEvent.weight_change_g ?? '-' }} g</p>
              <p class="muted">片段路径：{{ selectedEvent.clip_path || '未生成' }}</p>
              <div class="video-box" style="aspect-ratio: 16 / 7; font-size: 12px">
                事件片段播放区域（接入事件片段生成后可播放）
              </div>
            </div>
          </div>
        </div>

        <h3 class="card-title" style="margin-top: 16px">录像分段</h3>
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>摄像头</th>
                <th>开始时间</th>
                <th>结束时间</th>
                <th>大小</th>
                <th>文件路径</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in visibleRecordings" :key="item.id">
                <td>{{ item.camera_id }}</td>
                <td>{{ formatTime(item.start_ts_ms) }}</td>
                <td>{{ formatTime(item.end_ts_ms) }}</td>
                <td>{{ item.size_mb }} MB</td>
                <td>{{ item.file_path }}</td>
              </tr>
              <tr v-if="!visibleRecordings.length">
                <td colspan="5" class="empty">所选日期暂无录像分段</td>
              </tr>
            </tbody>
          </table>
        </div>
      </template>
    </div>
  </div>
</template>
