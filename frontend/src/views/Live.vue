<script setup>
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import Hls from 'hls.js'
import { api } from '../api/client'

const cameras = ref([])
const selectedId = ref('')
const videoRef = ref(null)
const streamStatus = ref('等待选择摄像头')
const useFallback = ref(false)
let hls = null

const selected = () => cameras.value.find((item) => item.id === selectedId.value)

function destroyHls() {
  if (hls) {
    hls.destroy()
    hls = null
  }
}

async function loadStream() {
  destroyHls()
  useFallback.value = false
  const camera = selected()
  if (!camera) {
    streamStatus.value = '没有可用摄像头'
    return
  }
  streamStatus.value = camera.status === 'online' ? '正在连接 HLS 实时流...' : '摄像头当前离线，请先使用测试视频或模拟器验证'
  if (camera.status !== 'online' || !camera.hls_url) return
  await nextTick()
  const video = videoRef.value
  if (!video) return
  if (Hls.isSupported()) {
    hls = new Hls({ lowLatencyMode: true, enableWorker: true })
    hls.loadSource(camera.hls_url)
    hls.attachMedia(video)
    hls.on(Hls.Events.MANIFEST_PARSED, () => {
      streamStatus.value = '实时流已加载'
      video.play().catch(() => {})
    })
    hls.on(Hls.Events.ERROR, () => {
      useFallback.value = true
      streamStatus.value = '未检测到实时流（框架演示占位，接入 MediaMTX 后自动播放）'
    })
  } else if (video.canPlayType('application/vnd.apple.mpegurl')) {
    video.src = camera.hls_url
    streamStatus.value = '尝试浏览器原生 HLS 播放'
  } else {
    useFallback.value = true
    streamStatus.value = '当前浏览器不支持 HLS'
  }
}

async function loadCameras() {
  cameras.value = await api.getCameras()
  if (cameras.value.length) {
    selectedId.value = cameras.value[0].id
  }
}

watch(selectedId, () => loadStream())

onMounted(async () => {
  await loadCameras()
  await loadStream()
})

onBeforeUnmount(destroyHls)
</script>

<template>
  <div>
    <h2 class="page-title">实时监控</h2>
    <div class="card">
      <div class="row" style="margin-bottom: 10px">
        <button
          v-for="camera in cameras"
          :key="camera.id"
          class="btn"
          :class="{ active: camera.id === selectedId }"
          @click="selectedId = camera.id"
        >
          {{ camera.name }}
          <span class="muted" style="margin-left: 4px">{{ camera.status === 'online' ? '在线' : '离线' }}</span>
        </button>
      </div>

      <div class="video-box">
        <video
          v-show="selected && !useFallback"
          ref="videoRef"
          controls
          muted
          playsinline
          autoplay
        ></video>
        <div v-if="useFallback || !selected || selected.status !== 'online'">
          <div style="font-size: 15px; margin-bottom: 6px">{{ selected?.name || '监控画面' }}</div>
          <div>{{ streamStatus }}</div>
          <div class="muted" style="margin-top: 8px">后续接入 MediaMTX 输出 HLS 后，此页面直接播放实时监控内容</div>
        </div>
        <div v-else-if="streamStatus !== '实时流已加载'" class="muted" style="margin-top: 8px; position: absolute; bottom: 8px">
          {{ streamStatus }}
        </div>
      </div>

      <div v-if="selected" class="list" style="margin-top: 12px">
        <div class="list-item">
          <div class="list-item-main">
            <div class="list-item-title">{{ selected.name }} · {{ selected.location }}</div>
            <div class="list-item-desc">RTSP：{{ selected.rtsp_url || '未配置' }}</div>
            <div class="list-item-desc">HLS：{{ selected.hls_url || '未配置' }}</div>
          </div>
          <span class="tag" :class="selected.status === 'online' ? 'ok' : 'danger'">
            {{ selected.status === 'online' ? '在线' : '离线' }}
          </span>
        </div>
      </div>
      <p class="muted" style="margin: 10px 0 0">
        说明：框架阶段未接入真实视频流，显示占位画面；实时监控仅查看监控内容，不包含双向语音功能。
      </p>
    </div>
  </div>
</template>
