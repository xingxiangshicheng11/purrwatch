<script setup>
import { onMounted, ref } from 'vue'
import { api } from '../api/client'
import { deviceTypeLabel, formatTime } from '../utils/format'

const devices = ref([])
const rules = ref([])
const commands = ref([])
const selectedId = ref('')
const message = ref('')
const loading = ref(true)

function selectedDevice() {
  return devices.value.find((item) => item.id === selectedId.value)
}

async function load() {
  loading.value = true
  const [deviceData, ruleData] = await Promise.all([api.getDevices(), api.getAutoRules()])
  devices.value = deviceData
  rules.value = ruleData
  if (deviceData.length && !selectedId.value) {
    selectedId.value = deviceData[0].id
    await loadCommands(selectedId.value)
  }
  loading.value = false
}

async function loadCommands(deviceId) {
  if (!deviceId) {
    commands.value = []
    return
  }
  commands.value = await api.getCommands(deviceId)
}

async function selectDevice(deviceId) {
  selectedId.value = deviceId
  await loadCommands(deviceId)
}

async function toggleAuthorization(device) {
  try {
    const updated = await api.updateAuthorization(device.id, !device.authorized)
    const idx = devices.value.findIndex((item) => item.id === device.id)
    if (idx >= 0) devices.value[idx] = updated
    message.value = `已${updated.authorized ? '授权' : '取消授权'}：${device.name} 自动控制`
  } catch (error) {
    message.value = `授权操作失败（请确认后端已启动）：${error.message}`
  }
}

async function sendCommand(device, command, params = {}) {
  try {
    const result = await api.sendCommand(device.id, command, params)
    message.value = `指令已下发：${device.name} ${command}（${result.status}）`
    await load()
    await loadCommands(device.id)
  } catch (error) {
    message.value = `控制失败（请确认后端已启动）：${error.message}`
  }
}

onMounted(load)
</script>

<template>
  <div>
    <h2 class="page-title">设备控制与授权</h2>
    <div v-if="message" class="card" style="margin-bottom: 10px">{{ message }}</div>

    <div class="grid-2">
      <div class="card">
        <div class="row between">
          <h3 class="card-title">智能设备</h3>
          <button class="btn small" @click="load">刷新</button>
        </div>
        <div v-if="loading" class="empty">加载中...</div>
        <div v-else class="list">
          <div
            v-for="device in devices"
            :key="device.id"
            class="list-item"
            style="cursor: pointer"
            :style="device.id === selectedId ? 'border-color: var(--brand)' : ''"
            @click="selectDevice(device.id)"
          >
            <div class="list-item-main">
              <div class="list-item-title">
                {{ device.name }}
                <span class="tag">{{ deviceTypeLabel(device.device_type) }}</span>
                <span class="tag" :class="device.online ? 'ok' : 'danger'">{{ device.online ? '在线' : '离线' }}</span>
              </div>
              <div class="list-item-desc">
                状态：{{ device.state?.power || '-' }}
                <span v-if="device.state?.target_temp_c"> · 目标 {{ device.state.target_temp_c }}℃</span>
              </div>
            </div>
            <div class="row">
              <span class="tag" :class="device.authorized ? 'warn' : ''">
                {{ device.authorized ? '已授权自动控制' : '未授权' }}
              </span>
              <button class="btn small" @click.stop="toggleAuthorization(device)">
                {{ device.authorized ? '取消授权' : '授权' }}
              </button>
            </div>
          </div>
        </div>
      </div>

      <div class="card">
        <h3 class="card-title">手动控制</h3>
        <div v-if="!selectedDevice()" class="empty">请选择设备</div>
        <template v-else>
          <div class="row" style="margin-bottom: 10px">
            <button class="btn primary" @click="sendCommand(selectedDevice(), 'turn_on')">开启</button>
            <button class="btn" @click="sendCommand(selectedDevice(), 'turn_off')">关闭</button>
            <button
              v-if="selectedDevice().device_type === 'ac'"
              class="btn"
              @click="sendCommand(selectedDevice(), 'set_temperature', { target_temp_c: 26 })"
            >
              设为 26℃
            </button>
            <button
              v-if="selectedDevice().device_type === 'pet_feeder'"
              class="btn"
              @click="sendCommand(selectedDevice(), 'feed', { portions: 1 })"
            >
              远程出粮 1 份
            </button>
          </div>
          <p class="muted">
            当前设备：{{ selectedDevice().name }}；手动控制不要求自动控制授权；自动控制必须经过逐设备授权。
          </p>

          <h3 class="card-title" style="margin-top: 14px">控制指令记录</h3>
          <div v-if="!commands.length" class="empty">暂无指令记录</div>
          <div v-else class="list">
            <div v-for="cmd in commands" :key="cmd.command_id" class="list-item">
              <div class="list-item-main">
                <div class="list-item-title">
                  {{ cmd.command }} <span class="tag ok">{{ cmd.status }}</span>
                </div>
                <div class="list-item-desc">{{ formatTime(cmd.issued_ts_ms) }} · {{ cmd.message }}</div>
              </div>
            </div>
          </div>
        </template>
      </div>
    </div>

    <div class="card" style="margin-top: 12px">
      <h3 class="card-title">自动控制规则</h3>
      <div v-if="!rules.length" class="empty">暂无自动规则</div>
      <div v-else class="list">
        <div v-for="rule in rules" :key="rule.id" class="list-item">
          <div class="list-item-main">
            <div class="list-item-title">{{ rule.description }}</div>
            <div class="list-item-desc">设备：{{ rule.device_id }} · 条件：{{ JSON.stringify(rule.condition) }}</div>
          </div>
          <span class="tag" :class="rule.enabled ? 'ok' : ''">{{ rule.enabled ? '已启用' : '未启用' }}</span>
        </div>
      </div>
    </div>
  </div>
</template>
