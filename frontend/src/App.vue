<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import ComparePage from './pages/ComparePage.vue'
import SimPage from './pages/SimPage.vue'
import StationsPage from './pages/StationsPage.vue'
import logo from './assets/logo.svg'
import { load, sim } from './sim/store'

const route = ref(location.hash || '#/sim')
window.addEventListener('hashchange', () => { route.value = location.hash })
const page = computed(() => (route.value === '#/compare' ? 'compare' : route.value === '#/stations' ? 'stations' : 'sim'))
onMounted(load)
</script>

<template>
  <div class="app">
    <header class="topbar">
      <div class="brand"><img class="logo" :src="logo" alt="" /><b>校园共享单车调度仿真</b></div>
      <nav>
        <a href="#/sim" :class="{ on: page === 'sim' }">仿真</a>
        <a href="#/compare" :class="{ on: page === 'compare' }">算法对比</a>
        <a href="#/stations" :class="{ on: page === 'stations' }">站点设置</a>
      </nav>
      <span class="conn" :class="{ ok: !!sim.setup }">{{ sim.setup ? '已连接' : '未连接' }}</span>
    </header>
    <div v-if="sim.error" class="toast" title="点击关闭" @click="sim.error = ''">{{ sim.error }}</div>
    <KeepAlive><SimPage v-if="page === 'sim'" /><ComparePage v-else-if="page === 'compare'" /><StationsPage v-else /></KeepAlive>
  </div>
</template>
