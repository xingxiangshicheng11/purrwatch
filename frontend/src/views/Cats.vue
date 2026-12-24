<script setup>
import { onMounted, reactive, ref } from 'vue'
import { api } from '../api/client'

const cats = ref([])
const message = ref('')
const loading = ref(true)
const form = reactive({
  name: '',
  breed: '',
  age: '',
  weight_kg: ''
})

async function load() {
  loading.value = true
  cats.value = await api.getCats()
  loading.value = false
}

async function addCat() {
  if (!form.name.trim()) {
    message.value = '请输入猫的名称'
    return
  }
  try {
    const created = await api.createCat({
      name: form.name.trim(),
      breed: form.breed || null,
      age: form.age ? Number(form.age) : null,
      weight_kg: form.weight_kg ? Number(form.weight_kg) : null,
      reference_images: []
    })
    cats.value = [...cats.value, created]
    message.value = `已新增猫档案：${created.name}（基础信息记录；参考图与个体识别为后续扩展）`
    form.name = ''
    form.breed = ''
    form.age = ''
    form.weight_kg = ''
  } catch (error) {
    message.value = `新增失败（请确认后端已启动）：${error.message}`
  }
}

onMounted(load)
</script>

<template>
  <div>
    <h2 class="page-title">猫档案（基础信息）</h2>
    <div v-if="message" class="card" style="margin-bottom: 10px">{{ message }}</div>

    <div class="grid-2">
      <div class="card">
        <h3 class="card-title">新增猫档案</h3>
        <div class="list">
          <input v-model="form.name" placeholder="名称，例如 猫A" />
          <input v-model="form.breed" placeholder="品种（可选）" />
          <input v-model="form.age" type="number" min="0" placeholder="年龄（可选）" />
          <input v-model="form.weight_kg" type="number" step="0.1" placeholder="体重 kg（可选）" />
          <button class="btn primary" @click="addCat">保存档案</button>
          <p class="muted">
            猫档案仅记录基础信息；第一版只检测并跟踪“猫”，不做多猫个体身份识别，也不把事件按具体猫归因。参考图与特征注册接口为后续扩展预留。
          </p>
        </div>
      </div>

      <div class="card">
        <div class="row between">
          <h3 class="card-title">档案列表</h3>
          <button class="btn small" @click="load">刷新</button>
        </div>
        <div v-if="loading" class="empty">加载中...</div>
        <div v-else-if="!cats.length" class="empty">暂无猫档案</div>
        <div v-else class="list">
          <div v-for="cat in cats" :key="cat.id" class="list-item">
            <div class="list-item-main">
              <div class="list-item-title">{{ cat.name }}</div>
              <div class="list-item-desc">
                {{ cat.breed || '品种未知' }} · {{ cat.age ?? '-' }} 岁 · {{ cat.weight_kg ?? '-' }} kg · 参考图（预留）
                {{ cat.reference_images?.length || 0 }} 张
              </div>
            </div>
            <span class="tag">已建档</span>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
