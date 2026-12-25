<script setup>
import { nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import * as echarts from 'echarts'
import { api } from '../api/client'
import { formatTime } from '../utils/format'

const latest = ref(null)
const smokeLatest = ref(null)
const series = ref([])
const tempChartRef = ref(null)
const weightChartRef = ref(null)
let tempChart = null
let weightChart = null

function renderCharts() {
  const rows = series.value
  const times = rows.map((item) => {
    const d = new Date(item.ts_ms)
    return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
  })

  if (tempChartRef.value) {
    if (!tempChart) tempChart = echarts.init(tempChartRef.value)
    tempChart.setOption({
      tooltip: { trigger: 'axis' },
      legend: { data: ['温度(℃)', '湿度(%)'] },
      grid: { left: 42, right: 18, top: 38, bottom: 28 },
      xAxis: { type: 'category', data: times },
      yAxis: { type: 'value' },
      series: [
        { name: '温度(℃)', type: 'line', smooth: true, data: rows.map((item) => item.temp_c), symbol: 'none' },
        { name: '湿度(%)', type: 'line', smooth: true, data: rows.map((item) => item.humidity), symbol: 'none' }
      ]
    })
  }

  if (weightChartRef.value) {
    if (!weightChart) weightChart = echarts.init(weightChartRef.value)
    weightChart.setOption({
      tooltip: { trigger: 'axis' },
      legend: { data: ['食盆(g)', '水盆(g)'] },
      grid: { left: 52, right: 18, top: 38, bottom: 28 },
      xAxis: { type: 'category', data: times },
      yAxis: { type: 'value' },
      series: [
        { name: '食盆(g)', type: 'line', smooth: true, data: rows.map((item) => item.food_g), symbol: 'none' },
        { name: '水盆(g)', type: 'line', smooth: true, data: rows.map((item) => item.water_g), symbol: 'none' }
      ]
    })
  }
}

function handleResize() {
  tempChart?.resize()
  weightChart?.resize()
}

async function load() {
  const [latestData, seriesData] = await Promise.all([api.getLatestTelemetry(), api.getTelemetrySeries()])
  const rows = seriesData || []
  const reversed = [...rows].reverse()
  latest.value =
    reversed.find(
      (item) => item.temp_c != null || item.humidity != null || item.food_g != null || item.water_g != null
    ) || latestData
  smokeLatest.value =
    reversed.find((item) => item.smoke_mv != null || item.smoke_alarm != null) ||
    (latestData?.smoke_mv != null || latestData?.smoke_alarm != null ? latestData : null)
  series.value = rows
  await nextTick()
  renderCharts()
}

onMounted(async () => {
  await load()
  window.addEventListener('resize', handleResize)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', handleResize)
  tempChart?.dispose()
  weightChart?.dispose()
})
</script>

<template>
  <div>
    <h2 class="page-title">环境与重量历史曲线</h2>

    <div class="grid">
      <div class="card">
        <div class="card-title">当前温度</div>
        <div class="metric">{{ latest?.temp_c ?? '-' }}<span class="metric-unit">℃</span></div>
      </div>
      <div class="card">
        <div class="card-title">当前湿度</div>
        <div class="metric">{{ latest?.humidity ?? '-' }}<span class="metric-unit">%</span></div>
      </div>
      <div class="card">
        <div class="card-title">食盆重量</div>
        <div class="metric">{{ latest?.food_g ?? '-' }}<span class="metric-unit">g</span></div>
      </div>
      <div class="card">
        <div class="card-title">水盆重量</div>
        <div class="metric">{{ latest?.water_g ?? '-' }}<span class="metric-unit">g</span></div>
      </div>
      <div class="card">
        <div class="card-title">烟感读数</div>
        <div class="metric">{{ smokeLatest?.smoke_mv ?? '-' }}<span class="metric-unit">mV</span></div>
        <div class="muted">
          {{ smokeLatest?.smoke_alarm ? '烟雾报警' : smokeLatest ? '未报警' : '未接入' }}
        </div>
      </div>
    </div>
    <p class="muted" style="margin: 8px 0 12px">
      最新遥测时间：{{ formatTime(latest?.ts_ms) }} · 烟感最近上报：{{ formatTime(smokeLatest?.ts_ms) }} ·
      数据来源：模拟/节点遥测
    </p>

    <div class="grid-2">
      <div class="card">
        <h3 class="card-title">温湿度趋势</h3>
        <div ref="tempChartRef" class="chart-box"></div>
      </div>
      <div class="card">
        <h3 class="card-title">食盆 / 水盆重量趋势</h3>
        <div ref="weightChartRef" class="chart-box"></div>
      </div>
    </div>
  </div>
</template>
