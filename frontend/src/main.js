import { createApp } from 'vue'
import Vant from 'vant'
import 'vant/lib/index.css'
import App from './App.vue'
import router from './router'
import { setUnauthorizedHandler } from './api/client'
import './prototype/console.css'

// 任意接口返回 401：清 token 并回登录页，避免页面挂着假数据继续展示
setUnauthorizedHandler(() => {
  const current = router.currentRoute.value
  if (current.name !== 'login') {
    router.replace({ name: 'login', query: { redirect: current.fullPath } })
  }
})

createApp(App).use(router).use(Vant).mount('#app')
