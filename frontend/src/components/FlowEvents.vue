<script setup lang="ts">
import { clockMinute, eventKind, eventStatus } from '../campusFlow'
import type { FlowEvent } from '../campusFlow'
defineProps<{ events: FlowEvent[]; startMinute: number }>()
</script>

<template>
  <section class="panel">
    <header class="section-head"><h2>场景事件</h2></header>
    <div v-if="events.length" class="table-scroll">
      <table>
        <thead><tr><th scope="col">事件</th><th scope="col">时段</th><th scope="col">状态</th></tr></thead>
        <tbody><tr v-for="event in events" :key="event.id">
          <th scope="row">{{ event.name || eventKind[event.kind] }}<small v-if="event.name" class="event-detail">{{ eventKind[event.kind] }}</small></th>
          <td>{{ clockMinute(startMinute, event.start_sec / 60) }} 至 {{ clockMinute(startMinute, event.end_sec / 60) }}
            <small v-if="event.closed_edge_ids.length" class="event-detail">道路 {{ event.closed_edge_ids.join('、') }}</small>
          </td>
          <td><span class="pill" :class="{ full: event.status === 'active' }">{{ eventStatus[event.status] }}</span></td>
        </tr></tbody>
      </table>
    </div>
    <p v-else class="empty-state">当前没有可见的场景事件</p>
  </section>
</template>
