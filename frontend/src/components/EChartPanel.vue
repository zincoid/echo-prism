<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from "vue";
import * as echarts from "echarts/core";
import { BarChart, LineChart, PieChart } from "echarts/charts";
import {
  GridComponent,
  LegendComponent,
  TooltipComponent,
} from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
import type { RenderedChart } from "../types/domain";
import { useWorkbenchStore } from "../stores/workbench";

echarts.use([
  BarChart,
  LineChart,
  PieChart,
  GridComponent,
  LegendComponent,
  TooltipComponent,
  CanvasRenderer,
]);

const props = defineProps<{
  chart: RenderedChart;
}>();

const store = useWorkbenchStore();
const containerRef = ref<HTMLDivElement | null>(null);
let instance: echarts.ECharts | null = null;
let resizeObserver: ResizeObserver | null = null;

function renderChart(): void {
  if (!containerRef.value) return;
  if (!instance) {
    instance = echarts.init(containerRef.value, "dark");
    instance.on("click", () => {
      store.focusEvidence(props.chart.source_evidence_id);
    });
  }
  instance.setOption(
    {
      backgroundColor: "transparent",
      ...props.chart.option,
    },
    true
  );
}

onMounted(() => {
  renderChart();
  if (containerRef.value) {
    resizeObserver = new ResizeObserver(() => {
      instance?.resize();
    });
    resizeObserver.observe(containerRef.value);
  }
});

watch(
  () => props.chart,
  () => renderChart(),
  { deep: true }
);

onBeforeUnmount(() => {
  resizeObserver?.disconnect();
  instance?.dispose();
  instance = null;
});
</script>

<template>
  <div class="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
    <div class="flex items-center justify-between gap-2 mb-2">
      <h4 class="text-xs font-semibold text-slate-200 truncate">
        {{ chart.title }}
      </h4>
      <button
        type="button"
        class="shrink-0 px-2 py-0.5 rounded text-[11px] font-mono bg-sky-500/15 text-sky-300 border border-sky-500/30 hover:bg-sky-500/30 transition cursor-pointer"
        title="点击在右侧证据抽屉查看底层统计表"
        @click="store.focusEvidence(chart.source_evidence_id)"
      >
        数据源 [{{ chart.source_evidence_id }}]
      </button>
    </div>
    <div ref="containerRef" class="w-full h-60"></div>
  </div>
</template>
