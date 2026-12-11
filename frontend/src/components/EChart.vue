<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import * as echarts from 'echarts/core'
import { BarChart, CustomChart, LineChart, ScatterChart } from 'echarts/charts'
import { GridComponent, LegendComponent, MarkAreaComponent, MarkLineComponent, MarkPointComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'

echarts.use([LineChart, BarChart, ScatterChart, CustomChart, GridComponent, TooltipComponent, LegendComponent,
  MarkLineComponent, MarkAreaComponent, MarkPointComponent, CanvasRenderer])

/** 与「浅色浮层」主题一致的图表配色：蓝 / 天蓝 / 琥珀 / 红 / 紫 / 绿，浅色虚线网格，深色提示框。 */
const AXIS = { axisLine: { lineStyle: { color: '#d4dbe3' } }, axisTick: { show: false }, axisLabel: { color: '#64748b' },
  nameTextStyle: { color: '#94a3b8' }, splitLine: { lineStyle: { color: '#eceef1', type: 'dashed' } } }
echarts.registerTheme('campus', {
  color: ['#2563eb', '#0ea5e9', '#f59e0b', '#dc2626', '#7c3aed', '#16a34a'],
  backgroundColor: 'transparent',
  textStyle: { fontFamily: '-apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", sans-serif', color: '#334155' },
  categoryAxis: { ...AXIS, splitLine: { show: false } },
  valueAxis: { ...AXIS, axisLine: { show: false } },
  legend: { textStyle: { color: '#334155' }, icon: 'roundRect', itemHeight: 8 },
  tooltip: { backgroundColor: 'rgba(17,24,39,0.94)', borderWidth: 0, padding: [6, 10], textStyle: { color: '#f8fafc', fontSize: 12 },
    extraCssText: 'border-radius:4px;box-shadow:0 4px 14px rgba(17,24,39,.18);',
    axisPointer: { lineStyle: { color: '#94a3b8', type: 'dashed' } } },
  line: { lineStyle: { width: 2 }, symbolSize: 5 },
  markLine: { label: { color: '#475569' } },
})

const props = withDefaults(defineProps<{ option: any; height?: number }>(), { height: 200 })
const el = ref<HTMLDivElement>()
let chart: echarts.ECharts | null = null
let observer: ResizeObserver | null = null

onMounted(() => {
  chart = echarts.init(el.value!, 'campus')
  chart.setOption(props.option)
  observer = new ResizeObserver(() => chart?.resize())
  observer.observe(el.value!)
})
watch(() => props.option, option => chart?.setOption(option, { notMerge: true, lazyUpdate: true }), { deep: true })
onBeforeUnmount(() => { observer?.disconnect(); chart?.dispose() })
</script>

<template><div ref="el" :style="{ height: height + 'px', width: '100%' }" /></template>
