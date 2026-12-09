<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ApiError, campusFlowApi, message, mockMode, retryable } from '../api'
import { clockMinute } from '../campusFlow'
import { fmt, inRange } from '../domain'
import { useConfig } from '../stores/config'
import type { MergePreview } from '../campusFlow'
import type { Scenario } from '../types'
import Modal from './Modal.vue'

const props = defineProps<{ locked: boolean }>()
const emit = defineEmits<{ close: []; created: [scenario: Scenario] }>()
const config = useConfig()
const name = ref('')
const sources = ref<string[]>([])
const start = ref(420)
const duration = ref(930)
const preview = ref<MergePreview>()
const pending = ref(false)
const error = ref('')
const formLocked = computed(() => props.locked || pending.value || !mockMode)
const input = computed(() => ({ source_ids: [...sources.value].sort(), start_minute: start.value, duration_min: duration.value }))
watch(input, () => { preview.value = undefined; error.value = '' }, { flush: 'sync' })

async function submit(create: boolean) {
  if (formLocked.value) return
  error.value = ''
  const request = input.value
  if (!request.source_ids.length) { error.value = '请选择至少一个来源场景。'; return }
  if (!inRange(start.value, 0, 1439, true) || !inRange(duration.value, 1, 1440, true)) {
    error.value = '开始时刻须为当天 0 至 1439 分钟，合并时长须为 1 至 1440 分钟。'
    return
  }
  const current = preview.value
  if (create && !current) return
  if (create && !name.value.trim()) { error.value = '请输入新场景名称。'; return }
  pending.value = true
  try {
    if (!create) {
      preview.value = undefined
      preview.value = await campusFlowApi.preview(request)
    } else if (current) {
      const body = { ...request, name: name.value.trim(), source_fingerprint: current.source_fingerprint }
      const scenario = await retryable('merge', body, id => campusFlowApi.create({ ...body, id }))
      emit('created', scenario)
    }
  } catch (failure) {
    if (failure instanceof ApiError && failure.code === 'SOURCE_CHANGED') preview.value = undefined
    error.value = message(failure)
  } finally {
    pending.value = false
  }
}
const showTime = computed(() => inRange(start.value, 0, 1439, true) && inRange(duration.value, 1, 1440, true))
</script>

<template>
  <Modal title="合并已有场景" :locked="pending" @close="emit('close')">
    <p v-if="!mockMode" class="banner warning">当前后端尚未接入场景合并接口。</p>
    <form novalidate @submit.prevent="submit(false)">
      <fieldset class="fields fields-2" :disabled="formLocked">
        <label class="field span-all">新场景名称<input v-model="name" maxlength="128" /></label>
        <label class="field">目标起点（当天分钟）<input v-model.number="start" type="number" min="0" max="1439" /></label>
        <label class="field">合并时长（分钟）<input v-model.number="duration" type="number" min="1" max="1440" /></label>
      </fieldset>
      <p v-if="showTime" class="merge-window">目标时间 {{ clockMinute(start) }} 至 {{ clockMinute(start, duration) }}</p>
      <fieldset class="merge-sources" :disabled="formLocked">
        <legend>来源场景</legend>
        <label v-for="item in config.scenarios" :key="item.id" class="merge-option">
          <input v-model="sources" type="checkbox" :value="item.id" />
          <span>{{ item.name }}<small>{{ clockMinute(item.start_minute) }} 至 {{ clockMinute(item.start_minute, item.duration_min) }}</small></span>
        </label>
      </fieldset>
      <p v-if="error" class="banner error" role="alert">{{ error }}</p>
      <section v-if="preview" class="merge-preview" aria-label="合并结果">
        <h3>合并结果</h3>
        <p>{{ preview.od_demands.length }} 条有向 OD，预计 {{ fmt(preview.expected_requests) }} 次借车请求。未覆盖时段需求为零。</p>
        <p v-if="!preview.overlaps.length">同向需求时段无重叠。</p>
        <template v-else>
          <p class="banner warning">以下重叠时段的同向需求率相加。</p>
          <div class="table-scroll merge-table">
            <table>
              <thead><tr><th scope="col">起点 → 终点</th><th scope="col">重叠时段</th><th scope="col">来源</th><th scope="col">次/分钟</th></tr></thead>
              <tbody><tr v-for="row in preview.overlaps" :key="JSON.stringify([row.origin_id, row.destination_id, row.start_min])">
                <th scope="row">{{ config.stationName(row.origin_id) }} → {{ config.stationName(row.destination_id) }}</th>
                <td>{{ clockMinute(preview.start_minute, row.start_min) }} 至 {{ clockMinute(preview.start_minute, row.end_min) }}</td>
                <td>{{ row.source_ids.map(config.scenarioName).join('、') }}</td><td>{{ fmt(row.effective_rate_per_min) }}</td>
              </tr></tbody>
            </table>
          </div>
        </template>
        <details v-if="preview.od_demands.length">
          <summary>查看各 OD 的有效需求率</summary>
          <div class="table-scroll merge-table">
            <table>
              <thead><tr><th scope="col">起点 → 终点</th><th scope="col">时段</th><th scope="col">次/分钟</th></tr></thead>
              <tbody v-for="od in preview.od_demands" :key="JSON.stringify([od.origin_id, od.destination_id])">
                <tr v-for="period in od.periods" :key="period.start_min">
                  <th scope="row">{{ config.stationName(od.origin_id) }} → {{ config.stationName(od.destination_id) }}</th>
                  <td>{{ clockMinute(preview.start_minute, period.start_min) }} 至 {{ clockMinute(preview.start_minute, period.end_min) }}</td>
                  <td>{{ fmt(od.rate_per_min * period.multiplier) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </details>
      </section>
      <footer class="toolbar dialog-actions">
        <button type="button" :disabled="pending" @click="emit('close')">取消</button>
        <button :disabled="formLocked">预览合并</button>
        <button type="button" class="primary" :disabled="formLocked || !preview || !name.trim()" @click="submit(true)">创建合并副本</button>
      </footer>
    </form>
  </Modal>
</template>
